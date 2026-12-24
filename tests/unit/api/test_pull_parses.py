"""Test comparison groups, owner attribution, corrections and picking up a non-guild raid."""

from datetime import timedelta

import pytest
from litestar.testing import AsyncTestClient

from sidequest_api.domain.talents import services as talents
from sidequest_common.schemas import WowClass
from tests.unit.api.conftest import login_as
from tests.unit.api.test_pulls import BASE_START, BOT_PULLS_PATH, PULLS_PATH, TEST_API_KEY, _pull_payload, _upload


def _kill(minute: int, damage: int = 1000, *, pug: bool = False) -> dict:
    pull = _pull_payload(started_at=BASE_START + timedelta(minutes=minute), pug=pug)
    pull["encounter"].update(success=True, fight_ms=10000)
    pull["units"][0]["talents"] = [[17, 0, 5]]
    pull["totals"] = [{"unit": 0, "damage_done": damage, "healing_done": 0, "overhealing": 0, "damage_taken": 510}]
    return pull


async def _send(client: AsyncTestClient, pull: dict) -> str:
    response = await _upload(client, pull, gzip_body=True)
    assert response.status_code == 201, response.text
    return response.json()["id"]


@pytest.fixture(autouse=True)
def _specs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(talents, "_node_trees", {WowClass.ROGUE: {17: "Combat", 21: "Subtlety"}})


async def test_pickups_are_separate_by_logger_even_at_the_same_time(
    member_client: AsyncTestClient, discord_state: dict
) -> None:
    client = member_client
    await login_as(client, discord_state, discord_id=7101)
    bot = {"X-API-Key": TEST_API_KEY}
    await client.put(f"{BOT_PULLS_PATH}/channel", json={"channel_id": "12345"}, headers=bot)
    guild = await _send(client, _kill(0))
    pickup = await _send(client, _kill(0, 7000, pug=True))
    assert (await _upload(client, _kill(0, 7000, pug=True))).json()["id"] == pickup
    assert [row["id"] for row in (await client.get(PULLS_PATH)).json()] == [guild]
    assert [row["id"] for row in (await client.get(f"{PULLS_PATH}?pug=true")).json()] == [pickup]
    guild_pb = (await client.get(f"{PULLS_PATH}/{guild}/leaderboard")).json()
    assert guild_pb["players"][0]["dps"] == 100
    assert guild_pb["kills"] == 1
    own = (await client.get(f"{PULLS_PATH}/{pickup}/leaderboard")).json()
    assert own["pug"]
    assert own["players"][0]["dps"] == 700
    await login_as(client, discord_state, discord_id=7102, username="second")
    assert (await client.get(f"{PULLS_PATH}/{pickup}/leaderboard")).status_code == 404
    assert (await client.get(f"{PULLS_PATH}?pug=true")).json() == []
    other = await _send(client, _kill(0, 6000, pug=True))
    assert other != pickup
    assert (await client.get(f"{PULLS_PATH}/{other}/leaderboard")).json()["kills"] == 1
    for ref in (pickup, other, guild):
        detail = (await client.get(f"{PULLS_PATH}/{ref}")).json()
        assert detail["prev_id"] is None
        assert detail["next_id"] is None
        assert detail["night_id"] == ref
        assert detail["summary"]["pug"] == (ref != guild)
    pending = (await client.get(f"{BOT_PULLS_PATH}/pending", headers=bot)).json()
    assert [item["id"] for item in pending] == [guild]
    assert pending[0]["night"] == []
    resp = await client.put(
        f"{BOT_PULLS_PATH}/{pickup}/discord", headers=bot, json={"message_id": "12", "channel_id": "12345"}
    )
    assert resp.status_code == 404
    client.cookies.clear()
    assert (await client.get(f"{PULLS_PATH}/{pickup}/leaderboard")).status_code == 401
    assert (await client.get(f"{PULLS_PATH}/{pickup}/parses")).json()["players"][0]["dps"] == 700


async def test_kill_only_bests_are_as_of_pull_and_fold_in_pets(
    member_client: AsyncTestClient, discord_state: dict
) -> None:
    client = member_client
    await login_as(client, discord_state, discord_id=7103)
    initial = _kill(0)
    for i, value in enumerate([2200, 3000, 3000, 5000, 6000]):
        initial["units"].append(dict(initial["units"][0], guid=f"Player-{i}", name=f"Rogue{i}"))
        initial["totals"].append(dict(initial["totals"][0], unit=i + 2, damage_done=value))
    initial["units"][-1]["talents"] = [[21, 0, 4]]
    first = await _send(client, initial)
    second = _kill(5, 2000)
    second["units"].extend(
        [
            {"guid": "Pet-2", "kind": "pet", "name": "A", "owner": 0},
            {"guid": "Pet-3", "kind": "pet", "name": "B", "owner": 2},
            {"guid": "Pet-4", "kind": "pet", "name": "Broken", "owner": 4},
        ]
    )
    second["totals"].extend(dict(second["totals"][0], unit=i, damage_done=500) for i in (2, 3, 4))
    second["totals"][0]["mitigation"] = {"resisted": 0, "blocked": 13, "absorbed": 4, "melee_hits": 2}
    ref = await _send(client, second)
    later = _kill(9, 9000)
    later["encounter"]["difficulty"] = 15
    await _send(client, later)
    wipe = _kill(10, 7700)
    wipe["encounter"]["success"] = False
    wipe_ref = await _send(client, wipe)
    await _send(client, _kill(12, 4000))
    report = (await client.get(f"{PULLS_PATH}/{ref}/parses")).json()
    assert report["kills"] == 2
    (player,) = report["players"]
    assert player["spec"] == "Combat"
    assert player["dps"] == 300
    metric = player["damage"]
    assert metric["percentile"] == 50
    assert metric["samples"] == 5
    assert metric["record"]
    assert metric["previous_best"] == 100
    assert [point["value"] for point in metric["history"]] == [100, 300]
    assert player["healing"]["percentile"] is None
    assert (await client.get(f"{PULLS_PATH}/{first}/parses")).json()["players"][0]["damage"]["record"] is False
    wiped = (await client.get(f"{PULLS_PATH}/{wipe_ref}/parses")).json()["players"][0]
    assert wiped["dps"] == 770
    assert wiped["damage"] is None
    board = (await client.get(f"{PULLS_PATH}/{ref}/leaderboard")).json()
    assert board["kills"] == 3
    by_name = {p["name"]: p for p in board["players"]}
    assert by_name["Coffee"]["dps"] == 400
    assert by_name["Rogue4"]["damage"]["percentile"] is None
    assert by_name["Rogue4"]["damage"]["samples"] == 1
    assert by_name["Rogue4"]["spec"] == "Subtlety"
    second["tracks"] = _pull_payload(sample_count=5)["tracks"]
    second["totals"][0]["damage_done"] = 5000
    assert (await _upload(client, second)).status_code == 200
    updated = (await client.get(f"{PULLS_PATH}/{ref}/parses")).json()["players"][0]
    assert updated["damage"]["best"] == 600
    assert updated["damage"]["percentile"] == 100


async def test_discord_only_counts_real_improvements(member_client: AsyncTestClient, discord_state: dict) -> None:
    client = member_client
    await login_as(client, discord_state, discord_id=7104)
    bot = {"X-API-Key": TEST_API_KEY}
    await client.put(f"{BOT_PULLS_PATH}/channel", json={"channel_id": "12345"}, headers=bot)
    await _send(client, _kill(0))
    await _send(client, _kill(12, 1600))
    await _send(client, _kill(18, 1600))
    pending = (await client.get(f"{BOT_PULLS_PATH}/pending", headers=bot)).json()
    assert pending[0]["records"] == []
    assert pending[1]["records"] == [{"name": "Coffee", "value": 160, "previous_best": 100, "metric": "DPS"}]
    assert pending[2]["records"] == []
    assert pending[2]["night_records"] == 1


async def test_healing_and_tied_talents(member_client: AsyncTestClient, discord_state: dict) -> None:
    await login_as(member_client, discord_state, discord_id=7105)
    for minute, healing in [(0, 4300), (12, 5100)]:
        payload = _kill(minute)
        payload["units"][0]["talents"].append([21, 0, 5])
        payload["totals"][0].update(healing_done=healing, overhealing=500)
        ref = await _send(member_client, payload)
    report = (await member_client.get(f"{PULLS_PATH}/{ref}/parses")).json()
    player = report["players"][0]
    assert player["spec"] is None
    assert player["hps"] == 510
    assert player["healing"]["previous_best"] == 430
    assert player["healing"]["record"]
    assert player["healing"]["percentile"] is None


async def test_a_night_report_has_every_fight_with_summons_and_abilities_added_up(
    member_client: AsyncTestClient, discord_state: dict
) -> None:
    client = member_client
    await login_as(client, discord_state, discord_id=7150)
    wipe = _kill(0, 400)
    wipe["encounter"]["success"] = False
    kill = _kill(5, 1000)
    kill["units"].append({"guid": "Pet-1", "name": "Wolf", "kind": "pet", "owner": 0})
    kill["units"].append({"guid": "Creature-9", "name": "Stray", "kind": "npc"})
    kill["totals"] += [
        {"unit": 2, "damage_done": 500, "healing_done": 20, "overhealing": 0, "damage_taken": 0},
        {"unit": 3, "damage_done": 70, "healing_done": 0, "overhealing": 0, "damage_taken": 0},
        {"unit": 1, "damage_done": 0, "healing_done": 0, "overhealing": 0, "damage_taken": 1500},
    ]
    hit = {"unit": 0, "spell_id": 12345, "spell": "Rot Cloud", "source_npc_id": 1, "hits": 2, "amount": 300}
    kill["damage_taken"] = [hit, hit | {"unit": 2, "hits": 1, "amount": 50}]
    first = await _send(client, wipe)
    second = await _send(client, kill)
    pickup = await _send(client, _kill(6, 9000, pug=True))
    await client.post("/auth/logout")

    fights = (await client.get(f"{PULLS_PATH}/{first}/night")).json()
    assert fights == (await client.get(f"{PULLS_PATH}/{second}/night")).json()
    assert [(f["id"], f["success"], f["attempt"]) for f in fights] == [(first, False, 1), (second, True, 2)]
    assert fights[1]["players"] == [
        {"name": "Coffee", "character_class": "rogue", "damage": 1500, "healing": 20},
        {"name": None, "character_class": None, "damage": 70, "healing": 0},
    ]
    assert fights[1]["taken"] == [{"spell_id": 12345, "spell": "Rot Cloud", "hits": 3, "amount": 350}]
    assert fights[1]["deaths"] == [{"name": "Coffee", "character_class": "rogue", "t": 84500, "spell": "Rot Cloud"}]
    alone = (await client.get(f"{PULLS_PATH}/{pickup}/night")).json()
    assert [f["id"] for f in alone] == [pickup]
    assert (await client.get(f"{PULLS_PATH}/nope/night")).status_code == 404
