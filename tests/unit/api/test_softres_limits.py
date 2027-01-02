"""Tests for the soft-reserves ``limits`` contract: item caps/copies/classes/usable, bonus reserves, required
sign-in, the leader/addon bypass, the addon round trip, and the Gargul export note.
"""

from __future__ import annotations

import base64
import json
import zlib
from typing import TYPE_CHECKING

import pytest
from litestar.testing import AsyncTestClient
from pydantic import ValidationError

from sidequest_api.app import create_app
from sidequest_common.schemas import SoftresLimitItem, SoftresLimits
from sidequest_common.settings import APISettings, DatabaseSettings, WowSimsSettings
from tests.conftest import TEST_API_KEY
from tests.unit.api.conftest import _battlenet_transport, _discord_transport, login_as
from tests.unit.api.fake_battlenet import battlenet, forget_battlenet_state, transport
from tests.unit.api.test_softres import (
    DREAMPIERCER,
    SEED_OF_ETERNITY,
    WYRRAENDOR,
    _create_sheet,
    _sqr1,
    link_softres_battlenet,
    new_softres_app,
    softres_client,
)

if TYPE_CHECKING:
    from pathlib import Path

__all__ = ("battlenet", "forget_battlenet_state", "new_softres_app", "softres_client")  # fixtures, used by name


# --- SoftresLimits normalization and validation (no app/DB needed) --------------------------------------------


def test_limits_sorts_items_and_bonus_upper_cases_classes_and_drops_empty_rows() -> None:
    limits = SoftresLimits.model_validate(
        {
            "cap": 3,
            "items": [{"id": 5}, {"id": 3, "cap": 1, "classes": ["paladin", "warrior"]}],
            "bonus": [{"who": "role", "name": "Healer", "n": 2}],
        }
    )
    assert limits.items is not None
    assert [item.id for item in limits.items] == [3]
    assert limits.items[0].classes == ["PALADIN", "WARRIOR"]
    assert limits.bonus is not None
    assert limits.bonus[0].name == "healer"
    assert limits.usable is None


def test_limits_is_empty_true_only_with_nothing_set() -> None:
    assert SoftresLimits().is_empty()
    assert not SoftresLimits(cap=3).is_empty()


def test_limits_rejects_unknown_class() -> None:
    with pytest.raises(ValidationError, match="Choose a class"):
        SoftresLimitItem(id=1, classes=["elf"])


def test_a_player_bonus_from_the_addon_matches_the_name_the_site_uses() -> None:
    limits = SoftresLimits.model_validate({"bonus": [{"who": "player", "name": "Legs-Behindhead", "n": 2}]})
    assert limits.bonus is not None
    assert limits.bonus[0].name == "Legs Behindhead"


def test_limits_rejects_unknown_bonus_role() -> None:
    with pytest.raises(ValidationError, match="tank, healer or dps"):
        SoftresLimits.model_validate({"bonus": [{"who": "role", "name": "flex", "n": 1}]})


def test_limits_rejects_long_or_forbidden_why_text() -> None:
    with pytest.raises(ValidationError):
        SoftresLimits(why={"hr": "x" * 41})
    with pytest.raises(ValidationError, match="can't use"):
        SoftresLimits(why={"hr": "repair bot (flasks)"})


def test_a_type_can_have_its_own_reason() -> None:
    limits = SoftresLimits.model_validate(
        {"why": {"kinds": {"mounts": "  raid   lead ", "crystals": "bot", "boe": " "}}}
    )
    assert limits.why is not None
    assert list((limits.why.kinds or {}).items()) == [("crystals", "bot"), ("mounts", "raid lead")]
    assert SoftresLimits.model_validate({"why": {"kinds": {"boe": ""}}}).is_empty()
    for wrong in ({"weapons": "x"}, {"boe": "x" * 41}, {"boe": "a|b"}):
        with pytest.raises(ValidationError):
            SoftresLimits.model_validate({"why": {"kinds": wrong}})


def test_limits_cap_and_copies_are_bounded() -> None:
    with pytest.raises(ValidationError):
        SoftresLimits.model_validate({"cap": 41})
    with pytest.raises(ValidationError):
        SoftresLimits.model_validate({"copies": 13})


# --- HTTP: item caps, copies, classes ---------------------------------------------------------------------------


async def test_item_cap_refuses_a_new_player_once_full_but_keeps_an_existing_holder(
    softres_client: AsyncTestClient, discord_state: dict, new_softres_app
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9501)
    code = sheet["code"]
    patched = await softres_client.patch(
        f"/api/softres/{code}", json={"limits": {"items": [{"id": DREAMPIERCER, "cap": 1}]}}
    )
    assert patched.status_code == 200
    assert patched.json()["limits"]["items"] == [
        {"id": DREAMPIERCER, "cap": 1, "classes": None, "note": None, "de": None, "open": None}
    ]

    async with AsyncTestClient(app=new_softres_app()) as first:
        taken = await first.put(
            f"/api/softres/{code}/entry", json={"character": "First Holder", "items": [DREAMPIERCER]}
        )
        assert taken.status_code == 200
        token = taken.json()["token"]
        # The holder keeps it: saving again (e.g. changing their note) doesn't trip their own cap slot.
        again = await first.put(
            f"/api/softres/{code}/entry",
            json={"character": "First Holder", "items": [DREAMPIERCER], "note": "Arms"},
            headers={"X-Softres-Token": token},
        )
        assert again.status_code == 200

    async with AsyncTestClient(app=new_softres_app()) as second:
        refused = await second.put(
            f"/api/softres/{code}/entry", json={"character": "Second Player", "items": [DREAMPIERCER]}
        )
        assert refused.status_code == 400
        assert refused.json()["detail"] == "Dreampiercer already has its 1 player"


async def test_item_cap_falls_back_to_the_sheet_level_cap(
    softres_client: AsyncTestClient, discord_state: dict, new_softres_app
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9502)
    code = sheet["code"]
    await softres_client.patch(f"/api/softres/{code}", json={"limits": {"cap": 1}})
    async with AsyncTestClient(app=new_softres_app()) as first:
        assert (
            await first.put(f"/api/softres/{code}/entry", json={"character": "Sheet Cap One", "items": [WYRRAENDOR]})
        ).status_code == 200
    async with AsyncTestClient(app=new_softres_app()) as second:
        refused = await second.put(
            f"/api/softres/{code}/entry", json={"character": "Sheet Cap Two", "items": [WYRRAENDOR]}
        )
        assert refused.status_code == 400
        assert "already has its 1 player" in refused.json()["detail"]


async def test_copies_limit_only_applies_with_allow_double(
    softres_client: AsyncTestClient, discord_state: dict, new_softres_app
) -> None:
    sheet = await _create_sheet(
        softres_client, discord_state, discord_id=9503, reserves_per_player=2, allow_double=True
    )
    code = sheet["code"]
    await softres_client.patch(f"/api/softres/{code}", json={"limits": {"copies": 1}})
    async with AsyncTestClient(app=new_softres_app()) as player:
        refused = await player.put(
            f"/api/softres/{code}/entry",
            json={"character": "Copy Limited", "items": [DREAMPIERCER, DREAMPIERCER]},
        )
        assert refused.status_code == 400
        assert "At most 1" in refused.json()["detail"]
        ok = await player.put(
            f"/api/softres/{code}/entry", json={"character": "Copy Limited", "items": [DREAMPIERCER, WYRRAENDOR]}
        )
        assert ok.status_code == 200


async def test_item_classes_restrict_who_may_reserve_it(
    softres_client: AsyncTestClient, discord_state: dict, new_softres_app
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9504)
    code = sheet["code"]
    await softres_client.patch(
        f"/api/softres/{code}", json={"limits": {"items": [{"id": DREAMPIERCER, "classes": ["warrior"]}]}}
    )
    async with AsyncTestClient(app=new_softres_app()) as priest:
        refused = await priest.put(
            f"/api/softres/{code}/entry",
            json={"character": "Wrong Class", "class": "priest", "items": [DREAMPIERCER]},
        )
        assert refused.status_code == 400
        assert refused.json()["detail"] == "Only warriors can reserve Dreampiercer"
    async with AsyncTestClient(app=new_softres_app()) as warrior:
        ok = await warrior.put(
            f"/api/softres/{code}/entry",
            json={"character": "Right Class", "class": "warrior", "items": [DREAMPIERCER]},
        )
        assert ok.status_code == 200


# --- HTTP: usable items only (needs a fake wowsims checkout) ----------------------------------------------------


@pytest.fixture
def wowsims_dir(tmp_path: Path) -> Path:
    """A minimal wowsims checkout with a plate-only ``Dreampiercer`` (278202), for the ``usable`` limit."""
    root = tmp_path / "wowsims"
    (root / "assets" / "database").mkdir(parents=True)
    db = {"items": [{"id": DREAMPIERCER, "name": "Dreampiercer", "type": 5, "armorType": 4}]}
    (root / "assets" / "database" / "db.json").write_text(json.dumps(db))
    return root


@pytest.fixture
def usable_client_factory(
    database_url: str,
    member_web_settings,
    discord_state: dict,
    battlenet_state: dict,
    battlenet: dict,
    wowsims_dir: Path,
):
    def factory() -> AsyncTestClient:
        app = create_app(
            DatabaseSettings(URL=database_url),
            APISettings(KEY=TEST_API_KEY),
            member_web_settings,
            WowSimsSettings(DIR=str(wowsims_dir), RUNNER=False),
            discord_transport=_discord_transport(discord_state),
            battlenet_transport=_battlenet_transport(battlenet_state),
            game_data_transport=transport(battlenet),
        )
        return AsyncTestClient(app=app)

    return factory


async def test_usable_only_refuses_a_class_that_cannot_wear_the_item(
    usable_client_factory, discord_state: dict
) -> None:
    async with usable_client_factory() as leader:
        sheet = await _create_sheet(leader, discord_state, discord_id=9505)
        code = sheet["code"]
        await leader.patch(f"/api/softres/{code}", json={"limits": {"usable": True}})

    async with usable_client_factory() as priest:
        refused = await priest.put(
            f"/api/softres/{code}/entry",
            json={"character": "Cloth Wearer", "class": "priest", "items": [DREAMPIERCER]},
        )
        assert refused.status_code == 400
        assert "can't use" in refused.json()["detail"]

    async with usable_client_factory() as warrior:
        ok = await warrior.put(
            f"/api/softres/{code}/entry",
            json={"character": "Plate Wearer", "class": "warrior", "items": [DREAMPIERCER]},
        )
        assert ok.status_code == 200


# --- Bonus reserves: player + class + role, capped at 12 --------------------------------------------------------


async def test_bonus_reserves_add_up_by_player_class_and_role_and_cap_at_twelve(
    softres_client: AsyncTestClient, discord_state: dict, new_softres_app
) -> None:
    sheet = await _create_sheet(
        softres_client, discord_state, discord_id=9506, reserves_per_player=1, allow_double=True
    )
    code = sheet["code"]
    patched = await softres_client.patch(
        f"/api/softres/{code}",
        json={
            "limits": {
                "bonus": [
                    {"who": "player", "name": "Big Stacker", "n": 5},
                    {"who": "class", "name": "priest", "n": 4},
                    {"who": "role", "name": "healer", "n": 5},
                ]
            }
        },
    )
    assert patched.status_code == 200

    async with AsyncTestClient(app=new_softres_app()) as player:
        over = await player.put(
            f"/api/softres/{code}/entry",
            json={
                "character": "Big Stacker",
                "class": "priest",
                "note": "Holy",
                "items": [DREAMPIERCER] * 13,
            },
        )
        assert over.status_code == 400
        at_cap = await player.put(
            f"/api/softres/{code}/entry",
            json={
                "character": "Big Stacker",
                "class": "priest",
                "note": "Holy",
                "items": [DREAMPIERCER] * 12,
            },
        )
        assert at_cap.status_code == 200
        assert len(at_cap.json()["entry"]["items"]) == 12

    async with AsyncTestClient(app=new_softres_app()) as plain:
        # No bonus for this player/class/spec: back to the sheet's own 1.
        plain_result = await plain.put(
            f"/api/softres/{code}/entry", json={"character": "No Bonus Here", "items": [DREAMPIERCER, WYRRAENDOR]}
        )
        assert plain_result.status_code == 400


# --- Require sign-in ---------------------------------------------------------------------------------------------


async def test_require_sign_in_blocks_typed_only_but_allows_discord_and_battlenet(
    softres_client: AsyncTestClient, discord_state: dict, battlenet_state: dict, battlenet: dict, new_softres_app
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9507)
    code = sheet["code"]
    assert (await softres_client.patch(f"/api/softres/{code}", json={"require_sign_in": True})).status_code == 200

    async with AsyncTestClient(app=new_softres_app()) as anon:
        refused = await anon.put(
            f"/api/softres/{code}/entry", json={"character": "Typed Only", "items": [DREAMPIERCER]}
        )
        assert refused.status_code == 403

    async with AsyncTestClient(app=new_softres_app()) as discord_member:
        await login_as(discord_member, discord_state, discord_id=9508)
        ok = await discord_member.put(
            f"/api/softres/{code}/entry", json={"character": "Discord Signed In", "items": [WYRRAENDOR]}
        )
        assert ok.status_code == 200

    async with AsyncTestClient(app=new_softres_app()) as bnet_player:
        await link_softres_battlenet(
            bnet_player,
            battlenet_state,
            battlenet,
            account_id=9509,
            battletag="Signed#1111",
            characters=[{"id": 90, "name": "Signed", "surname": "Rightly", "class_id": 2, "level": 60}],
        )
        verified = await bnet_player.put(
            f"/api/softres/{code}/entry", json={"character": "Signed Rightly", "items": [SEED_OF_ETERNITY]}
        )
        assert verified.status_code == 200

        # Closing the hole: the same Battle.net session can't slip in a second, unmatched character while
        # sign-in is required, since that save would otherwise be unverified.
        alt = await bnet_player.put(
            f"/api/softres/{code}/entry", json={"character": "Some Alt", "items": [SEED_OF_ETERNITY]}
        )
        assert alt.status_code == 403


# --- Leader and addon bypass -------------------------------------------------------------------------------------


async def test_leader_add_entry_bypasses_cap_and_classes_but_keeps_the_bonus_aware_limit(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9510, reserves_per_player=1)
    code = sheet["code"]
    await softres_client.patch(
        f"/api/softres/{code}",
        json={"limits": {"items": [{"id": DREAMPIERCER, "cap": 1, "classes": ["warrior"]}]}},
    )
    first = await softres_client.post(
        f"/api/softres/{code}/entries", json={"character": "Leader Adds One", "items": [DREAMPIERCER]}
    )
    assert first.status_code == 201
    second = await softres_client.post(
        f"/api/softres/{code}/entries",
        json={"character": "Leader Adds Two", "class": "priest", "items": [DREAMPIERCER]},
    )
    assert second.status_code == 201  # Over cap and the wrong class, but the leader bypasses both.

    over_limit = await softres_client.post(
        f"/api/softres/{code}/entries",
        json={"character": "Leader Adds Three", "items": [DREAMPIERCER, WYRRAENDOR]},
    )
    assert over_limit.status_code == 400  # Still keeps the count limit (1, no bonus here).


async def test_an_item_everyone_rolls_for_takes_no_new_reserves(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9512)
    code = sheet["code"]
    mine = {"character": "Early Bird", "items": [DREAMPIERCER]}
    assert (await softres_client.put(f"/api/softres/{code}/entry", json=mine)).status_code == 200
    await softres_client.patch(f"/api/softres/{code}", json={"limits": {"items": [{"id": DREAMPIERCER, "open": True}]}})

    # Someone who had it before the leader decided keeps it through later saves, but can't take it back once dropped.
    assert (await softres_client.put(f"/api/softres/{code}/entry", json=mine)).status_code == 200
    swapped = await softres_client.put(f"/api/softres/{code}/entry", json=mine | {"items": [WYRRAENDOR]})
    assert swapped.status_code == 200
    refused = await softres_client.put(f"/api/softres/{code}/entry", json=mine)
    assert refused.status_code == 400
    assert "Everyone rolls for it" in refused.json()["detail"]

    export = (await softres_client.get(f"/api/softres/{code}/addon")).json()
    payload = json.loads(base64.b64decode(export["payload"].removeprefix("SQS1:")))
    assert payload["limits"]["items"] == [{"id": DREAMPIERCER, "open": True}]


async def test_addon_merge_bypasses_item_cap(softres_client: AsyncTestClient, discord_state: dict) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9511)
    code = sheet["code"]
    await softres_client.patch(f"/api/softres/{code}", json={"limits": {"items": [{"id": DREAMPIERCER, "cap": 1}]}})
    export = (await softres_client.get(f"/api/softres/{code}/addon")).json()
    payload = _sqr1(
        code=code,
        generated_at=export["generated_at"],
        seq=1,
        entries=[{"name": "Addon-One", "items": [DREAMPIERCER]}, {"name": "Addon-Two", "items": [DREAMPIERCER]}],
    )
    response = await softres_client.post(f"/api/softres/{code}/addon", json={"payload": payload})
    assert response.status_code == 200
    assert response.json()["status"] == "applied"
    entries = (await softres_client.get(f"/api/softres/{code}")).json()["entries"]
    assert {entry["character"] for entry in entries} == {"Addon One", "Addon Two"}


# --- Addon round trip: limits absent/set/cleared, no false conflict ----------------------------------------------


async def test_addon_round_trip_sets_then_clears_limits_without_a_false_conflict(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9512)
    code = sheet["code"]
    export = (await softres_client.get(f"/api/softres/{code}/addon")).json()
    made = export["generated_at"]

    async def upload(seq: int, *, limits: dict | None) -> dict:
        payload = _sqr1(code=code, generated_at=made, seq=seq, entries=[])
        if limits is not None:
            decoded = json.loads(base64.b64decode(payload.removeprefix("SQR1:")))
            decoded["limits"] = limits
            payload = "SQR1:" + base64.b64encode(json.dumps(decoded).encode()).decode()
        response = await softres_client.post(f"/api/softres/{code}/addon", json={"payload": payload})
        assert response.status_code == 200, response.text
        return response.json()

    # Absent (an older client, or this harness's _sqr1 default): leaves the sheet's own limits (none) alone.
    await upload(1, limits=None)
    assert (await softres_client.get(f"/api/softres/{code}")).json()["limits"] is None

    # Present: replaces them. Set for the first time on a sheet whose addon_fingerprint predates this feature.
    await upload(2, limits={"v": 1, "cap": 2})
    assert (await softres_client.get(f"/api/softres/{code}")).json()["limits"]["cap"] == 2

    # An object with only v clears them.
    await upload(3, limits={"v": 1})
    assert (await softres_client.get(f"/api/softres/{code}")).json()["limits"] is None


async def test_addon_export_always_includes_limits_even_when_empty(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9513)
    export = (await softres_client.get(f"/api/softres/{sheet['code']}/addon")).json()
    payload = json.loads(base64.b64decode(export["payload"].removeprefix("SQS1:")))
    assert payload["limits"] == {"v": 1}


# --- Gargul export note -------------------------------------------------------------------------------------------


async def test_gargul_export_fills_hard_reserve_note_from_item_note_or_why(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    sheet = await _create_sheet(
        softres_client, discord_state, discord_id=9514, hard_reserves=[SEED_OF_ETERNITY, WYRRAENDOR]
    )
    code = sheet["code"]
    await softres_client.patch(
        f"/api/softres/{code}",
        json={
            "limits": {
                "items": [{"id": SEED_OF_ETERNITY, "note": "For Legs"}],
                "why": {"hr": "Officer loot"},
            }
        },
    )
    response = await softres_client.get(f"/api/softres/{code}/gargul")
    assert response.status_code == 200
    payload = json.loads(zlib.decompress(base64.b64decode(response.json()["payload"])))
    notes = {row["id"]: row["note"] for row in payload["hardreserves"]}
    assert notes[SEED_OF_ETERNITY] == "For Legs"
    assert notes[WYRRAENDOR] == "Officer loot"


async def test_a_types_reason_reaches_the_addon_and_survives_a_change_elsewhere(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9531)
    code, why = sheet["code"], {"hr": "Tanks first", "kinds": {"cheap": "Repair gold", "crystals": "Repair bot"}}
    await softres_client.patch(f"/api/softres/{code}", json={"limits": {"cheap": "hr", "why": why}})
    await softres_client.patch(f"/api/softres/{code}", json={"title": "Renamed"})
    export = (await softres_client.get(f"/api/softres/{code}/addon")).json()
    payload = json.loads(base64.b64decode(export["payload"].removeprefix("SQS1:")))
    assert payload["limits"]["why"] == why
