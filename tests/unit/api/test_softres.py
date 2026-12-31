"""HTTP-level tests for ``/api/softres``: entry validation, locking, hide_reserves, identity, manager routes,
history, the ``SQS1:`` addon export, CSV, and the PUG Battle.net sign-in flow.

See ``local://softres-contract.md`` for the full HTTP contract.
"""

from __future__ import annotations

import base64
import csv
import json
from datetime import UTC, datetime, timedelta
from io import StringIO
from pathlib import Path
from typing import TYPE_CHECKING, Any
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import httpx
import pytest
from litestar.testing import AsyncTestClient
from sqlalchemy import select

from sidequest_api.app import create_app
from sidequest_api.domain.softres.services import SoftresService
from sidequest_api.domain.softres.softres_it import ImportedRaid
from sidequest_common.models import BattlenetCharacter, GroupSession, Member, WowCharacter
from sidequest_common.models import Pull as PullRow
from sidequest_common.models import SoftresEntry as SoftresEntryRow
from sidequest_common.models import SoftresSheet as SoftresSheetRow
from sidequest_common.schemas import (
    MAX_SOFTRES_ENTRIES,
    SOFTRES_ADDON_RETURN_PREFIX,
    SOFTRES_DISCORD_TIMEOUT_MESSAGE,
    SoftresEntryIn,
    SoftresItem,
    WowClass,
)
from sidequest_common.settings import APISettings, DatabaseSettings, WebSettings
from tests.conftest import GUILD_ID, TEST_API_KEY
from tests.unit.api.conftest import (
    OFFICER_ROLE_ID,
    _battlenet_transport,
    _discord_transport,
    _wowhead_transport,
    login_as,
)
from tests.unit.api.fake_battlenet import battlenet, forget_battlenet_state, item_document, transport

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from litestar import Litestar
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

__all__ = ("battlenet", "forget_battlenet_state")  # fixtures, used by name

FIXTURE_PAYLOAD = Path(__file__).parent / "fixtures" / "softres_v1.txt"

# Real Hyjal Summit loot ids (matching the reference fixture): Bandalar's Dreampiercer/Seed of Eternity, Ancient of
# Decay's Wyr'raendor/Seed of Unreason.
DREAMPIERCER = 278202
SEED_OF_ETERNITY = 278208
WYRRAENDOR = 278217
SEED_OF_UNREASON = 278271
UNKNOWN_ITEM = 999_999

SHEET_BODY = {"raid": "hyjal-summit", "title": "Hyjal Summit PUG"}


@pytest.fixture
async def softres_client(
    database_url: str,
    member_web_settings: WebSettings,
    discord_state: dict,
    battlenet_state: dict,
    battlenet: dict,
    wowhead_items: dict[int, dict],
) -> AsyncIterator[AsyncTestClient[Litestar]]:
    """Discord + Battle.net (both the member-link flow and the PUG softres flow) + fake Battle.net game data."""
    app = create_app(
        DatabaseSettings(URL=database_url),
        APISettings(KEY=TEST_API_KEY),
        member_web_settings,
        discord_transport=_discord_transport(discord_state),
        battlenet_transport=_battlenet_transport(battlenet_state),
        game_data_transport=transport(battlenet),
        wowhead_transport=_wowhead_transport(wowhead_items),
    )
    async with AsyncTestClient(app=app) as client:
        yield client


@pytest.fixture
def new_softres_app(
    database_url: str,
    member_web_settings: WebSettings,
    discord_state: dict,
    battlenet_state: dict,
    battlenet: dict,
    wowhead_items: dict[int, dict],
):
    """Factory for an independent app+client pair sharing the same database: a brand-new cookie session (not
    ``softres_client``'s), for scenarios that need a genuinely separate visitor. Reusing ``softres_client.app``
    itself in a second ``AsyncTestClient`` is unsafe (its MCP session manager rejects a second startup)."""

    def factory() -> Litestar:
        return create_app(
            DatabaseSettings(URL=database_url),
            APISettings(KEY=TEST_API_KEY),
            member_web_settings,
            discord_transport=_discord_transport(discord_state),
            battlenet_transport=_battlenet_transport(battlenet_state),
            game_data_transport=transport(battlenet),
            wowhead_transport=_wowhead_transport(wowhead_items),
        )

    return factory


async def _create_sheet(client: AsyncTestClient, discord_state: dict, *, discord_id: int, **overrides: object) -> dict:
    await login_as(client, discord_state, discord_id=discord_id)
    response = await client.post("/api/softres", json={**SHEET_BODY, **overrides})
    assert response.status_code == 201, response.text
    return response.json()


async def _sheet_row_id(db_sessionmaker: async_sessionmaker[AsyncSession], code: str):
    async with db_sessionmaker() as session:
        return (await session.execute(select(SoftresSheetRow.id).where(SoftresSheetRow.code == code))).scalar_one()


def _sqr1(
    *,
    code: str,
    raid: str = "Hyjal Summit",
    generated_at: str | None = None,
    seq: int,
    entries: list[dict],
    hard_reserves: list[int] | None = None,
    downed_bosses: list[str] | None = None,
    revived_bosses: list[str] | None = None,
    boss_plan: dict | None = None,
    loot: list[dict] | None = None,
    ended_at: int | None = None,
    rules: dict | None = None,
) -> str:
    """Builds a ``SQR1:`` addon-return string, like the SideQuest addon would upload."""
    payload: dict = {
        "v": 1,
        "code": code,
        "raid": raid,
        "generated_at": generated_at or datetime.now(UTC).isoformat(),
        "seq": seq,
        "entries": entries,
        "hard_reserves": hard_reserves or [],
        "downed_bosses": downed_bosses or [],
        "revived_bosses": revived_bosses or [],
    }
    if boss_plan is not None:
        payload["boss_plan"] = boss_plan
    if rules is not None:
        payload["rules"] = rules
    if loot is not None:
        payload["loot"] = loot
    if ended_at is not None:
        payload["ended_at"] = ended_at
    encoded = base64.b64encode(json.dumps(payload).encode()).decode()
    return f"{SOFTRES_ADDON_RETURN_PREFIX}{encoded}"


async def _softres_characters_document(characters: list[dict]) -> dict:
    """``/profile/user/wow`` shaped like Battle.net's, for the PUG softres Battle.net flow."""
    return {
        "_links": {"self": {"href": "https://us.api.blizzard.com/profile/user/wow"}},
        "wow_accounts": [
            {
                "id": 1,
                "characters": [
                    {
                        "character": {"href": "https://us.api.blizzard.com/profile/wow/character/x"},
                        "protected_character": {
                            "href": f"https://us.api.blizzard.com/profile/user/wow/protected-character/1-{c['id']}"
                        },
                        "name": c["name"],
                        "surname": c["surname"],
                        "id": c["id"],
                        "playable_class": {"id": c.get("class_id", 1), "name": "X"},
                        "playable_race": {"id": 1, "name": "Human"},
                        "gender": {"type": "MALE", "name": "Male"},
                        "faction": {"type": "ALLIANCE", "name": "Alliance"},
                        "level": c.get("level", 60),
                    }
                    for c in characters
                ],
            }
        ],
    }


async def link_softres_battlenet(
    client: AsyncTestClient,
    battlenet_state: dict,
    battlenet: dict,
    *,
    account_id: int,
    battletag: str,
    characters: list[dict],
    next_path: str | None = None,
) -> httpx.Response:
    """Drives the PUG soft-reserves Battle.net flow (no Discord sign-in, no member link) for ``characters``."""
    battlenet_state["user"] = {"sub": str(account_id), "id": account_id, "battletag": battletag}
    battlenet["documents"]["/profile/user/wow"] = await _softres_characters_document(characters)
    params = {"next": next_path} if next_path else {}
    start = await client.get("/auth/battlenet/softres", params=params, follow_redirects=False)
    state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
    return await client.get(
        "/auth/battlenet/callback", params={"code": "bnet-code", "state": state}, follow_redirects=False
    )


def _rare_item_document(item_id: int, name: str, version: str) -> dict:
    doc = item_document(item_id, name, version)
    doc["quality"] = {"type": "RARE", "name": "Rare"}
    doc["inventory_type"] = {"type": "TRINKET", "name": "Trinket"}
    doc["preview_item"]["quality"] = {"type": "RARE", "name": "Rare"}
    doc["preview_item"]["inventory_type"] = {"type": "TRINKET", "name": "Trinket"}
    return doc


# --- Raids ----------------------------------------------------------------------------------------------------


async def test_list_raids_has_three_raids_with_right_sizes_and_barrow_deeps_trash_last(
    softres_client: AsyncTestClient,
) -> None:
    response = await softres_client.get("/api/softres/raids")
    assert response.status_code == 200
    raids = {raid["slug"]: raid for raid in response.json()}
    assert set(raids) == {"barrow-deeps", "hyjal-summit", "onyxias-lair"}
    assert (raids["barrow-deeps"]["size"], raids["hyjal-summit"]["size"], raids["onyxias-lair"]["size"]) == (
        10,
        20,
        40,
    )
    assert raids["barrow-deeps"]["bosses"][-1]["name"] == "Trash"


# --- Create sheet gating ---------------------------------------------------------------------------------------


async def test_anonymous_create_sheet_is_401(softres_client: AsyncTestClient) -> None:
    assert (await softres_client.post("/api/softres", json=SHEET_BODY)).status_code == 401


async def test_non_guild_member_create_sheet_is_403(softres_client: AsyncTestClient, discord_state: dict) -> None:
    await login_as(softres_client, discord_state, discord_id=9001, is_guild_member=False)
    assert (await softres_client.post("/api/softres", json=SHEET_BODY)).status_code == 403


async def test_public_raid_import_is_member_only_and_preserves_addon_picks(
    softres_client: AsyncTestClient, discord_state: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = "/api/softres/import/softres-it"
    body = {"link": "https://softres.it/raid/AbCx1234"}
    loot = SoftresItem(id=UNKNOWN_ITEM, name="Extra helm", quality="RARE", slot="Head", boss=None)
    snapshot = ImportedRaid(
        code="AbCx1234",
        raid="hyjal-summit",
        locked=True,
        reserves_per_player=3,
        allow_double=True,
        hard_reserves=[UNKNOWN_ITEM],
        entries=[SoftresEntryIn(character="One Shoe", wow_class=WowClass.PALADIN, items=[DREAMPIERCER] * 3)],
        items={UNKNOWN_ITEM: loot},
    )
    fetch = AsyncMock(return_value=snapshot)
    monkeypatch.setattr("sidequest_api.domain.softres.controllers.fetch_raid", fetch)
    assert (await softres_client.post(url, json=body)).status_code == 401
    await login_as(softres_client, discord_state, discord_id=9098, is_guild_member=False)
    assert (await softres_client.post(url, json=body)).status_code == 403
    fetch.assert_not_awaited()

    await login_as(softres_client, discord_state, discord_id=9099)
    response = await softres_client.post(url, json=body)
    assert response.status_code == 201, response.text
    sheet = response.json()
    assert sheet["locked"]
    assert sheet["can_manage"]
    assert sheet["allow_double"]
    assert sheet["extra_items"] == [loot.model_dump()]
    code = sheet["code"]
    export = await softres_client.get(f"/api/softres/{code}/addon")
    data = json.loads(base64.b64decode(export.json()["payload"].removeprefix("SQS1:")))
    assert data["hard_reserves"] == [UNKNOWN_ITEM]
    assert data["entries"] == [{"name": "One-Shoe", "class": "PALADIN", "items": [DREAMPIERCER] * 3, "verified": False}]
    history = await softres_client.get(f"/api/softres/{code}/history")
    assert {row["action"] for row in history.json()} == {"created", "leader_added"}

    existing = await _create_sheet(softres_client, discord_state, discord_id=9099, hard_reserves=[SEED_OF_ETERNITY])
    into = {**body, "sheet_code": existing["code"]}
    response = await softres_client.post(url, json=into)
    assert response.status_code == 201, response.text
    filled = (await softres_client.get(f"/api/softres/{existing['code']}")).json()
    assert filled["title"] == existing["title"]
    assert filled["hard_reserves"] == [SEED_OF_ETERNITY, UNKNOWN_ITEM]
    assert filled["entries"][0]["items"] == [DREAMPIERCER] * 3
    assert filled["entries"][0]["character"] == "One Shoe"
    assert (await softres_client.post(url, json=into)).status_code == 409

    snapshot.hard_reserves.append(DREAMPIERCER)
    assert (await softres_client.post(url, json=body)).status_code == 400
    snapshot.entries.clear()
    snapshot.hard_reserves.clear()
    response = await softres_client.post(url, json=body)
    assert response.status_code == 400
    assert "no public reserves" in response.json()["detail"]
    assert {row["code"] for row in (await softres_client.get("/api/softres")).json()} == {code, existing["code"]}


# --- Entry validation --------------------------------------------------------------------------------------------


async def test_put_entry_rejects_empty_items(softres_client: AsyncTestClient, discord_state: dict) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9002)
    response = await softres_client.put(
        f"/api/softres/{sheet['code']}/entry", json={"character": "Empty Items", "items": []}
    )
    assert response.status_code == 400


async def test_put_entry_rejects_more_items_than_reserves_per_player(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9003, reserves_per_player=2)
    response = await softres_client.put(
        f"/api/softres/{sheet['code']}/entry",
        json={"character": "Too Many", "items": [DREAMPIERCER, SEED_OF_ETERNITY, WYRRAENDOR]},
    )
    assert response.status_code == 400


async def test_put_entry_rejects_unknown_item(softres_client: AsyncTestClient, discord_state: dict) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9004)
    response = await softres_client.put(
        f"/api/softres/{sheet['code']}/entry", json={"character": "Unknown Item", "items": [UNKNOWN_ITEM]}
    )
    assert response.status_code == 400


async def test_put_entry_rejects_hard_reserved_item(softres_client: AsyncTestClient, discord_state: dict) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9005, hard_reserves=[SEED_OF_ETERNITY])
    response = await softres_client.put(
        f"/api/softres/{sheet['code']}/entry", json={"character": "Hard Reserved", "items": [SEED_OF_ETERNITY]}
    )
    assert response.status_code == 400


async def test_put_entry_rejects_repeat_without_allow_double(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9006, allow_double=False)
    response = await softres_client.put(
        f"/api/softres/{sheet['code']}/entry",
        json={"character": "No Doubles", "items": [DREAMPIERCER, DREAMPIERCER]},
    )
    assert response.status_code == 400


async def test_put_entry_allows_repeat_with_allow_double(softres_client: AsyncTestClient, discord_state: dict) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9007, allow_double=True)
    response = await softres_client.put(
        f"/api/softres/{sheet['code']}/entry", json={"character": "Doubles OK", "items": [DREAMPIERCER, DREAMPIERCER]}
    )
    assert response.status_code == 200
    assert response.json()["entry"]["items"] == [DREAMPIERCER, DREAMPIERCER]


async def test_create_sheet_resolves_extra_items_and_accepts_them_on_an_entry(
    softres_client: AsyncTestClient, discord_state: dict, battlenet: dict
) -> None:
    version = battlenet["version"]
    battlenet["documents"]["/data/wow/item/90001"] = _rare_item_document(90001, "Leader's Trinket", version)
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9008, extra_items=[90001])
    assert sheet["extra_items"] == [
        {
            "id": 90001,
            "name": "Leader's Trinket",
            "slot": "Trinket",
            "quality": "RARE",
            "boss": None,
            "icon": None,
            "added": None,
        }
    ]
    response = await softres_client.put(
        f"/api/softres/{sheet['code']}/entry", json={"character": "Extra Item", "items": [90001]}
    )
    assert response.status_code == 200


async def test_create_sheet_rejects_unknown_extra_item(softres_client: AsyncTestClient, discord_state: dict) -> None:
    await login_as(softres_client, discord_state, discord_id=9009)
    response = await softres_client.post("/api/softres", json={**SHEET_BODY, "extra_items": [424242]})
    assert response.status_code == 400


# --- Locking ---------------------------------------------------------------------------------------------------


async def test_manual_lock_rejects_new_entries(softres_client: AsyncTestClient, discord_state: dict) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9010)
    locked = await softres_client.patch(f"/api/softres/{sheet['code']}", json={"locked": True})
    assert locked.status_code == 200
    assert locked.json()["locked"] is True
    response = await softres_client.put(
        f"/api/softres/{sheet['code']}/entry", json={"character": "Too Late", "items": [DREAMPIERCER]}
    )
    assert response.status_code == 409
    assert response.json()["detail"] == "locked"


async def test_locks_at_in_the_past_locks_the_sheet(softres_client: AsyncTestClient, discord_state: dict) -> None:
    past = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9011, locks_at=past)
    got = await softres_client.get(f"/api/softres/{sheet['code']}")
    assert got.json()["locked"] is True
    response = await softres_client.put(
        f"/api/softres/{sheet['code']}/entry", json={"character": "Past Lock", "items": [DREAMPIERCER]}
    )
    assert response.status_code == 409


async def test_manager_endpoints_ignore_the_lock(softres_client: AsyncTestClient, discord_state: dict) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9012)
    await softres_client.patch(f"/api/softres/{sheet['code']}", json={"locked": True})
    added = await softres_client.post(
        f"/api/softres/{sheet['code']}/entries", json={"character": "Whispered", "items": [DREAMPIERCER]}
    )
    assert added.status_code == 201
    entry_id = added.json()["id"]
    updated = await softres_client.put(
        f"/api/softres/{sheet['code']}/entries/{entry_id}",
        json={"character": "Whispered Fixed", "items": [SEED_OF_ETERNITY]},
    )
    assert updated.status_code == 200
    deleted = await softres_client.delete(f"/api/softres/{sheet['code']}/entries/{entry_id}")
    assert deleted.status_code == 204


# --- hide_reserves -----------------------------------------------------------------------------------------------


async def test_hide_reserves_hides_entries_from_a_raider_but_keeps_their_own(
    softres_client: AsyncTestClient, discord_state: dict, new_softres_app
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9013, hide_reserves=True)
    code = sheet["code"]
    async with (
        AsyncTestClient(app=new_softres_app()) as raider_a,
        AsyncTestClient(app=new_softres_app()) as raider_b,
    ):
        first = await raider_a.put(
            f"/api/softres/{code}/entry", json={"character": "Raider A", "items": [DREAMPIERCER]}
        )
        token_a = first.json()["token"]
        second = await raider_b.put(
            f"/api/softres/{code}/entry", json={"character": "Raider B", "items": [SEED_OF_ETERNITY]}
        )
        token_b = second.json()["token"]

        as_b = await raider_b.get(f"/api/softres/{code}", headers={"X-Softres-Token": token_b})
    body = as_b.json()
    assert body["hidden"] is True
    assert body["entries"] == []
    assert body["entry_count"] == 2
    assert body["mine"]["character"] == "Raider B"
    assert token_a  # sanity: both entries really got distinct tokens


async def test_hide_reserves_manager_sees_everything(softres_client: AsyncTestClient, discord_state: dict) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9014, hide_reserves=True)
    code = sheet["code"]
    await softres_client.put(f"/api/softres/{code}/entry", json={"character": "Raider A", "items": [DREAMPIERCER]})
    as_manager = await softres_client.get(f"/api/softres/{code}")
    body = as_manager.json()
    assert body["hidden"] is False
    assert len(body["entries"]) == 1


async def test_hide_reserves_after_lock_everyone_sees_all(
    softres_client: AsyncTestClient, discord_state: dict, new_softres_app
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9015, hide_reserves=True)
    code = sheet["code"]
    async with AsyncTestClient(app=new_softres_app()) as raider:
        put = await raider.put(f"/api/softres/{code}/entry", json={"character": "Raider A", "items": [DREAMPIERCER]})
        token = put.json()["token"]
        await softres_client.patch(f"/api/softres/{code}", json={"locked": True})

        as_raider = await raider.get(f"/api/softres/{code}", headers={"X-Softres-Token": token})
    body = as_raider.json()
    assert body["hidden"] is False
    assert len(body["entries"]) == 1


# --- Identity / ownership --------------------------------------------------------------------------------------


async def test_typed_entry_returns_a_token_once_and_requires_it_to_edit(
    softres_client: AsyncTestClient, discord_state: dict, new_softres_app
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9016)
    code = sheet["code"]
    async with AsyncTestClient(app=new_softres_app()) as visitor:
        created = await visitor.put(
            f"/api/softres/{code}/entry", json={"character": "Solo Name", "items": [DREAMPIERCER]}
        )
        assert created.status_code == 200
        token = created.json()["token"]
        assert token

        without_token = await visitor.put(
            f"/api/softres/{code}/entry", json={"character": "Solo Name", "items": [SEED_OF_ETERNITY]}
        )
        assert without_token.status_code == 409
        assert without_token.json()["detail"] == "taken"

        with_token = await visitor.put(
            f"/api/softres/{code}/entry",
            json={"character": "Solo Name", "items": [SEED_OF_ETERNITY]},
            headers={"X-Softres-Token": token},
        )
        assert with_token.status_code == 200
        assert with_token.json()["token"] is None
        assert with_token.json()["entry"]["items"] == [SEED_OF_ETERNITY]


async def test_discord_member_entry_is_edited_by_the_same_member(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9017)
    code = sheet["code"]
    first = await softres_client.put(
        f"/api/softres/{code}/entry", json={"character": "Disco Member", "items": [DREAMPIERCER]}
    )
    assert first.json()["entry"]["discord"] is True
    entry_id = first.json()["entry"]["id"]

    second = await softres_client.put(
        f"/api/softres/{code}/entry", json={"character": "Disco Member", "items": [SEED_OF_ETERNITY]}
    )
    assert second.status_code == 200
    assert second.json()["entry"]["id"] == entry_id
    assert second.json()["entry"]["items"] == [SEED_OF_ETERNITY]
    assert second.json()["token"] is None


async def test_put_replaces_own_entry_even_with_a_new_character_name(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9018)
    code = sheet["code"]
    first = await softres_client.put(
        f"/api/softres/{code}/entry", json={"character": "Old Name", "items": [DREAMPIERCER]}
    )
    entry_id = first.json()["entry"]["id"]

    renamed = await softres_client.put(
        f"/api/softres/{code}/entry", json={"character": "New Name", "items": [SEED_OF_ETERNITY]}
    )
    assert renamed.json()["entry"]["id"] == entry_id
    assert renamed.json()["entry"]["character"] == "New Name"

    listing = await softres_client.get(f"/api/softres/{code}")
    assert listing.json()["entry_count"] == 1


async def test_battlenet_character_claims_an_unverified_typed_entry(
    softres_client: AsyncTestClient, discord_state: dict, battlenet_state: dict, battlenet: dict, new_softres_app
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9019)
    code = sheet["code"]
    async with AsyncTestClient(app=new_softres_app()) as visitor:
        created = await visitor.put(
            f"/api/softres/{code}/entry", json={"character": "Claim Me", "items": [DREAMPIERCER]}
        )
        assert created.json()["entry"]["battlenet"] is False

        await link_softres_battlenet(
            visitor,
            battlenet_state,
            battlenet,
            account_id=301,
            battletag="Claimer#1111",
            characters=[{"id": 1, "name": "Claim", "surname": "Me", "class_id": 2, "level": 60}],
        )

        claimed = await visitor.put(
            f"/api/softres/{code}/entry", json={"character": "Claim Me", "items": [SEED_OF_ETERNITY]}
        )
        assert claimed.status_code == 200
        body = claimed.json()["entry"]
        assert body["battlenet"] is True
        assert body["class"] == "paladin"
        assert claimed.json()["token"] is None

    listing = await softres_client.get(f"/api/softres/{code}")
    assert listing.json()["entry_count"] == 1


async def test_signed_in_with_discord_and_matching_battlenet_character_sets_both_flags(
    softres_client: AsyncTestClient, discord_state: dict, battlenet_state: dict, battlenet: dict
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9020)
    code = sheet["code"]
    # _create_sheet already signed in via Discord; the same cookie session now also gets a softres Battle.net
    # identity, without ever calling /auth/battlenet/link.
    await link_softres_battlenet(
        softres_client,
        battlenet_state,
        battlenet,
        account_id=302,
        battletag="Both#2222",
        characters=[{"id": 2, "name": "Both", "surname": "Ways", "class_id": 3, "level": 60}],
    )
    response = await softres_client.put(
        f"/api/softres/{code}/entry", json={"character": "Both Ways", "items": [DREAMPIERCER]}
    )
    assert response.status_code == 200
    entry = response.json()["entry"]
    assert entry["discord"] is True
    assert entry["battlenet"] is True
    assert entry["class"] == "hunter"


async def test_typed_entry_then_discord_sign_in_same_name_is_upgraded_not_taken(
    softres_client: AsyncTestClient, discord_state: dict, new_softres_app
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9021)
    code = sheet["code"]
    async with AsyncTestClient(app=new_softres_app()) as visitor:
        # A fresh (not-yet-signed-in) visitor reserves by typed name first.
        created = await visitor.put(
            f"/api/softres/{code}/entry", json={"character": "Upgrade Me", "items": [DREAMPIERCER]}
        )
        token = created.json()["token"]
        assert token

        await login_as(visitor, discord_state, discord_id=9099)
        upgraded = await visitor.put(
            f"/api/softres/{code}/entry",
            json={"character": "Upgrade Me", "items": [SEED_OF_ETERNITY]},
            headers={"X-Softres-Token": token},
        )
        assert upgraded.status_code == 200
        assert upgraded.json()["entry"]["discord"] is True
        assert upgraded.json()["entry"]["items"] == [SEED_OF_ETERNITY]

    listing = await softres_client.get(f"/api/softres/{code}")
    assert listing.json()["entry_count"] == 1


async def test_racing_duplicate_name_insert_returns_409_not_500(
    softres_client: AsyncTestClient,
    discord_state: dict,
    db_sessionmaker: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9022)
    sheet_id = await _sheet_row_id(db_sessionmaker, sheet["code"])
    async with db_sessionmaker() as session:
        session.add(
            SoftresEntryRow(
                sheet_id=sheet_id, character="Race Condition", character_key="race condition", items=[DREAMPIERCER]
            )
        )
        await session.commit()

    # Simulate another request's uniqueness check having already passed (TOCTOU) while this one's INSERT still
    # races the database's own unique constraint.
    monkeypatch.setattr(SoftresService, "_find_by_name", AsyncMock(return_value=None))

    response = await softres_client.put(
        f"/api/softres/{sheet['code']}/entry", json={"character": "Race Condition", "items": [SEED_OF_ETERNITY]}
    )
    assert response.status_code == 409
    assert response.json()["detail"] == "taken"


async def test_identity_lists_linked_battlenet_characters_and_prefers_battlenet_on_name_clash(
    softres_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    await login_as(softres_client, discord_state, discord_id=9023)
    me = await softres_client.get("/api/me")
    member_id = me.json()["id"]

    async with db_sessionmaker() as session:
        member = await session.get(Member, member_id)
        assert member is not None
        member.battlenet_id = 123456
        member.battletag = "Nox#1234"
        member.battlenet_character_ids = [777]
        session.add(
            BattlenetCharacter(
                slug="nox-zul-linked", blizzard_id=777, name="Nox", surname="Zul", level=60, wow_class="warrior"
            )
        )
        await session.commit()

    identity = await softres_client.get("/api/softres/me")
    body = identity.json()
    by_name = {f"{c['name']} {c['surname']}": c for c in body["characters"]}
    assert by_name["Nox Zul"]["source"] == "battlenet"
    assert by_name["Nox Zul"]["class"] == "warrior"
    assert body["battlenet"] == {"battletag": "Nox#1234", "guild_linked": True}
    sheet = (await softres_client.post("/api/softres", json=SHEET_BODY)).json()
    path = f"/api/softres/{sheet['code']}/entry"
    verified = (await softres_client.put(path, json={"character": "Nox Zul", "items": [DREAMPIERCER]})).json()
    assert verified["entry"]["battlenet"] is True
    assert verified["entry"]["class"] == "warrior"
    typed = (await softres_client.put(path, json={"character": "Different Player", "items": [DREAMPIERCER]})).json()
    assert typed["entry"]["battlenet"] is False


# --- Manager permissions -----------------------------------------------------------------------------------------


async def test_boss_progress_is_shared_reversible_and_does_not_change_locked_reserves(
    softres_client: AsyncTestClient, discord_state: dict, new_softres_app
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9111)
    path = f"/api/softres/{sheet['code']}"
    await softres_client.put(f"{path}/entry", json={"character": "Raid Lead", "items": [DREAMPIERCER]})
    await softres_client.patch(path, json={"locked": True})
    mark = {"boss_status": {"name": "Bandalar", "down": True}}
    for name in ("Onyxia", "Trash", "Unassigned", "Added by the leader"):
        invalid = await softres_client.patch(path, json={"boss_status": {"name": name, "down": True}})
        assert invalid.status_code == 400
    for _ in range(2):
        marked = await softres_client.patch(path, json=mark)
        assert marked.json()["downed_bosses"] == ["Bandalar"]
    async with AsyncTestClient(app=new_softres_app()) as visitor:
        view = (await visitor.get(path)).json()
        assert view["downed_bosses"] == ["Bandalar"]
        assert view["entries"][0]["items"] == [DREAMPIERCER]
        await login_as(visitor, discord_state, discord_id=9112)
        assert (await visitor.patch(path, json=mark)).status_code == 403
    await softres_client.patch(path, json={"boss_status": {"name": "Ancient of Decay", "down": True}})
    undo = await softres_client.patch(path, json={"boss_status": {"name": "Bandalar", "down": False}})
    assert undo.json()["downed_bosses"] == ["Ancient of Decay"]
    assert undo.json()["locked"] is True


async def _hyjal_encounters(client: AsyncTestClient) -> list[str]:
    raids = {raid["slug"]: raid for raid in (await client.get("/api/softres/raids")).json()}
    return [boss["name"] for boss in raids["hyjal-summit"]["bosses"] if boss["name"] != "Trash"]


async def test_boss_plan_requires_manager(
    softres_client: AsyncTestClient, discord_state: dict, new_softres_app
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9113)
    path = f"/api/softres/{sheet['code']}"
    encounters = await _hyjal_encounters(softres_client)
    plan = {"boss_plan": {"order": encounters, "skipped": []}}
    async with AsyncTestClient(app=new_softres_app()) as anonymous_client:
        assert (await anonymous_client.patch(path, json=plan)).status_code == 401
    async with AsyncTestClient(app=new_softres_app()) as other_member:
        await login_as(other_member, discord_state, discord_id=9114)
        assert (await other_member.patch(path, json=plan)).status_code == 403
    assert (await softres_client.get(path)).json()["boss_plan"] is None


async def test_boss_plan_rejects_duplicate_unknown_or_missing_bosses(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9115)
    path = f"/api/softres/{sheet['code']}"
    encounters = await _hyjal_encounters(softres_client)

    missing = await softres_client.patch(path, json={"boss_plan": {"order": encounters[:-1], "skipped": []}})
    assert missing.status_code == 400

    duplicated = [*encounters, encounters[0]]
    dup_response = await softres_client.patch(path, json={"boss_plan": {"order": duplicated, "skipped": []}})
    assert dup_response.status_code == 400

    unknown = [*encounters[:-1], "Onyxia"]
    unknown_response = await softres_client.patch(path, json={"boss_plan": {"order": unknown, "skipped": []}})
    assert unknown_response.status_code == 400

    for pseudo in ("Trash", "Unassigned", "Added by the leader"):
        with_pseudo = [*encounters, pseudo]
        response = await softres_client.patch(path, json={"boss_plan": {"order": with_pseudo, "skipped": []}})
        assert response.status_code == 400

    not_in_order = await softres_client.patch(path, json={"boss_plan": {"order": encounters, "skipped": ["Onyxia"]}})
    assert not_in_order.status_code == 400

    duplicate_skip = await softres_client.patch(
        path, json={"boss_plan": {"order": encounters, "skipped": [encounters[0], encounters[0]]}}
    )
    assert duplicate_skip.status_code == 400

    assert (await softres_client.get(path)).json()["boss_plan"] is None


async def test_boss_plan_round_trip_reorders_and_skips_without_losing_picks(
    softres_client: AsyncTestClient, discord_state: dict, new_softres_app
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9116)
    code = sheet["code"]
    path = f"/api/softres/{code}"
    async with AsyncTestClient(app=new_softres_app()) as visitor:
        await visitor.put(f"{path}/entry", json={"character": "Plan Picker", "items": [DREAMPIERCER]})

    encounters = await _hyjal_encounters(softres_client)
    reordered = [encounters[1], encounters[0], *encounters[2:]]
    skipped = [encounters[1]]
    plan = {"order": reordered, "skipped": skipped}
    saved = await softres_client.patch(path, json={"boss_plan": plan})
    assert saved.status_code == 200
    body = saved.json()
    rules = {"late_rule": "full", "hr_kinds": []}
    assert body["boss_plan"] == {**plan, "extra_rule": "ms_os", **rules}
    assert body["entries"][0]["items"] == [DREAMPIERCER]

    await softres_client.patch(path, json={"boss_plan": {**plan, "extra_rule": "one_sr"}})
    fetched = await softres_client.get(path)
    assert fetched.json()["boss_plan"] == {**plan, "extra_rule": "one_sr", **rules}

    reset = await softres_client.patch(path, json={"boss_plan": {"order": encounters, "skipped": []}})
    assert reset.json()["boss_plan"] == {"order": encounters, "skipped": [], "extra_rule": "one_sr", **rules}


async def test_manager_route_is_401_when_signed_out(
    softres_client: AsyncTestClient, discord_state: dict, new_softres_app
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9024)
    async with AsyncTestClient(app=new_softres_app()) as anonymous_client:
        response = await anonymous_client.patch(f"/api/softres/{sheet['code']}", json={"title": "New Title"})
    assert response.status_code == 401


async def test_manager_route_401_and_403_for_non_creator(softres_client: AsyncTestClient, discord_state: dict) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9025)
    code = sheet["code"]

    await login_as(softres_client, discord_state, discord_id=9026)  # a different, non-officer member
    forbidden = await softres_client.patch(f"/api/softres/{code}", json={"title": "Hijacked"})
    assert forbidden.status_code == 403


async def test_officer_may_manage_another_members_sheet(softres_client: AsyncTestClient, discord_state: dict) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9027)
    code = sheet["code"]

    await login_as(softres_client, discord_state, discord_id=9028, roles=[OFFICER_ROLE_ID])
    response = await softres_client.patch(f"/api/softres/{code}", json={"title": "Officer Edited"})
    assert response.status_code == 200
    assert response.json()["title"] == "Officer Edited"


async def test_patch_ignores_a_raid_field(softres_client: AsyncTestClient, discord_state: dict) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9029)
    response = await softres_client.patch(f"/api/softres/{sheet['code']}", json={"raid": "onyxias-lair"})
    assert response.status_code == 200
    assert response.json()["raid"] == "hyjal-summit"


# --- History -------------------------------------------------------------------------------------------------


async def test_history_logs_reserved_changed_removed_claimed_and_leader_actions(
    softres_client: AsyncTestClient, discord_state: dict, battlenet_state: dict, battlenet: dict, new_softres_app
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9030)
    code = sheet["code"]

    async with AsyncTestClient(app=new_softres_app()) as visitor_one:
        reserved = await visitor_one.put(
            f"/api/softres/{code}/entry", json={"character": "History One", "items": [DREAMPIERCER]}
        )
        token = reserved.json()["token"]
        await visitor_one.put(
            f"/api/softres/{code}/entry",
            json={"character": "History One", "items": [SEED_OF_ETERNITY]},
            headers={"X-Softres-Token": token},
        )
        await visitor_one.delete(f"/api/softres/{code}/entry", headers={"X-Softres-Token": token})

    added = await softres_client.post(
        f"/api/softres/{code}/entries", json={"character": "Leader Added", "items": [DREAMPIERCER]}
    )
    entry_id = added.json()["id"]
    await softres_client.put(
        f"/api/softres/{code}/entries/{entry_id}", json={"character": "Leader Fixed", "items": [SEED_OF_ETERNITY]}
    )
    await softres_client.delete(f"/api/softres/{code}/entries/{entry_id}")

    async with AsyncTestClient(app=new_softres_app()) as visitor_two:
        await visitor_two.put(f"/api/softres/{code}/entry", json={"character": "Claim Target", "items": [WYRRAENDOR]})
        await link_softres_battlenet(
            visitor_two,
            battlenet_state,
            battlenet,
            account_id=303,
            battletag="Claimant#3333",
            characters=[{"id": 3, "name": "Claim", "surname": "Target", "level": 60}],
        )
        await visitor_two.put(
            f"/api/softres/{code}/entry", json={"character": "Claim Target", "items": [SEED_OF_UNREASON]}
        )

    history = await softres_client.get(f"/api/softres/{code}/history")
    assert history.status_code == 200
    actions = [row["action"] for row in history.json()]
    for expected in ("reserved", "changed", "removed", "claimed", "leader_added", "leader_changed", "leader_removed"):
        assert expected in actions, actions

    claimed_row = next(row for row in history.json() if row["action"] == "claimed")
    assert claimed_row["items_before"] == [WYRRAENDOR]
    assert claimed_row["items_after"] == [SEED_OF_UNREASON]

    changed_row = next(
        row for row in history.json() if row["action"] == "changed" and row["character"] == "History One"
    )
    assert changed_row["items_before"] == [DREAMPIERCER]
    assert changed_row["items_after"] == [SEED_OF_ETERNITY]


async def test_history_says_what_each_sheet_edit_changed(softres_client: AsyncTestClient, discord_state: dict) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9031)
    path = f"/api/softres/{sheet['code']}"
    order = await _hyjal_encounters(softres_client)

    async def edit(body: dict) -> dict:
        response = await softres_client.patch(path, json=body)
        assert response.status_code == 200, response.text
        return (await softres_client.get(f"{path}/history")).json()[0]

    assert (await edit({"hard_reserves": [DREAMPIERCER]}))["detail"] == "HR added: Dreampiercer"
    assert (await edit({"hard_reserves": []}))["detail"] == "HR removed: Dreampiercer"
    assert (await edit({"boss_status": {"name": order[0], "down": True}}))["detail"] == f"{order[0]} down"
    assert (await edit({"boss_status": {"name": order[0], "down": False}}))["detail"] == f"{order[0]} kill undone"
    plan = {"order": [order[1], order[0], *order[2:]], "skipped": [order[2]]}
    assert (await edit({"boss_plan": plan}))["detail"] == f"{order[2]} skipped. Boss order changed"
    row = await edit({"title": "New night", "reserves_per_player": 3, "locked": True})
    assert row["action"] == "locked"
    assert "to “New night”" in row["detail"]
    assert "SR limit changed from 2 to 3" in row["detail"]
    assert (await edit({"locked": False}))["detail"] is None

    added = await softres_client.post(f"{path}/entries", json={"character": "Typo Name", "items": [DREAMPIERCER]})
    await softres_client.put(
        f"{path}/entries/{added.json()['id']}", json={"character": "Right Name", "items": [DREAMPIERCER]}
    )
    history = (await softres_client.get(f"{path}/history")).json()
    assert history[0]["detail"] == "Renamed from Typo Name"

    payload = _sqr1(
        code=sheet["code"],
        seq=1,
        entries=[{"name": "Right-Name", "items": [WYRRAENDOR]}],
        hard_reserves=[DREAMPIERCER],
        downed_bosses=[order[1]],
    )
    response = await softres_client.post(ADDON_PATH_TEMPLATE.format(code=sheet["code"]), json={"payload": payload})
    assert response.status_code == 200, response.text
    settings = next(row for row in (await softres_client.get(f"{path}/history")).json() if row["action"] == "settings")
    assert settings["detail"] == f"HR added: Dreampiercer. {order[1]} down"
    assert settings["actor"].startswith("Addon: ")


# --- Delete and restore ------------------------------------------------------------------------------------------


async def test_deleted_sheet_is_hidden_then_restored_with_everything(
    softres_client: AsyncTestClient, discord_state: dict, new_softres_app
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9040)
    code, path = sheet["code"], f"/api/softres/{sheet['code']}"
    boss = (await _hyjal_encounters(softres_client))[0]
    await softres_client.patch(
        path, json={"hard_reserves": [SEED_OF_UNREASON], "boss_status": {"name": boss, "down": True}}
    )
    await softres_client.post(f"{path}/entries", json={"character": "Kept Pick", "items": [DREAMPIERCER]})
    exported = (await softres_client.get(f"{path}/addon")).json()["payload"]
    generated_at = json.loads(base64.b64decode(exported.removeprefix("SQS1:")))["generated_at"]
    before = (await softres_client.get(path)).json()

    assert (await softres_client.post(f"{path}/restore")).status_code == 404, "a live sheet has nothing to restore"
    assert (await softres_client.delete(path)).status_code == 204
    assert (await softres_client.get("/api/softres")).json() == []
    upload = {
        "payload": _sqr1(
            code=code,
            seq=1,
            generated_at=generated_at,
            entries=[{"name": "Kept-Pick", "items": [SEED_OF_ETERNITY]}],
            hard_reserves=[SEED_OF_UNREASON],
            downed_bosses=[boss],
        )
    }
    for response in (
        await softres_client.get(path),
        await softres_client.get(f"{path}/history"),
        await softres_client.patch(path, json={"title": "Ghost"}),
        await softres_client.delete(path),
        await softres_client.put(f"{path}/entry", json={"character": "Too Late", "items": [DREAMPIERCER]}),
        await softres_client.post(ADDON_PATH_TEMPLATE.format(code=code), json=upload),
    ):
        assert response.status_code == 404, response.text
    [row] = (await softres_client.get("/api/softres/deleted")).json()
    assert (row["code"], row["entry_count"]) == (code, 1)
    assert datetime.fromisoformat(row["erased_at"]) - datetime.fromisoformat(row["deleted_at"]) == timedelta(days=30)

    async with AsyncTestClient(app=new_softres_app()) as other:
        assert (await other.get("/api/softres/deleted")).status_code == 401
        assert (await other.post(f"{path}/restore")).status_code == 401
        await login_as(other, discord_state, discord_id=9041)
        assert (await other.get("/api/softres/deleted")).json() == []
        assert (await other.post(f"{path}/restore")).status_code == 403
    async with AsyncTestClient(app=new_softres_app()) as officer:
        await login_as(officer, discord_state, discord_id=9042, roles=[OFFICER_ROLE_ID])
        assert [sheet["code"] for sheet in (await officer.get("/api/softres/deleted")).json()] == [code]
        assert (await officer.post(f"{path}/restore")).status_code == 204

    after = (await softres_client.get(path)).json()
    for field in ("entries", "hard_reserves", "downed_bosses", "title", "locked", "can_manage"):
        assert after[field] == before[field]
    assert (await softres_client.get("/api/softres/deleted")).json() == []
    actions = [row["action"] for row in (await softres_client.get(f"{path}/history")).json()]
    assert actions[:2] == ["restored", "deleted"]
    assert "leader_added" in actions
    applied = await softres_client.post(ADDON_PATH_TEMPLATE.format(code=code), json=upload)
    assert applied.status_code == 200, "deleting and restoring is not a newer edit"


async def test_restore_gives_up_a_discord_group_that_started_another_sheet(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    async def start() -> str:
        response = await softres_client.post(
            CREATE_SHEET_FROM_DISCORD_PATH,
            json={
                "creator_discord_id": "9043",
                "raid": "hyjal-summit",
                "title": "Channel PUG",
                "channel_id": "1143",
                "invite_url": "https://discord.gg/abc",
                "session_id": str(uuid4()),
            },
            headers={"X-API-Key": TEST_API_KEY},
        )
        assert response.status_code == 201, response.text
        return response.json()["code"]

    await login_as(softres_client, discord_state, discord_id=9043)
    first = await start()
    await softres_client.delete(f"/api/softres/{first}")
    second = await start()
    assert (await softres_client.post(f"/api/softres/{first}/restore")).status_code == 204
    assert (await softres_client.get(f"/api/softres/{first}")).json()["discord"] is None
    assert (await softres_client.get(f"/api/softres/{second}")).json()["discord"]["status"] == "ready"


async def test_daily_purge_erases_only_sheets_past_retention(
    softres_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    codes = [(await _create_sheet(softres_client, discord_state, discord_id=9044))["code"] for _ in range(3)]
    for code in codes[:2]:
        await softres_client.delete(f"/api/softres/{code}")
    async with db_sessionmaker() as session:
        expired = (await session.execute(select(SoftresSheetRow).where(SoftresSheetRow.code == codes[0]))).scalar_one()
        expired.deleted_at = datetime.now(UTC) - timedelta(days=30, minutes=1)
        await session.commit()
    # Unreachable from the moment it expires, not only once the purge has run.
    assert [row["code"] for row in (await softres_client.get("/api/softres/deleted")).json()] == [codes[1]]
    assert (await softres_client.post(f"/api/softres/{codes[0]}/restore")).status_code == 404

    purge = await softres_client.post(f"/api/guilds/{GUILD_ID}/groups/purge", headers={"X-API-Key": TEST_API_KEY})
    assert purge.status_code == 200, purge.text
    async with db_sessionmaker() as session:
        left = set((await session.execute(select(SoftresSheetRow.code))).scalars())
    assert left == set(codes[1:])


# --- 100-entry cap -----------------------------------------------------------------------------------------------


async def test_sheet_caps_at_100_entries(
    softres_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9031)
    sheet_id = await _sheet_row_id(db_sessionmaker, sheet["code"])
    async with db_sessionmaker() as session:
        for i in range(MAX_SOFTRES_ENTRIES):
            session.add(
                SoftresEntryRow(
                    sheet_id=sheet_id, character=f"Filler {i}", character_key=f"filler {i}", items=[DREAMPIERCER]
                )
            )
        await session.commit()

    response = await softres_client.put(
        f"/api/softres/{sheet['code']}/entry", json={"character": "One Too Many", "items": [DREAMPIERCER]}
    )
    assert response.status_code == 409
    assert response.json()["detail"] == "full"


# --- SQS1 addon export -----------------------------------------------------------------------------------------


async def test_addon_export_url_is_absolute(softres_client: AsyncTestClient, discord_state: dict) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9032)
    response = await softres_client.get(f"/api/softres/{sheet['code']}/addon")
    assert response.status_code == 200
    payload = response.json()["payload"]
    decoded = json.loads(base64.b64decode(payload.removeprefix("SQS1:")))
    assert decoded["url"] == f"http://localhost:8000/softres/sheet/?id={sheet['code']}"


async def test_addon_export_extra_item_quality_is_mapped_to_an_int(
    softres_client: AsyncTestClient, discord_state: dict, battlenet: dict
) -> None:
    battlenet["documents"]["/data/wow/item/90002"] = _rare_item_document(90002, "Uncommon Bauble", battlenet["version"])
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9033, extra_items=[90002])
    code = sheet["code"]
    await softres_client.put(f"/api/softres/{code}/entry", json={"character": "Extra Fan", "items": [90002]})

    response = await softres_client.get(f"/api/softres/{code}/addon")
    decoded = json.loads(base64.b64decode(response.json()["payload"].removeprefix("SQS1:")))
    item = next(item for item in decoded["items"] if item["id"] == 90002)
    assert item["quality"] == 3  # RARE


async def test_addon_export_includes_boss_plan_only_when_set(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9037)
    code = sheet["code"]
    path = f"/api/softres/{code}"

    unset = await softres_client.get(f"{path}/addon")
    decoded = json.loads(base64.b64decode(unset.json()["payload"].removeprefix("SQS1:")))
    assert "boss_plan" not in decoded

    encounters = await _hyjal_encounters(softres_client)
    skipped = [encounters[-1]]
    await softres_client.patch(path, json={"boss_plan": {"order": encounters, "skipped": skipped}})

    response = await softres_client.get(f"{path}/addon")
    decoded = json.loads(base64.b64decode(response.json()["payload"].removeprefix("SQS1:")))
    assert decoded["boss_plan"] == {"order": encounters, "skipped": skipped}
    assert "rules" not in decoded

    rules = {"late_rule": "half", "hr_kinds": ["patterns"]}
    await softres_client.patch(path, json={"boss_plan": {"order": encounters, "skipped": skipped, **rules}})
    # An older addon or site tab that only knows the route keeps them.
    await softres_client.patch(path, json={"boss_plan": {"order": encounters, "skipped": skipped}})
    response = await softres_client.get(f"{path}/addon")
    decoded = json.loads(base64.b64decode(response.json()["payload"].removeprefix("SQS1:")))
    assert decoded["rules"] == {"late": "half", "hr_kinds": ["patterns"]}
    detail = (await softres_client.get(f"{path}/history")).json()
    assert any("Late players: half the SRs" in (row["detail"] or "") for row in detail)


@pytest.mark.parametrize(("rule", "allowed"), [("full", 3), ("half", 2), ("one", 1), ("none", 0)])
async def test_late_rule_caps_new_players_but_keeps_existing_picks(
    softres_client: AsyncTestClient, new_softres_app, discord_state: dict, rule: str, allowed: int
) -> None:
    sheet = await _create_sheet(
        softres_client, discord_state, discord_id=9041, reserves_per_player=3, allow_double=True
    )
    path = f"/api/softres/{sheet['code']}"
    encounters = await _hyjal_encounters(softres_client)
    plan = {"order": encounters, "skipped": [], "late_rule": rule}
    assert (await softres_client.patch(path, json={"boss_plan": plan})).status_code == 200
    picks = [DREAMPIERCER] * 3

    async with AsyncTestClient(app=new_softres_app()) as visitor:

        async def reserve(name: str, count: int, token: str = ""):
            headers = {"X-Softres-Token": token} if token else {}
            return await visitor.put(f"{path}/entry", json={"character": name, "items": picks[:count]}, headers=headers)

        early = await reserve("Early Bird", 3)
        assert early.status_code == 200, early.text
        down = {"boss_status": {"name": encounters[0], "down": True}}
        assert (await softres_client.patch(path, json=down)).status_code == 200

        assert (await reserve("Early Bird", 3, early.json()["token"])).status_code == 200
        if allowed < 3:
            over = await reserve("Late Bird", allowed + 1)
            assert over.status_code == 400
            assert "The raid has started" in over.json()["detail"]
        if allowed:
            assert (await reserve("Late Bird", allowed)).status_code == 200


async def test_addon_rules_reach_the_sheet_and_an_older_addon_leaves_them(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9042)
    path = f"/api/softres/{sheet['code']}"
    exported = json.loads(
        base64.b64decode((await softres_client.get(f"{path}/addon")).json()["payload"].removeprefix("SQS1:"))
    )
    made = exported["generated_at"]

    async def upload(seq: int, *, rules: dict | None = None, downed: list[str] | None = None) -> dict:
        payload = _sqr1(code=sheet["code"], generated_at=made, seq=seq, entries=[], rules=rules, downed_bosses=downed)
        response = await softres_client.post(f"{path}/addon", json={"payload": payload})
        assert response.status_code == 200, response.text
        return (await softres_client.get(path)).json()["boss_plan"]

    plan = await upload(2, rules={"late": "one", "hr_kinds": ["patterns", "boe"]})
    assert (plan["late_rule"], plan["hr_kinds"]) == ("one", ["boe", "patterns"])
    plan = await upload(3, downed=[plan["order"][0]])
    assert (plan["late_rule"], plan["hr_kinds"]) == ("one", ["boe", "patterns"])


async def test_addon_export_matches_the_reference_fixture_structurally(
    softres_client: AsyncTestClient, discord_state: dict, battlenet_state: dict, battlenet: dict, new_softres_app
) -> None:
    sheet = await _create_sheet(
        softres_client,
        discord_state,
        discord_id=9034,
        reserves_per_player=2,
        allow_double=True,
        hard_reserves=[SEED_OF_ETERNITY],
    )
    code = sheet["code"]

    async with AsyncTestClient(app=new_softres_app()) as legs_client:
        await link_softres_battlenet(
            legs_client,
            battlenet_state,
            battlenet,
            account_id=304,
            battletag="Legs#4444",
            characters=[{"id": 4, "name": "Legs", "surname": "Behindhead", "class_id": 2, "level": 60}],
        )
        await legs_client.put(
            f"/api/softres/{code}/entry", json={"character": "Legs Behindhead", "items": [DREAMPIERCER, WYRRAENDOR]}
        )

    added = await softres_client.post(
        f"/api/softres/{code}/entries",
        json={"character": "Zoë Dawnfeather", "class": "priest", "items": [SEED_OF_UNREASON, SEED_OF_UNREASON]},
    )
    assert added.status_code == 201

    async with AsyncTestClient(app=new_softres_app()) as nox_client:
        await nox_client.put(f"/api/softres/{code}/entry", json={"character": "Nox", "items": [DREAMPIERCER]})

    await softres_client.patch(f"/api/softres/{code}", json={"locked": True})

    response = await softres_client.get(f"/api/softres/{code}/addon")
    ours = json.loads(base64.b64decode(response.json()["payload"].removeprefix("SQS1:")))

    reference_raw = FIXTURE_PAYLOAD.read_text().strip()
    reference = json.loads(base64.b64decode(reference_raw.removeprefix("SQS1:")))

    assert ours.pop("downed_bosses") == []
    for field in ("code", "url", "generated_at"):
        ours.pop(field, None)
        reference.pop(field, None)
    assert ours == reference


# --- CSV -----------------------------------------------------------------------------------------------------


async def test_csv_has_header_and_one_row_per_entry(
    softres_client: AsyncTestClient, discord_state: dict, new_softres_app
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9035, reserves_per_player=1)
    code = sheet["code"]
    async with (
        AsyncTestClient(app=new_softres_app()) as raider_one,
        AsyncTestClient(app=new_softres_app()) as raider_two,
    ):
        await raider_one.put(f"/api/softres/{code}/entry", json={"character": "CSV One", "items": [DREAMPIERCER]})
        await raider_two.put(f"/api/softres/{code}/entry", json={"character": "CSV Two", "items": [SEED_OF_ETERNITY]})

    response = await softres_client.get(f"/api/softres/{code}/csv")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(StringIO(response.text)))
    assert rows[0] == ["character", "class", "item_id", "item", "boss", "note", "updated_at"]
    assert len(rows) == 3
    characters = {row[0] for row in rows[1:]}
    assert characters == {"CSV One", "CSV Two"}


async def test_csv_neutralises_formula_injection_in_character_and_note(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9036, reserves_per_player=1)
    code = sheet["code"]
    await softres_client.put(
        f"/api/softres/{code}/entry", json={"character": "=cmd", "items": [DREAMPIERCER], "note": "+evil"}
    )

    response = await softres_client.get(f"/api/softres/{code}/csv")
    rows = list(csv.reader(StringIO(response.text)))
    row = rows[1]
    assert row[0] == "'=cmd"
    assert row[5] == "'+evil"


# --- PUG Battle.net flow ---------------------------------------------------------------------------------------


async def test_softres_start_without_discord_sets_state_and_redirects(softres_client: AsyncTestClient) -> None:
    response = await softres_client.get("/auth/battlenet/softres", follow_redirects=False)
    assert response.status_code == 302
    location = urlparse(response.headers["location"])
    assert (location.scheme, location.netloc, location.path) == ("https", "oauth.battle.net", "/authorize")
    assert parse_qs(location.query)["state"]


async def test_softres_callback_stores_session_and_redirects_to_next(
    softres_client: AsyncTestClient, battlenet_state: dict, battlenet: dict
) -> None:
    response = await link_softres_battlenet(
        softres_client,
        battlenet_state,
        battlenet,
        account_id=401,
        battletag="PugPlayer#5555",
        characters=[{"id": 5, "name": "Pug", "surname": "Player", "class_id": 5, "level": 60}],
        next_path="/softres/sheet/?id=abcdefgh",
    )
    assert response.status_code == 302
    assert response.headers["location"] == "/softres/sheet/?id=abcdefgh"

    identity = await softres_client.get("/api/softres/me")
    body = identity.json()
    assert body["battlenet"] == {"battletag": "PugPlayer#5555", "guild_linked": False}
    assert any(c["name"] == "Pug" and c["surname"] == "Player" for c in body["characters"])


async def test_forget_battlenet_clears_the_softres_session(
    softres_client: AsyncTestClient, battlenet_state: dict, battlenet: dict
) -> None:
    await link_softres_battlenet(
        softres_client,
        battlenet_state,
        battlenet,
        account_id=402,
        battletag="Forgettable#6666",
        characters=[{"id": 6, "name": "Forget", "surname": "Me", "level": 60}],
    )
    assert (await softres_client.get("/api/softres/me")).json()["battlenet"] is not None

    forgotten = await softres_client.post("/api/softres/me/battlenet/forget")
    assert forgotten.status_code == 204
    assert (await softres_client.get("/api/softres/me")).json()["battlenet"] is None


# --- Discord one-click PUG group ----------------------------------------------------------------------------

DISCORD_REQUESTS_PATH = f"/api/guilds/{GUILD_ID}/softres/discord-requests"


async def test_request_discord_sets_requested_and_bot_lists_it(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9040)
    code = sheet["code"]
    response = await softres_client.post(f"/api/softres/{code}/discord")
    assert response.status_code == 201
    assert response.json()["discord"]["status"] == "requested"

    listing = await softres_client.get(DISCORD_REQUESTS_PATH, headers={"X-API-Key": TEST_API_KEY})
    assert listing.status_code == 200
    requests = listing.json()
    assert len(requests) == 1
    assert requests[0]["code"] == code
    assert requests[0]["requester_discord_id"] == "9040"
    assert requests[0]["sheet_url"] == f"http://localhost:8000/softres/sheet/?id={code}"


async def test_ack_ready_shows_invite_to_an_anonymous_viewer(
    softres_client: AsyncTestClient, discord_state: dict, new_softres_app
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9041)
    code = sheet["code"]
    await softres_client.post(f"/api/softres/{code}/discord")
    ack = await softres_client.post(
        f"{DISCORD_REQUESTS_PATH}/{code}",
        json={"ok": True, "invite_url": "https://discord.gg/abc123", "channel_id": "555", "session_id": str(uuid4())},
        headers={"X-API-Key": TEST_API_KEY},
    )
    assert ack.status_code == 204

    async with AsyncTestClient(app=new_softres_app()) as anon:
        body = (await anon.get(f"/api/softres/{code}")).json()
    assert body["discord"]["status"] == "ready"
    assert body["discord"]["invite_url"] == "https://discord.gg/abc123"
    assert body["discord"]["channel_url"] == f"https://discord.com/channels/{GUILD_ID}/555"


async def test_ack_error_sets_failed_with_message_and_allows_retry(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9042)
    code = sheet["code"]
    await softres_client.post(f"/api/softres/{code}/discord")
    ack = await softres_client.post(
        f"{DISCORD_REQUESTS_PATH}/{code}",
        json={"ok": False, "error": "You're not in the SideQuest Discord server."},
        headers={"X-API-Key": TEST_API_KEY},
    )
    assert ack.status_code == 204

    sheet_body = (await softres_client.get(f"/api/softres/{code}")).json()
    assert sheet_body["discord"]["status"] == "failed"
    assert sheet_body["discord"]["error"] == "You're not in the SideQuest Discord server."

    retry = await softres_client.post(f"/api/softres/{code}/discord")
    assert retry.status_code == 201
    assert retry.json()["discord"]["status"] == "requested"


async def test_request_discord_is_409_busy_while_requested_or_ready(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9043)
    code = sheet["code"]
    await softres_client.post(f"/api/softres/{code}/discord")
    busy = await softres_client.post(f"/api/softres/{code}/discord")
    assert busy.status_code == 409
    assert busy.json()["detail"] == "discord_busy"


async def test_double_ack_is_409(softres_client: AsyncTestClient, discord_state: dict) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9044)
    code = sheet["code"]
    await softres_client.post(f"/api/softres/{code}/discord")
    first = await softres_client.post(
        f"{DISCORD_REQUESTS_PATH}/{code}",
        json={"ok": True, "invite_url": "https://discord.gg/first", "channel_id": "1", "session_id": str(uuid4())},
        headers={"X-API-Key": TEST_API_KEY},
    )
    assert first.status_code == 204
    second = await softres_client.post(
        f"{DISCORD_REQUESTS_PATH}/{code}",
        json={"ok": True, "invite_url": "https://discord.gg/second", "channel_id": "2", "session_id": str(uuid4())},
        headers={"X-API-Key": TEST_API_KEY},
    )
    assert second.status_code == 409


async def test_request_discord_requires_manager(softres_client: AsyncTestClient, discord_state: dict) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9045)
    code = sheet["code"]
    await login_as(softres_client, discord_state, discord_id=9046)
    response = await softres_client.post(f"/api/softres/{code}/discord")
    assert response.status_code == 403


async def test_bot_discord_routes_need_the_api_key(softres_client: AsyncTestClient, discord_state: dict) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9047)
    code = sheet["code"]
    listing = await softres_client.get(DISCORD_REQUESTS_PATH)
    assert listing.status_code == 401
    ack = await softres_client.post(f"{DISCORD_REQUESTS_PATH}/{code}", json={"ok": True})
    assert ack.status_code == 401


async def test_ended_group_session_shows_ended_and_allows_retry(
    softres_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9048)
    code = sheet["code"]
    await softres_client.post(f"/api/softres/{code}/discord")
    session_id = uuid4()
    ack = await softres_client.post(
        f"{DISCORD_REQUESTS_PATH}/{code}",
        json={
            "ok": True,
            "invite_url": "https://discord.gg/ended",
            "channel_id": "99",
            "session_id": str(session_id),
        },
        headers={"X-API-Key": TEST_API_KEY},
    )
    assert ack.status_code == 204
    async with db_sessionmaker() as session:
        session.add(
            GroupSession(
                id=session_id,
                discord_channel_id=99,
                channel_name="pug-ended",
                kind="raid",
                creator_discord_id=9048,
                owner_discord_id=9048,
                started_at=datetime.now(UTC) - timedelta(hours=1),
                ended_at=datetime.now(UTC),
            )
        )
        await session.commit()

    body = (await softres_client.get(f"/api/softres/{code}")).json()
    assert body["discord"]["status"] == "ended"

    retry = await softres_client.post(f"/api/softres/{code}/discord")
    assert retry.status_code == 201
    assert retry.json()["discord"]["status"] == "requested"


async def test_stale_request_reads_as_failed_and_is_not_listed_for_the_bot(
    softres_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9049)
    code = sheet["code"]
    await softres_client.post(f"/api/softres/{code}/discord")

    row_id = await _sheet_row_id(db_sessionmaker, code)
    async with db_sessionmaker() as session:
        row = await session.get(SoftresSheetRow, row_id)
        assert row is not None
        row.discord_requested_at = datetime.now(UTC) - timedelta(minutes=11)
        await session.commit()

    body = (await softres_client.get(f"/api/softres/{code}")).json()
    assert body["discord"]["status"] == "failed"
    assert body["discord"]["error"] == SOFTRES_DISCORD_TIMEOUT_MESSAGE

    listing = await softres_client.get(DISCORD_REQUESTS_PATH, headers={"X-API-Key": TEST_API_KEY})
    assert code not in [row["code"] for row in listing.json()]


async def test_create_sheet_with_discord_group_requests_immediately(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    await login_as(softres_client, discord_state, discord_id=9050)
    response = await softres_client.post("/api/softres", json={**SHEET_BODY, "discord_group": True})
    assert response.status_code == 201
    assert response.json()["discord"]["status"] == "requested"


async def test_sqs1_export_includes_discord_key_only_when_ready(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9051)
    code = sheet["code"]
    requested_payload = (await softres_client.get(f"/api/softres/{code}/addon")).json()["payload"]
    requested_decoded = json.loads(base64.b64decode(requested_payload.removeprefix("SQS1:")))
    assert "discord" not in requested_decoded

    await softres_client.post(f"/api/softres/{code}/discord")
    await softres_client.post(
        f"{DISCORD_REQUESTS_PATH}/{code}",
        json={
            "ok": True,
            "invite_url": "https://discord.gg/export",
            "channel_id": "321",
            "session_id": str(uuid4()),
        },
        headers={"X-API-Key": TEST_API_KEY},
    )
    ready_payload = (await softres_client.get(f"/api/softres/{code}/addon")).json()["payload"]
    ready_decoded = json.loads(base64.b64decode(ready_payload.removeprefix("SQS1:")))
    assert ready_decoded["discord"] == "https://discord.gg/export"


DISCORD_GROUPS_PATH = f"/api/guilds/{GUILD_ID}/softres/discord-groups"
CREATE_SHEET_FROM_DISCORD_PATH = f"/api/guilds/{GUILD_ID}/softres/sheets"


async def test_discord_group_404_for_unknown_channel(softres_client: AsyncTestClient) -> None:
    response = await softres_client.get(f"{DISCORD_GROUPS_PATH}/918273645", headers={"X-API-Key": TEST_API_KEY})
    assert response.status_code == 404


async def test_discord_group_requires_the_api_key(softres_client: AsyncTestClient) -> None:
    response = await softres_client.get(f"{DISCORD_GROUPS_PATH}/918273645")
    assert response.status_code == 401


async def test_discord_group_lists_speakers_and_excludes_unmatched(
    softres_client: AsyncTestClient,
    discord_state: dict,
    new_softres_app,
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9100)
    code = sheet["code"]
    channel_id = 778899001122

    await login_as(softres_client, discord_state, discord_id=9101, username="signedentry")
    signed_entry = await softres_client.put(
        f"/api/softres/{code}/entry", json={"character": "Disco Signer", "items": [DREAMPIERCER]}
    )
    assert signed_entry.status_code == 200

    await login_as(softres_client, discord_state, discord_id=9102, username="charlinked")

    async with AsyncTestClient(app=new_softres_app()) as visitor:
        matched = await visitor.put(
            f"/api/softres/{code}/entry", json={"character": "Matched Name", "items": [SEED_OF_ETERNITY]}
        )
        assert matched.status_code == 200
        unmatched = await visitor.put(
            f"/api/softres/{code}/entry", json={"character": "No Match Here", "items": [WYRRAENDOR]}
        )
        assert unmatched.status_code == 200

    row_id = await _sheet_row_id(db_sessionmaker, code)
    async with db_sessionmaker() as session:
        row = await session.get(SoftresSheetRow, row_id)
        assert row is not None
        row.discord_channel_id = channel_id
        member_9102_id = (await session.execute(select(Member.id).where(Member.discord_id == 9102))).scalar_one()
        session.add(
            WowCharacter(
                name="Matched", surname="Name", realm="forever", key="matched-name-forever", member_id=member_9102_id
            )
        )
        await session.commit()

    response = await softres_client.get(f"{DISCORD_GROUPS_PATH}/{channel_id}", headers={"X-API-Key": TEST_API_KEY})
    assert response.status_code == 200
    body = response.json()
    assert body["code"] == code
    assert body["title"] == sheet["title"]
    assert body["sheet_url"].endswith(f"/softres/sheet/?id={code}")
    assert set(body["speaker_discord_ids"]) == {"9100", "9101", "9102"}


async def test_create_sheet_from_discord_group_is_ready_with_invite(softres_client: AsyncTestClient) -> None:
    response = await softres_client.post(
        CREATE_SHEET_FROM_DISCORD_PATH,
        json={
            "creator_discord_id": "9200",
            "raid": "hyjal-summit",
            "title": "Hyjal Summit PUG",
            "channel_id": "1111",
            "session_id": str(uuid4()),
            "invite_url": "https://discord.gg/fromdiscord",
        },
        headers={"X-API-Key": TEST_API_KEY},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    code = body["code"]
    assert body["sheet_url"].endswith(f"/softres/sheet/?id={code}")

    sheet = (await softres_client.get(f"/api/softres/{code}")).json()
    assert sheet["discord"]["status"] == "ready"
    assert sheet["discord"]["invite_url"] == "https://discord.gg/fromdiscord"
    assert sheet["discord"]["channel_url"].endswith("/1111")


async def test_create_sheet_from_discord_group_unknown_raid_is_400(softres_client: AsyncTestClient) -> None:
    response = await softres_client.post(
        CREATE_SHEET_FROM_DISCORD_PATH,
        json={
            "creator_discord_id": "9201",
            "raid": "not-a-raid",
            "title": "Nope PUG",
            "channel_id": "1112",
            "session_id": str(uuid4()),
        },
        headers={"X-API-Key": TEST_API_KEY},
    )
    assert response.status_code == 400


async def test_create_sheet_from_discord_group_non_guild_creator_is_403(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    await login_as(softres_client, discord_state, discord_id=9202, is_guild_member=False)
    response = await softres_client.post(
        CREATE_SHEET_FROM_DISCORD_PATH,
        json={
            "creator_discord_id": "9202",
            "raid": "hyjal-summit",
            "title": "Hyjal Summit PUG",
            "channel_id": "1113",
            "session_id": str(uuid4()),
        },
        headers={"X-API-Key": TEST_API_KEY},
    )
    assert response.status_code == 403


async def test_create_sheet_from_discord_group_duplicate_channel_is_409_with_existing_code(
    softres_client: AsyncTestClient,
) -> None:
    channel_id = "1114"
    first = await softres_client.post(
        CREATE_SHEET_FROM_DISCORD_PATH,
        json={
            "creator_discord_id": "9203",
            "raid": "hyjal-summit",
            "title": "Hyjal Summit PUG",
            "channel_id": channel_id,
            "session_id": str(uuid4()),
        },
        headers={"X-API-Key": TEST_API_KEY},
    )
    assert first.status_code == 201
    first_code = first.json()["code"]

    second = await softres_client.post(
        CREATE_SHEET_FROM_DISCORD_PATH,
        json={
            "creator_discord_id": "9204",
            "raid": "hyjal-summit",
            "title": "Hyjal Summit PUG Two",
            "channel_id": channel_id,
            "session_id": str(uuid4()),
        },
        headers={"X-API-Key": TEST_API_KEY},
    )
    assert second.status_code == 409
    assert second.json()["detail"] == "already_linked"
    assert second.json()["extra"]["code"] == first_code


async def test_create_sheet_from_discord_group_requires_the_api_key(softres_client: AsyncTestClient) -> None:
    response = await softres_client.post(
        CREATE_SHEET_FROM_DISCORD_PATH,
        json={
            "creator_discord_id": "9205",
            "raid": "hyjal-summit",
            "title": "Hyjal Summit PUG",
            "channel_id": "1115",
            "session_id": str(uuid4()),
        },
    )
    assert response.status_code == 401


async def test_create_sheet_from_discord_group_creator_gets_can_manage_when_signed_in(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    response = await softres_client.post(
        CREATE_SHEET_FROM_DISCORD_PATH,
        json={
            "creator_discord_id": "9206",
            "raid": "hyjal-summit",
            "title": "Hyjal Summit PUG",
            "channel_id": "1116",
            "session_id": str(uuid4()),
        },
        headers={"X-API-Key": TEST_API_KEY},
    )
    assert response.status_code == 201
    code = response.json()["code"]

    await login_as(softres_client, discord_state, discord_id=9206)
    sheet = (await softres_client.get(f"/api/softres/{code}")).json()
    assert sheet["can_manage"] is True


# --- Addon return (SQR1:) apply ------------------------------------------------------------------------------

ADDON_PATH_TEMPLATE = "/api/softres/{code}/addon"


async def test_apply_addon_update_anonymous_is_401(
    softres_client: AsyncTestClient, discord_state: dict, new_softres_app
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9300)
    body = {"payload": _sqr1(code=sheet["code"], seq=1, entries=[])}
    async with AsyncTestClient(app=new_softres_app()) as anonymous_client:
        response = await anonymous_client.post(ADDON_PATH_TEMPLATE.format(code=sheet["code"]), json=body)
    assert response.status_code == 401


async def test_apply_addon_update_non_manager_is_403(softres_client: AsyncTestClient, discord_state: dict) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9301)
    body = {"payload": _sqr1(code=sheet["code"], seq=1, entries=[])}
    await login_as(softres_client, discord_state, discord_id=9302)  # a different, non-officer member
    response = await softres_client.post(ADDON_PATH_TEMPLATE.format(code=sheet["code"]), json=body)
    assert response.status_code == 403


async def test_apply_addon_update_officer_may_apply_another_members_sheet(
    softres_client: AsyncTestClient, discord_state: dict, new_softres_app
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9303)
    body = {"payload": _sqr1(code=sheet["code"], seq=1, entries=[{"name": "Officer-Added", "items": [DREAMPIERCER]}])}
    async with AsyncTestClient(app=new_softres_app()) as officer:
        await login_as(officer, discord_state, discord_id=9304, roles=[OFFICER_ROLE_ID])
        response = await officer.post(ADDON_PATH_TEMPLATE.format(code=sheet["code"]), json=body)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "applied"


async def test_apply_addon_update_rejects_malformed_payload(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9305)
    response = await softres_client.post(
        ADDON_PATH_TEMPLATE.format(code=sheet["code"]), json={"payload": "not-an-addon-payload"}
    )
    assert response.status_code == 400


async def test_apply_addon_update_rejects_wrong_sheet_code(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9306)
    body = {"payload": _sqr1(code="wrongcod", seq=1, entries=[])}
    response = await softres_client.post(ADDON_PATH_TEMPLATE.format(code=sheet["code"]), json=body)
    assert response.status_code == 400


async def test_apply_addon_update_rejects_wrong_raid_display_name(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9307)
    body = {"payload": _sqr1(code=sheet["code"], raid="Onyxia's Lair", seq=1, entries=[])}
    response = await softres_client.post(ADDON_PATH_TEMPLATE.format(code=sheet["code"]), json=body)
    assert response.status_code == 400


async def test_apply_addon_update_rejects_unknown_item_and_unknown_hard_reserve(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9308)
    bad_entry = {"payload": _sqr1(code=sheet["code"], seq=1, entries=[{"name": "Bad-Picker", "items": [UNKNOWN_ITEM]}])}
    response = await softres_client.post(ADDON_PATH_TEMPLATE.format(code=sheet["code"]), json=bad_entry)
    assert response.status_code == 400

    bad_hard = {"payload": _sqr1(code=sheet["code"], seq=1, entries=[], hard_reserves=[UNKNOWN_ITEM])}
    response = await softres_client.post(ADDON_PATH_TEMPLATE.format(code=sheet["code"]), json=bad_hard)
    assert response.status_code == 400

    # Nothing from the rejected uploads was applied.
    listing = await softres_client.get(f"/api/softres/{sheet['code']}")
    assert listing.json()["entries"] == []
    assert listing.json()["hard_reserves"] == []


async def test_apply_addon_update_creates_updates_deletes_and_preserves_identity(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9309, reserves_per_player=2)
    code = sheet["code"]
    entries_path = f"/api/softres/{code}/entries"

    keep = await softres_client.post(
        entries_path, json={"character": "Addon Keep", "items": [DREAMPIERCER], "note": "Has prio"}
    )
    assert keep.status_code == 201, keep.text
    keep_id = keep.json()["id"]
    doomed = await softres_client.post(entries_path, json={"character": "Doomed Entry", "items": [WYRRAENDOR]})
    assert doomed.status_code == 201, doomed.text

    body = {
        "payload": _sqr1(
            code=code,
            seq=1,
            entries=[
                {"name": "Addon-Keep", "class": "HUNTER", "items": [SEED_OF_ETERNITY]},
                {"name": "New-Comer", "items": [SEED_OF_UNREASON]},
            ],
        )
    }
    response = await softres_client.post(ADDON_PATH_TEMPLATE.format(code=code), json=body)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "applied"

    sheet_after = (await softres_client.get(f"/api/softres/{code}")).json()
    by_character = {entry["character"]: entry for entry in sheet_after["entries"]}
    assert set(by_character) == {"Addon Keep", "New Comer"}

    kept = by_character["Addon Keep"]
    assert kept["id"] == keep_id  # identity preserved, not recreated
    assert kept["items"] == [SEED_OF_ETERNITY]
    assert kept["note"] == "Has prio"  # the addon payload carries no note; the site's is kept
    assert kept["class"] == "hunter"

    new_comer = by_character["New Comer"]
    assert new_comer["items"] == [SEED_OF_UNREASON]


async def test_apply_addon_update_merges_kills_as_union_and_revives_only_explicit(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9310)
    code = sheet["code"]
    sheet_path = f"/api/softres/{code}"
    marked = await softres_client.patch(sheet_path, json={"boss_status": {"name": "Bandalar", "down": True}})
    assert marked.json()["downed_bosses"] == ["Bandalar"]

    exported = await softres_client.get(f"{sheet_path}/addon")
    data = json.loads(base64.b64decode(exported.json()["payload"][5:]))
    assert data["downed_bosses"] == ["Bandalar"]
    gen = data["generated_at"]
    first = {
        "payload": _sqr1(code=code, generated_at=gen, seq=1, entries=[], downed_bosses=["Ancient of Decay"]),
    }
    response = await softres_client.post(ADDON_PATH_TEMPLATE.format(code=code), json=first)
    assert response.status_code == 200, response.text
    view = (await softres_client.get(sheet_path)).json()
    assert set(view["downed_bosses"]) == {"Bandalar", "Ancient of Decay"}

    # Now the addon explicitly revives Bandalar (a wipe after an earlier false "down"); it alone goes away.
    second = {
        "payload": _sqr1(
            code=code,
            seq=2,
            generated_at=gen,
            entries=[],
            downed_bosses=["Ancient of Decay"],
            revived_bosses=["Bandalar"],
        ),
    }
    response = await softres_client.post(ADDON_PATH_TEMPLATE.format(code=code), json=second)
    assert response.status_code == 200, response.text
    view = (await softres_client.get(sheet_path)).json()
    assert view["downed_bosses"] == ["Ancient of Decay"]


async def test_apply_addon_update_repeated_increasing_seq_from_same_import_applies_each(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9311)
    code = sheet["code"]
    gen = "2026-02-01T00:00:00Z"

    first_entries = [{"name": "First-One", "items": [DREAMPIERCER]}]
    first = {"payload": _sqr1(code=code, generated_at=gen, seq=1, entries=first_entries)}
    second = {
        "payload": _sqr1(
            code=code,
            generated_at=gen,
            seq=2,
            entries=[
                {"name": "First-One", "items": [DREAMPIERCER]},
                {"name": "Second-One", "items": [SEED_OF_ETERNITY]},
            ],
        )
    }
    r1 = await softres_client.post(ADDON_PATH_TEMPLATE.format(code=code), json=first)
    r2 = await softres_client.post(ADDON_PATH_TEMPLATE.format(code=code), json=second)
    assert r1.status_code == 200
    assert r1.json()["status"] == "applied"
    assert r2.status_code == 200
    assert r2.json()["status"] == "applied"

    characters = {e["character"] for e in (await softres_client.get(f"/api/softres/{code}")).json()["entries"]}
    assert characters == {"First One", "Second One"}


async def test_apply_addon_update_identical_seq_replay_never_mutates_even_after_a_site_edit(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9312)
    code = sheet["code"]
    gen = "2026-02-02T00:00:00Z"
    entries = [{"name": "Replay-One", "items": [DREAMPIERCER]}]
    body = {"payload": _sqr1(code=code, generated_at=gen, seq=1, entries=entries)}
    first = await softres_client.post(ADDON_PATH_TEMPLATE.format(code=code), json=body)
    assert first.json()["status"] == "applied"

    # A real site edit happens after this addon update, unrelated to the addon's own next edit.
    site_edit = await softres_client.post(
        f"/api/softres/{code}/entries", json={"character": "Site Added", "items": [WYRRAENDOR]}
    )
    assert site_edit.status_code == 201, site_edit.text

    replay = await softres_client.post(ADDON_PATH_TEMPLATE.format(code=code), json=body)
    assert replay.status_code == 200, replay.text
    assert replay.json()["status"] == "unchanged"

    # Neither the original entry nor the intervening site edit was touched by the replay.
    characters = {e["character"] for e in (await softres_client.get(f"/api/softres/{code}")).json()["entries"]}
    assert characters == {"Replay One", "Site Added"}


async def test_apply_addon_update_out_of_order_seq_is_409_stale(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9313)
    code = sheet["code"]
    gen = "2026-02-03T00:00:00Z"
    ahead_entries = [{"name": "Ahead-One", "items": [DREAMPIERCER]}]
    ahead = {"payload": _sqr1(code=code, generated_at=gen, seq=2, entries=ahead_entries)}
    behind_entries = [{"name": "Behind-One", "items": [DREAMPIERCER]}]
    behind = {"payload": _sqr1(code=code, generated_at=gen, seq=1, entries=behind_entries)}
    first = await softres_client.post(ADDON_PATH_TEMPLATE.format(code=code), json=ahead)
    assert first.json()["status"] == "applied"
    second = await softres_client.post(ADDON_PATH_TEMPLATE.format(code=code), json=behind)
    assert second.status_code == 409
    assert second.json()["detail"] == "stale"


async def test_apply_addon_update_conflicts_with_a_second_client_or_website_edit(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9314)
    code = sheet["code"]
    gen = "2026-02-04T00:00:00Z"
    first_entries = [{"name": "Race-One", "items": [DREAMPIERCER]}]
    first = {"payload": _sqr1(code=code, generated_at=gen, seq=1, entries=first_entries)}
    response = await softres_client.post(ADDON_PATH_TEMPLATE.format(code=code), json=first)
    assert response.json()["status"] == "applied"
    sheet_view = (await softres_client.get(f"/api/softres/{code}")).json()
    entry_id = next(e["id"] for e in sheet_view["entries"] if e["character"] == "Race One")

    # A second client (the website, or another officer) changes the sheet directly in between.
    edited = await softres_client.put(
        f"/api/softres/{code}/entries/{entry_id}", json={"character": "Race One", "items": [SEED_OF_ETERNITY]}
    )
    assert edited.status_code == 200, edited.text

    second_entries = [{"name": "Race-One", "items": [WYRRAENDOR]}]
    second = {"payload": _sqr1(code=code, generated_at=gen, seq=2, entries=second_entries)}
    response = await softres_client.post(ADDON_PATH_TEMPLATE.format(code=code), json=second)
    assert response.status_code == 409
    assert response.json()["detail"] == "conflict"

    # The site's intervening edit was not clobbered by the rejected addon update.
    sheet_view = (await softres_client.get(f"/api/softres/{code}")).json()
    assert sheet_view["entries"][0]["items"] == [SEED_OF_ETERNITY]


async def test_addon_first_upload_does_not_remove_new_site_picks(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9316)
    path = f"/api/softres/{sheet['code']}"
    export = (await softres_client.get(f"{path}/addon")).json()
    old = _sqr1(code=sheet["code"], generated_at=export["generated_at"], seq=1, entries=[])
    added = await softres_client.post(f"{path}/entries", json={"character": "Site Added", "items": [WYRRAENDOR]})
    assert added.status_code == 201
    assert (await softres_client.post(f"{path}/addon", json={"payload": old})).status_code == 409
    assert (await softres_client.get(path)).json()["entries"][0]["items"] == [WYRRAENDOR]


async def test_addon_checks_incoming_hard_reserves_and_replay_identity(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    code = (await _create_sheet(softres_client, discord_state, discord_id=9317))["code"]
    path = f"/api/softres/{code}/addon"
    gen = (await softres_client.get(path)).json()["generated_at"]
    pick = {"name": "New-One", "items": [DREAMPIERCER]}

    async def send(seq, entries, hard):
        payload = _sqr1(code=code, generated_at=gen, seq=seq, entries=entries, hard_reserves=hard)
        return (await softres_client.post(path, json={"payload": payload})).status_code

    assert await send(1, [], [DREAMPIERCER]) == 200
    assert await send(1, [pick], []) == 409
    assert await send(2, [pick], [DREAMPIERCER]) == 400
    assert await send(2, [pick, {**pick, "name": "new one"}], []) == 400
    assert await send(2, [pick], []) == 200
    assert (await softres_client.get(f"/api/softres/{code}")).json()["entries"][0]["items"] == [DREAMPIERCER]


async def test_apply_addon_update_legacy_imported_sheet_accepts_first_update_with_retained_generated_at(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    """A sheet never touched by the addon before (as any legacy Softres.it import would be) has no addon
    baseline; its first `SQR1:` upload is accepted with whatever `generated_at` the addon retained, however old.
    """
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9315)
    code = sheet["code"]
    old_generated_at = "2020-01-01T00:00:00Z"
    body = {
        "payload": _sqr1(
            code=code, generated_at=old_generated_at, seq=1, entries=[{"name": "Legacy-One", "items": [DREAMPIERCER]}]
        )
    }
    response = await softres_client.post(ADDON_PATH_TEMPLATE.format(code=code), json=body)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "applied"
    characters = {e["character"] for e in (await softres_client.get(f"/api/softres/{code}")).json()["entries"]}
    assert characters == {"Legacy One"}


# --- Raid recap and ending a raid ------------------------------------------------------------------------------

RAID_NIGHT = datetime(2026, 12, 24, 6, 0, tzinfo=UTC)


def _at(minutes: float) -> datetime:
    return RAID_NIGHT + timedelta(minutes=minutes)


async def _add_pulls(
    db_sessionmaker: async_sessionmaker[AsyncSession], code: str, *pulls: tuple[int, str, float, float | None]
) -> None:
    """Stores the sheet creator's 5-minute pulls as ``(encounter_id, name, start_minute, boss_hp_pct_end)``.

    No health left is a kill."""
    async with db_sessionmaker() as session:
        uploader = await session.scalar(select(SoftresSheetRow.created_by).where(SoftresSheetRow.code == code))
        for encounter_id, name, minute, left in pulls:
            session.add(
                PullRow(
                    public_id=uuid4().hex[:14],
                    guild_id=GUILD_ID,
                    uploaded_by=uploader,
                    encounter_id=encounter_id,
                    encounter_name=name,
                    zone="Hyjal Summit",
                    difficulty_id=242,
                    group_size=20,
                    success=left is None,
                    boss_hp_pct_end=left,
                    fight_ms=300_000,
                    started_at=_at(minute),
                    ended_at=_at(minute + 5),
                    payload_gz=b"",
                )
            )
        await session.commit()


def _loot(item_id: int, to: str | None, minute: float, *, kind: str = "award", how: str | None = "MS roll 34") -> dict:
    row = {"id": item_id, "kind": kind, "at": int(_at(minute).timestamp())}
    return row | ({"to": to} if to else {}) | ({"how": how} if how else {})


async def test_past_runs_list_guild_raids_with_loot_newest_first(
    softres_client: AsyncTestClient,
    discord_state: dict,
    db_sessionmaker: async_sessionmaker[AsyncSession],
    new_softres_app,
) -> None:
    empty = await _create_sheet(softres_client, discord_state, discord_id=9401)
    older = await _create_sheet(softres_client, discord_state, discord_id=9401)
    newer = await _create_sheet(softres_client, discord_state, discord_id=9401)
    pug = await _create_sheet(softres_client, discord_state, discord_id=9401)
    async with db_sessionmaker() as session:
        sheets = {row.code: row for row in (await session.scalars(select(SoftresSheetRow))).all()}
        stranger = Member(id=9499, discord_id=9499, username="pug", is_guild_member=False)
        session.add(stranger)
        await session.flush()
        sheets[older["code"]].loot = [
            _loot(WYRRAENDOR, None, 20, kind="de"),
            _loot(DREAMPIERCER, "Red-Fox", 10),
        ]
        sheets[newer["code"]].loot = [_loot(SEED_OF_ETERNITY, "Blue-Moon", 60 * 24)]
        sheets[newer["code"]].ended_at = _at(60 * 25)
        sheets[pug["code"]].loot = [_loot(DREAMPIERCER, "Red-Fox", 30)]
        sheets[pug["code"]].created_by = stranger.id
        await session.commit()

    body = (await softres_client.get("/api/softres/runs")).json()
    assert [run["code"] for run in body["items"]] == [newer["code"], older["code"]]
    assert empty["code"] not in str(body)
    assert body["total"] == 2
    run = body["items"][1]
    assert (run["awarded"], run["disenchanted"], run["bosses_down"], run["ended"]) == (1, 1, 2, False)
    assert datetime.fromisoformat(run["at"]) == _at(10)

    async def found(**params: str) -> list[str]:
        response = await softres_client.get("/api/softres/runs", params=params)
        return [run["code"] for run in response.json()["items"]]

    assert await found(q="red fox") == [older["code"]]
    assert await found(q="  DREAMpiercer ") == [older["code"]]
    assert await found(q="nobody") == []
    assert await found(raid="onyxias-lair") == []
    assert await found(page="2") == []

    drops = (await softres_client.get("/api/softres/runs/loot")).json()
    assert [(drop["name"], drop["character"], drop["code"]) for drop in drops] == [
        ("Seed of Eternity", "Blue Moon", newer["code"]),
        ("Wyr'raendor, the Rotcleaver", None, older["code"]),
        ("Dreampiercer", "Red Fox", older["code"]),
    ]

    # A test raid can be kept off both lists and brought back by whoever runs it.
    assert run["can_manage"] is True
    hide = await softres_client.patch(f"/api/softres/{older['code']}", json={"unlisted": True})
    assert hide.status_code == 200
    assert await found() == [newer["code"]]
    assert len((await softres_client.get("/api/softres/runs/loot")).json()) == 1
    body = (await softres_client.get("/api/softres/runs", params={"hidden": "true"})).json()
    assert ([run["code"] for run in body["items"]], body["hidden"]) == ([older["code"]], 1)
    async with db_sessionmaker() as session:
        other = await session.scalar(select(SoftresSheetRow).where(SoftresSheetRow.code == older["code"]))
        assert other is not None
        other.created_by = (await session.scalars(select(Member).where(Member.is_guild_member.is_(False)))).one().id
        await session.commit()
    assert await found(hidden="true") == []

    async with AsyncTestClient(app=new_softres_app()) as visitor:
        assert (await visitor.get("/api/softres/runs")).status_code == 401
        assert (await visitor.get("/api/softres/runs/loot")).status_code == 401


async def test_past_runs_leave_out_raids_where_nothing_happened(
    softres_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    ended = await _create_sheet(softres_client, discord_state, discord_id=9402)
    shard = await _create_sheet(softres_client, discord_state, discord_id=9402)
    async with db_sessionmaker() as session:
        sheets = {row.code: row for row in (await session.scalars(select(SoftresSheetRow))).all()}
        sheets[ended["code"]].ended_at = _at(5)
        sheets[shard["code"]].loot = [_loot(987654, None, 1, kind="de") | {"name": "Stray blue"}]
        await session.commit()
    assert (await softres_client.get("/api/softres/runs")).json()["items"] == []


async def test_recap_lists_bosses_in_kill_order_with_who_got_what(
    softres_client: AsyncTestClient,
    discord_state: dict,
    db_sessionmaker: async_sessionmaker[AsyncSession],
    new_softres_app,
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9401)
    code = sheet["code"]
    await _add_pulls(
        db_sessionmaker,
        code,
        (3344, "Ancient of Decay", 0, 40.0),
        (3344, "Ancient of Decay", 10, None),
        (3337, "Bandalar, Summit Guardian", 30, None),
        (3342, "The Restoration of Ala'ro", 60, 62.0),
        (3342, "The Restoration of Ala'ro", 70, 14.5),
        (3337, "Bandalar, Summit Guardian", 60 * 24 * 7, 80.0),  # another week
    )
    payload = _sqr1(
        code=code,
        seq=1,
        entries=[{"name": "Red-Fox", "class": "ROGUE", "items": [DREAMPIERCER]}],
        loot=[
            _loot(278992, "Red-Fox", 50, kind="looted", how=None) | {"name": "Mystery Ring"},
            _loot(DREAMPIERCER, "Red-Fox", 37, how="SR roll 87"),
            _loot(SEED_OF_ETERNITY, "Blue-Moon", 36),
            _loot(WYRRAENDOR, None, 16, kind="de", how=None),
            _loot(SEED_OF_UNREASON, None, 15, kind="dropped", how=None),
        ],
    )
    applied = await softres_client.post(ADDON_PATH_TEMPLATE.format(code=code), json={"payload": payload})
    assert applied.status_code == 200, applied.text

    recap = (await softres_client.get(f"/api/softres/{code}/recap")).json()
    names = [boss["name"] for boss in recap["bosses"]]
    assert names == ["Ancient of Decay", "Bandalar", "Elder Minderel", "Other drops"]
    decay, bandalar, minderel, other = recap["bosses"]
    assert (decay["down"], decay["pulls"], decay["best_pct"]) == (True, 2, None)
    assert datetime.fromisoformat(decay["killed_at"]) == _at(15)
    assert [(row["kind"], row["character"]) for row in decay["loot"]] == [("dropped", None), ("de", None)]
    assert [row["item_id"] for row in bandalar["loot"]] == [SEED_OF_ETERNITY, DREAMPIERCER]
    assert bandalar["pulls"] == 1
    won = bandalar["loot"][1]
    assert (won["character"], won["wow_class"], won["reserved"]) == ("Red Fox", "rogue", True)
    assert won["detail"] == "SR roll 87"
    assert won["icon"]
    assert other["loot"][0]["icon"] is None
    assert (minderel["down"], minderel["pulls"], minderel["best_pct"]) == (False, 2, 14.5)
    assert (other["encounter"], other["loot"][0]["name"]) == (False, "Mystery Ring")
    async with db_sessionmaker() as session:
        ids = {pull.started_at: pull.public_id for pull in (await session.scalars(select(PullRow))).all()}
    assert (decay["pull_id"], minderel["pull_id"]) == (ids[_at(10)], ids[_at(70)])  # the kill, and the closest attempt
    assert recap["report_id"] == ids[_at(30)]  # the raid's last kill
    assert datetime.fromisoformat(recap["started_at"]) == _at(0)

    async with AsyncTestClient(app=new_softres_app()) as visitor:
        public = (await visitor.get(f"/api/softres/{code}/recap")).json()
    assert [boss["name"] for boss in public["bosses"]] == names
    assert all(boss["pull_id"] is None for boss in public["bosses"])
    assert public["report_id"] is None


async def test_ending_a_raid_locks_the_sheet_marks_kills_and_can_be_undone(
    softres_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9402, starts_at=RAID_NIGHT.isoformat())
    path = f"/api/softres/{sheet['code']}"
    await _add_pulls(
        db_sessionmaker,
        sheet["code"],
        (3341, "Priestess of the Eclipse", 5, None),
        (3342, "The Restoration of Ala'ro", 30, 9.0),
    )
    ended = (await softres_client.patch(path, json={"ended": True})).json()
    assert ended["ended_at"] is not None
    assert ended["locked"] is True
    assert ended["downed_bosses"] == ["Anara Chillwind"]
    listed = (await softres_client.get("/api/softres")).json()
    assert next(row for row in listed if row["code"] == sheet["code"])["ended_at"] == ended["ended_at"]

    again = (await softres_client.patch(path, json={"ended": True})).json()
    assert again["ended_at"] == ended["ended_at"]
    reopened = (await softres_client.patch(path, json={"ended": False})).json()
    assert reopened["ended_at"] is None
    history = (await softres_client.get(f"{path}/history")).json()
    assert [row["action"] for row in history[:3]] == ["reopened", "settings", "ended"]
    assert history[2]["detail"] == "Anara Chillwind down"


async def test_addon_loot_and_raid_end_survive_newer_site_edits(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9403)
    code = sheet["code"]
    path, addon = f"/api/softres/{code}", ADDON_PATH_TEMPLATE.format(code=code)
    generated_at = json.loads(base64.b64decode((await softres_client.get(f"{path}/addon")).json()["payload"][5:]))[
        "generated_at"
    ]
    picked = await softres_client.post(f"{path}/entries", json={"character": "Site Pick", "items": [WYRRAENDOR]})
    assert picked.status_code == 201, picked.text

    def upload(**extra: Any) -> dict:
        return {"payload": _sqr1(code=code, generated_at=generated_at, seq=2, entries=[], **extra)}

    loot = [_loot(DREAMPIERCER, "Red-Fox", 37)]
    refused = await softres_client.post(addon, json=upload(loot=loot))
    assert refused.status_code == 409
    recap = (await softres_client.get(f"{path}/recap")).json()
    assert recap["bosses"][0]["loot"][0]["character"] == "Red Fox"

    ended_at = int(_at(90).timestamp())
    end = upload(loot=loot, ended_at=ended_at, downed_bosses=["Old Gloomlurker"])
    ended = await softres_client.post(addon, json=end)
    assert ended.status_code == 200, ended.text
    assert ended.json()["status"] == "applied"
    view = (await softres_client.get(path)).json()
    assert datetime.fromisoformat(view["ended_at"]) == _at(90)
    assert view["downed_bosses"] == ["Bandalar", "Old Gloomlurker"]
    assert [entry["character"] for entry in view["entries"]] == ["Site Pick"]
    assert (await softres_client.post(addon, json=end)).json()["status"] == "unchanged"

    # Reopened on the site: the addon repeating its old end must not close it again.
    await softres_client.patch(path, json={"ended": False})
    assert (await softres_client.post(addon, json=end)).status_code == 409
    assert (await softres_client.get(path)).json()["ended_at"] is None


async def test_another_officers_addon_does_not_replace_the_leaders_loot(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9404)
    code = sheet["code"]
    addon = ADDON_PATH_TEMPLATE.format(code=code)
    mine = _sqr1(code=code, seq=1, entries=[], loot=[_loot(DREAMPIERCER, "Red-Fox", 37)])
    assert (await softres_client.post(addon, json={"payload": mine})).status_code == 200
    await login_as(softres_client, discord_state, discord_id=9405, roles=[OFFICER_ROLE_ID])
    theirs = _sqr1(code=code, seq=2, entries=[], loot=[_loot(DREAMPIERCER, "Someone-Else", 37, kind="looted")])
    await softres_client.post(addon, json={"payload": theirs})
    recap = (await softres_client.get(f"/api/softres/{code}/recap")).json()
    assert recap["bosses"][0]["loot"][0]["character"] == "Red Fox"


# --- Helper codes ----------------------------------------------------------------------------------------------


async def _helped_sheet(client: AsyncTestClient, visitor: AsyncTestClient, discord_state: dict, *, owner: int) -> dict:
    """A sheet run by ``client``, with ``visitor`` helping: a Discord user from outside the guild."""
    sheet = await _create_sheet(client, discord_state, discord_id=owner, reserves_per_player=3)
    made = (await client.post(f"/api/softres/{sheet['code']}/helper-code")).json()
    await login_as(visitor, discord_state, discord_id=owner + 1, username="outsider", is_guild_member=False)
    typed = f" {made['helper_code'][:4].lower()}-{made['helper_code'][4:]} "
    joined = await visitor.post(f"/api/softres/{sheet['code']}/helpers", json={"helper_code": typed})
    assert joined.status_code == 200, joined.text
    return joined.json()


async def test_helper_from_outside_the_guild_runs_the_sheet_under_their_own_name(
    softres_client: AsyncTestClient, new_softres_app, discord_state: dict
) -> None:
    async with AsyncTestClient(app=new_softres_app()) as visitor:
        sheet = await _helped_sheet(softres_client, visitor, discord_state, owner=9101)
        path = f"/api/softres/{sheet['code']}"
        assert (sheet["can_manage"], sheet["is_owner"], sheet["helper_code"]) == (True, False, None)
        assert [(helper["name"], helper["is_me"]) for helper in sheet["helpers"]] == [("outsider", True)]

        assert (await visitor.patch(path, json={"title": "Taken over", "locked": True})).status_code == 200
        entry = {"character": "Late Bird", "wow_class": "mage", "items": [DREAMPIERCER], "note": "Fire"}
        added = await visitor.post(f"{path}/entries", json=entry)
        assert added.status_code == 201, added.text
        edited = await visitor.put(f"{path}/entries/{added.json()['id']}", json={**entry, "note": "Frost"})
        assert edited.status_code == 200
        assert (await visitor.get(f"{path}/addon")).status_code == 200
        assert (await visitor.get(f"{path}/csv")).status_code == 200

        rows = (await visitor.get(f"{path}/history")).json()
        mine = {row["action"]: row["detail"] for row in rows if row["actor"] == "outsider"}
        assert set(mine) == {"helper_joined", "locked", "leader_added", "leader_changed"}
        assert mine["leader_changed"] == "Spec: Frost"
        assert "Taken over" in mine["locked"]

        # What stays with the leader.
        assert (await visitor.delete(path)).status_code == 403
        assert (await visitor.post(f"{path}/helper-code")).status_code == 403
        assert (await visitor.delete(f"{path}/helper-code")).status_code == 403
        assert (await visitor.post("/api/softres", json=SHEET_BODY)).status_code == 403


async def test_helper_code_must_match_and_a_new_one_replaces_it(
    softres_client: AsyncTestClient, new_softres_app, discord_state: dict
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9111)
    path = f"/api/softres/{sheet['code']}"
    assert sheet["helper_code"] is None
    async with AsyncTestClient(app=new_softres_app()) as visitor:
        guess = {"helper_code": "AAAA2222"}
        assert (await visitor.post(f"{path}/helpers", json=guess)).status_code == 401
        await login_as(visitor, discord_state, discord_id=9112, is_guild_member=False)
        assert (await visitor.post(f"{path}/helpers", json=guess)).status_code == 403  # No code yet.
        old = (await softres_client.post(f"{path}/helper-code")).json()["helper_code"]
        new = (await softres_client.post(f"{path}/helper-code")).json()["helper_code"]
        assert old != new
        assert (await visitor.post(f"{path}/helpers", json={"helper_code": old})).status_code == 403
        seen = (await visitor.get(path)).json()
        assert (seen["can_manage"], seen["helper_code"], seen["helpers"]) == (False, None, [])
        assert (await softres_client.delete(f"{path}/helper-code")).json()["helper_code"] is None
        assert (await visitor.post(f"{path}/helpers", json={"helper_code": new})).status_code == 403
        assert (await visitor.patch(path, json={"title": "Nope"})).status_code == 403


async def test_removing_a_helper_ends_their_access_and_their_code(
    softres_client: AsyncTestClient, new_softres_app, discord_state: dict
) -> None:
    async with AsyncTestClient(app=new_softres_app()) as visitor:
        sheet = await _helped_sheet(softres_client, visitor, discord_state, owner=9121)
        path = f"/api/softres/{sheet['code']}"
        before = (await softres_client.get(path)).json()
        after = await softres_client.delete(f"{path}/helpers/{before['helpers'][0]['id']}")
        assert after.status_code == 200, after.text
        assert after.json()["helpers"] == []
        assert (await visitor.patch(path, json={"title": "Nope"})).status_code == 403
        rejoin = await visitor.post(f"{path}/helpers", json={"helper_code": before["helper_code"]})
        assert rejoin.status_code == 403
        rows = (await softres_client.get(f"{path}/history")).json()
        assert ("helper_removed", "outsider") in [(row["action"], row["detail"]) for row in rows]

        code = after.json()["helper_code"]
        joined = (await visitor.post(f"{path}/helpers", json={"helper_code": code})).json()
        left = await visitor.delete(f"{path}/helpers/{joined['helpers'][0]['id']}")
        assert left.json()["can_manage"] is False
        # Leaving isn't being thrown out: the code still works.
        assert (await softres_client.get(path)).json()["helper_code"] == code


async def test_leader_and_helper_addons_keep_one_loot_log(
    softres_client: AsyncTestClient, new_softres_app, discord_state: dict
) -> None:
    async with AsyncTestClient(app=new_softres_app()) as visitor:
        sheet = await _helped_sheet(softres_client, visitor, discord_state, owner=9131)
        path = f"/api/softres/{sheet['code']}"
        start = 1_798_000_000

        def drop(item: int, to: str | None, at: int, kind: str = "award") -> dict:
            row = {"id": item, "name": f"Item {item}", "kind": kind, "at": start + at}
            return {**row, "to": to} if to else row

        async def upload(client: AsyncTestClient, seq: int, *loot: dict) -> list[tuple]:
            made = json.loads(
                base64.b64decode((await client.get(f"{path}/addon")).json()["payload"].removeprefix("SQS1:"))
            )["generated_at"]
            payload = _sqr1(code=sheet["code"], generated_at=made, seq=seq, entries=[], loot=list(loot))
            response = await client.post(f"{path}/addon", json={"payload": payload})
            assert response.status_code == 200, response.text
            bosses = (await client.get(f"{path}/recap")).json()["bosses"]
            return sorted((row["item_id"], row["character"]) for boss in bosses for row in boss["loot"])

        first = drop(DREAMPIERCER, "Blue-Moon", 0)
        assert await upload(softres_client, 2, first) == [(DREAMPIERCER, "Blue Moon")]
        # The helper's addon saw the same drop looted, and one more after the leader left.
        seen = drop(DREAMPIERCER, "Blue-Moon", 40, "looted")
        later = drop(SEED_OF_UNREASON, "Red-Fox", 3000)
        both = [(DREAMPIERCER, "Blue Moon"), (SEED_OF_UNREASON, "Red Fox")]
        assert await upload(visitor, 3, later, seen) == both
        # The leader's next sync doesn't have the later drop, and must not lose it.
        assert await upload(softres_client, 4, first) == both
        rows = (await softres_client.get(f"{path}/history")).json()
        loot = [(row["actor"], row["detail"]) for row in rows if row["action"] == "loot"]
        assert loot == [
            ("Addon: outsider", f"Item {SEED_OF_UNREASON}: Red Fox"),
            ("Addon: tester", f"Item {DREAMPIERCER}: Blue Moon"),
        ]


async def test_helpers_addon_gets_the_sheet_and_an_outsider_cannot_start_one(
    softres_client: AsyncTestClient,
    new_softres_app,
    discord_state: dict,
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    async with AsyncTestClient(app=new_softres_app()) as visitor:
        sheet = await _helped_sheet(softres_client, visitor, discord_state, owner=9141)
        async with db_sessionmaker() as session:
            helper = (await session.execute(select(Member).where(Member.discord_id == 9142))).scalar_one()
            sheets = await SoftresService(session=session).member_addon_sheets(helper, base_url="https://x")
        assert [row["code"] for row in sheets] == [sheet["code"]]
        payload = _sqr1(code="Zz11Yy22", seq=1, entries=[])
        response = await visitor.post("/api/softres/Zz11Yy22/addon", json={"payload": payload})
        assert response.status_code == 404
