"""Sheets shared between the game and the site without copy and paste: loot on its own, a sheet started in game, and
the leader's sheets sent back to their addon."""

import base64
import json

from litestar.testing import AsyncTestClient

from tests.unit.api.conftest import login_as
from tests.unit.api.fake_battlenet import battlenet, forget_battlenet_state
from tests.unit.api.test_epgp import _login_officer
from tests.unit.api.test_softres import (
    DREAMPIERCER,
    SEED_OF_ETERNITY,
    SEED_OF_UNREASON,
    _create_sheet,
    new_softres_app,
    softres_client,
)

__all__ = (
    "battlenet",
    "forget_battlenet_state",
    "new_softres_app",
    "softres_client",
)  # fixtures, used by name

AT = 1_798_000_000
LOOT = [{"id": DREAMPIERCER, "name": "Dreampiercer", "kind": "award", "to": "Thal-Windrunner", "how": "SR 9", "at": AT}]
STARTED = "2026-01-02T03:04:05Z"


def _payload(code: str, **fields: object) -> str:
    body = {
        "v": 1,
        "code": code,
        "raid": "Hyjal Summit",
        "generated_at": STARTED,
        "seq": 1,
        "entries": [],
        "hard_reserves": [],
        **fields,
    }
    return "SQR1:" + base64.b64encode(json.dumps(body).encode()).decode()


async def _apply(client: AsyncTestClient, code: str, **fields: object):
    return await client.post(f"/api/softres/{code}/addon", json={"payload": _payload(code, **fields)})


async def _sent_back(client: AsyncTestClient) -> list[dict]:
    payload = (await client.get("/api/epgp/game-import")).json()["payload"]
    return json.loads(base64.b64decode(payload.removeprefix("SQI1:")))["softres_sheets"]


async def test_loot_alone_reaches_the_recap_and_touches_nothing_else(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9801, hard_reserves=[SEED_OF_ETERNITY])
    path = f"/api/softres/{sheet['code']}"
    entry = {"character": "Thal Windrunner", "wow_class": "hunter", "items": [DREAMPIERCER]}
    assert (await softres_client.post(f"{path}/entries", json=entry)).status_code == 201

    saved = await _apply(softres_client, sheet["code"], loot_only=True, loot=LOOT)
    assert saved.json() == {"status": "applied", "message": "Loot saved."}
    again = await _apply(softres_client, sheet["code"], loot_only=True, loot=LOOT)
    assert again.json()["status"] == "unchanged"

    after = (await softres_client.get(path)).json()
    assert [e["items"] for e in after["entries"]] == [[DREAMPIERCER]]
    assert after["hard_reserves"] == [SEED_OF_ETERNITY]
    assert after["ended_at"] is None
    recap = (await softres_client.get(f"{path}/recap")).json()
    assert [drop["name"] for boss in recap["bosses"] for drop in boss["loot"]] == ["Dreampiercer"]


async def test_loot_outside_the_raids_table_gets_its_name_quality_and_icon(
    softres_client: AsyncTestClient, discord_state: dict, wowhead_items: dict[int, dict]
) -> None:
    await _login_officer(softres_client, discord_state, discord_id=9821)
    sheet = (await softres_client.post("/api/softres", json={"raid": "hyjal-summit", "title": "Shards"})).json()
    shard, unheard_of = 277174, 999_999
    loot = [LOOT[0], *({"id": i, "kind": "award", "to": "Thal-Windrunner", "at": AT} for i in (shard, unheard_of))]
    await _apply(softres_client, sheet["code"], loot_only=True, loot=loot)
    wowhead_items[shard] = {"name": "Corrupted Dreadspinner Shard", "quality": 3, "icon": "inv_misc_gem"}

    recap = (await softres_client.get(f"/api/softres/{sheet['code']}/recap")).json()
    for drops in (
        [drop for boss in recap["bosses"] for drop in boss["loot"]],
        (await softres_client.get("/api/softres/runs/loot")).json(),
    ):
        found = {drop["item_id"]: (drop["name"], drop["quality"], drop["icon"]) for drop in drops}
        assert found[shard] == ("Corrupted Dreadspinner Shard", "RARE", "inv_misc_gem")
        assert found[unheard_of][0] == "Item 999999"
        assert found[DREAMPIERCER][:2] == ("Dreampiercer", "EPIC")


async def test_a_player_the_leader_gave_extra_reserves_syncs_over_the_sheets_limit(
    softres_client: AsyncTestClient, discord_state: dict
) -> None:
    sheet = await _create_sheet(
        softres_client, discord_state, discord_id=9820, reserves_per_player=2, allow_double=True
    )
    path = f"/api/softres/{sheet['code']}"
    picks = [DREAMPIERCER, DREAMPIERCER, SEED_OF_ETERNITY]
    saved = await _apply(softres_client, sheet["code"], entries=[{"name": "Thal-Windrunner", "items": picks}])
    assert saved.json()["status"] == "applied"
    after = (await softres_client.get(path)).json()
    assert [entry["items"] for entry in after["entries"]] == [picks]
    # The website still holds everyone else to the limit.
    entry = {"character": "Zed Zeta", "wow_class": "mage", "items": picks}
    assert (await softres_client.post(f"{path}/entries", json=entry)).status_code == 400


async def test_loot_alone_is_ignored_from_anyone_but_the_sheets_creator(
    softres_client: AsyncTestClient, new_softres_app, discord_state: dict
) -> None:
    sheet = await _create_sheet(softres_client, discord_state, discord_id=9802)
    async with AsyncTestClient(app=new_softres_app()) as raider:
        await login_as(raider, discord_state, discord_id=9803)
        # Not an error: every raider's addon sends its log, and Companion must not report a failure.
        reply = await _apply(raider, sheet["code"], loot_only=True, loot=LOOT)
        assert (reply.status_code, reply.json()["status"]) == (200, "unchanged")
    recap = (await softres_client.get(f"/api/softres/{sheet['code']}/recap")).json()
    assert not any(boss["loot"] for boss in recap["bosses"])


async def test_a_sheet_started_in_game_keeps_its_code_settings_and_picks(
    softres_client: AsyncTestClient, new_softres_app, discord_state: dict
) -> None:
    await login_as(softres_client, discord_state, discord_id=9804)
    fields = {
        "create": {"title": "Friday Hyjal", "reserves": 3, "allow_double": True},
        "entries": [{"name": "Thal-Windrunner", "class": "HUNTER", "items": [DREAMPIERCER, DREAMPIERCER, 18335]}],
        "hard_reserves": [SEED_OF_ETERNITY],
        "items": [{"id": 18335, "name": "Pristine Black Diamond", "quality": 3}],
    }
    unknown = await _apply(softres_client, "Game0001", entries=[])
    assert unknown.status_code == 404

    created = await _apply(softres_client, "Game0001", **fields)
    assert created.status_code == 200, created.text
    sheet = (await softres_client.get("/api/softres/Game0001")).json()
    assert (sheet["title"], sheet["raid"], sheet["reserves_per_player"], sheet["allow_double"]) == (
        "Friday Hyjal",
        "hyjal-summit",
        3,
        True,
    )
    assert sheet["can_manage"] is True
    assert sheet["entries"][0]["items"] == [DREAMPIERCER, DREAMPIERCER, 18335]
    assert sheet["hard_reserves"] == [SEED_OF_ETERNITY]
    assert [(i["name"], i["quality"]) for i in sheet["extra_items"]] == [("Pristine Black Diamond", "RARE")]

    # The addon keeps sending `create` until it hears back. It must not rename or recreate anything.
    renamed = {**fields, "create": {"title": "Other", "reserves": 1}}
    assert (await _apply(softres_client, "Game0001", **renamed)).json()["status"] == "unchanged"
    assert (await softres_client.get("/api/softres/Game0001")).json()["title"] == "Friday Hyjal"

    async with AsyncTestClient(app=new_softres_app()) as other:
        await login_as(other, discord_state, discord_id=9805)
        assert (await _apply(other, "Game0001", **{**fields, "seq": 2})).status_code == 403

    assert (await softres_client.delete("/api/softres/Game0001")).status_code == 204
    assert (await _apply(softres_client, "Game0001", **{**fields, "seq": 2})).status_code == 409


async def test_the_leaders_open_sheets_go_back_to_their_addon(
    softres_client: AsyncTestClient, new_softres_app, discord_state: dict
) -> None:
    async with AsyncTestClient(app=new_softres_app()) as other:
        await _create_sheet(other, discord_state, discord_id=9806, title="Someone else's")
    await _login_officer(softres_client, discord_state, discord_id=9807)
    made = {"create": {"title": "Mine", "reserves": 2}, "entries": [], "hard_reserves": []}
    assert (await _apply(softres_client, "Game0002", **made)).status_code == 200

    [mine] = await _sent_back(softres_client)
    assert (mine["code"], mine["title"], mine["v"]) == ("Game0002", "Mine", 1)
    assert mine["url"].endswith("/softres/sheet/?id=Game0002")
    assert mine["addon"] == {"generated_at": STARTED, "seq": 1, "changed": False}

    entry = {"character": "Thal Windrunner", "wow_class": "hunter", "items": [SEED_OF_UNREASON]}
    assert (await softres_client.post("/api/softres/Game0002/entries", json=entry)).status_code == 201
    [mine] = await _sent_back(softres_client)
    assert mine["addon"]["changed"] is True
    assert mine["entries"][0]["items"] == [SEED_OF_UNREASON]

    # The copy the addon just received is a valid base for its next upload.
    reply = await _apply(
        softres_client,
        "Game0002",
        generated_at=mine["generated_at"],
        entries=mine["entries"],
        downed_bosses=["Bandalar"],
    )
    assert reply.json()["status"] == "applied"

    assert (await softres_client.patch("/api/softres/Game0002", json={"ended": True})).status_code == 200
    assert await _sent_back(softres_client) == []
