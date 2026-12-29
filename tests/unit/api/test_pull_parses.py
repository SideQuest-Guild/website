"""Test comparison groups, owner attribution, corrections and picking up a non-guild raid."""

from datetime import UTC, datetime, timedelta
from importlib import import_module

import pytest
from litestar.testing import AsyncTestClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from sidequest_api.domain.talents import services as talents
from sidequest_common.models import BattlenetCharacter, Pull
from sidequest_common.schemas import WowClass
from tests.unit.api.conftest import OFFICER_ROLE_ID, login_as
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
    assert {item["id"] for item in pending} == {pickup, other, guild}  # everyone gets the coach's notes
    assert all(item["night"] == [] for item in pending)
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
        {"name": "Coffee", "character_class": "rogue", "character_slug": None, "damage": 1500, "healing": 20},
        {"name": None, "character_class": None, "character_slug": None, "damage": 70, "healing": 0},
    ]
    assert fights[1]["taken"] == [{"spell_id": 12345, "spell": "Rot Cloud", "hits": 3, "amount": 350}]
    assert fights[1]["deaths"] == [
        {"name": "Coffee", "character_class": "rogue", "character_slug": None, "t": 84500, "spell": "Rot Cloud"}
    ]
    alone = (await client.get(f"{PULLS_PATH}/{pickup}/night")).json()
    assert [f["id"] for f in alone] == [pickup]
    assert (await client.get(f"{PULLS_PATH}/nope/night")).status_code == 404


async def test_report_links_guests_by_guid_even_after_the_night_was_cached(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    await login_as(member_client, discord_state, discord_id=7151)
    pull = _kill(0)
    pull["units"][0].update(guid="Player-1-0000002A", name="Ophidia", spec_id=1490)
    pull["units"].append({"kind": "player", "guid": "Player-1-000000FF", "name": "Legs Behindhead"})
    ref = await _send(member_client, pull)
    path = f"{PULLS_PATH}/{ref}"
    assert (await member_client.get(f"{path}/night")).json()[0]["players"][0]["character_slug"] is None
    async with db_sessionmaker() as session:
        for number, surname in [(41, "Moon"), (42, "Lock")]:
            session.add(
                BattlenetCharacter(
                    blizzard_id=number, name="Ophidia", surname=surname, slug=f"ophidia-{surname.lower()}", level=60
                )
            )
        await session.commit()
    assert (await member_client.get(path)).json()["character_slugs"] == {
        "Player-1-0000002A": "ophidia-lock",
        "Player-1-000000FF": "legs-behindhead",
    }
    fight = (await member_client.get(f"{path}/night")).json()[0]
    assert fight["players"][0]["character_slug"] == fight["deaths"][0]["character_slug"] == "ophidia-lock"


async def test_everyone_with_a_surname_is_linked_and_older_pulls_learn_it(
    member_client: AsyncTestClient, discord_state: dict
) -> None:
    await login_as(member_client, discord_state, discord_id=7152)

    def pull(minute: int, surname: str | None) -> dict:
        payload = _kill(minute)
        payload["units"][0].update(guid="Player-1-000000AB", name="Icewear")
        if surname:
            payload["units"][0]["surname"] = surname
        return payload

    old = f"{PULLS_PATH}/{await _send(member_client, pull(0, None))}"
    assert (await member_client.get(old)).json()["character_slugs"] == {}
    new = f"{PULLS_PATH}/{await _send(member_client, pull(12, 'Frost'))}"
    for path in (new, old):
        detail = (await member_client.get(path)).json()
        assert detail["character_slugs"] == {"Player-1-000000AB": "icewear-frost"}
        assert detail["summary"]["units"][0]["name"] == "Icewear"
        for fight in (await member_client.get(f"{path}/night")).json():
            assert fight["players"][0]["character_slug"] == fight["deaths"][0]["character_slug"] == "icewear-frost"
            assert fight["players"][0]["name"] == "Icewear"


async def test_uploading_an_old_log_again_adds_the_surnames(
    member_client: AsyncTestClient, discord_state: dict
) -> None:
    await login_as(member_client, discord_state, discord_id=7153)
    payload = _kill(0)
    payload["units"][0].update(guid="Player-1-000000AC", name="Kaz")
    ref = await _send(member_client, payload)
    payload["units"][0]["surname"] = "Trueshot"
    await member_client.post(PULLS_PATH, json=payload)
    detail = (await member_client.get(f"{PULLS_PATH}/{ref}")).json()
    assert detail["character_slugs"] == {"Player-1-000000AC": "kaz-trueshot"}


async def test_uploading_an_old_log_again_adds_the_buffs(member_client: AsyncTestClient, discord_state: dict) -> None:
    await login_as(member_client, discord_state, discord_id=7154)
    payload = _kill(0)
    ref = await _send(member_client, payload)
    payload["units"][0]["buffs"] = [17538, 17626]
    await member_client.post(PULLS_PATH, json=payload)
    del payload["units"][0]["buffs"]
    await member_client.post(PULLS_PATH, json=payload)  # an older Companion doesn't take them away again
    detail = (await member_client.get(f"{PULLS_PATH}/{ref}")).json()
    assert detail["summary"]["units"][0]["buffs"] == [17538, 17626]


async def _roster(sessions: async_sessionmaker[AsyncSession], *numbers: int) -> None:
    async with sessions() as session:
        for number in numbers:
            session.add(
                BattlenetCharacter(
                    slug=f"guildie-{number}",
                    blizzard_id=number,
                    name="Guildie",
                    surname=str(number),
                    level=60,
                    in_roster=True,
                )
            )
        await session.commit()


def _raid(minute: int, players: range, *, encounter: int = 3021) -> dict:
    """A kill with these players, whose Battle.net ids are their numbers."""
    pull = _kill(minute)
    pull["encounter"]["id"] = encounter
    boss = pull["units"][1]
    pull["units"] = [{"guid": f"Player-9-{n:08X}", "name": f"Someone {n}", "kind": "player"} for n in players]
    pull["units"].append(boss)
    pull["totals"] = pull["deaths"] = []
    pull["tracks"]["units"] = {}
    return pull


async def test_a_raid_sorts_itself_by_who_was_in_it(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    client = member_client
    await login_as(client, discord_state, discord_id=7160)
    unknown = await _send(client, _raid(0, range(100, 120)))  # nobody matches: the roster isn't loaded
    await _roster(db_sessionmaker, *range(10, 30))
    pug = await _send(client, _raid(300, range(27, 47)))  # 3 of 20
    half = await _send(client, _raid(600, range(20, 40)))  # 10 of 20
    stranger = await _send(client, _raid(900, range(200, 220)))
    named = _raid(1200, range(300, 304))
    named["units"][0]["name"] = "Guildie 10"  # known by name when the id is new
    by_name = await _send(client, named)
    dungeon = _raid(1500, range(29, 34))
    dungeon["encounter"]["zone"] = "Dire Maul"
    dungeon["encounter"]["instance_id"] = 429
    await _send(client, dungeon)

    listed = {row["id"] for row in (await client.get(PULLS_PATH)).json()}
    assert listed == {unknown, half, stranger}
    assert {row["id"] for row in (await client.get(f"{PULLS_PATH}?pug=true")).json()} == {pug, by_name}
    assert (await client.get(f"{PULLS_PATH}/{pug}")).json()["review_status"] == "pending"
    # Uploading it again finds it where it went.
    again = await _upload(client, _raid(300, range(27, 47)))
    assert (again.status_code, again.json()["id"]) == (200, pug)


async def test_moving_a_night_holds_for_the_group_that_carries_on(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    client = member_client
    await _roster(db_sessionmaker, *range(10, 30))
    await login_as(client, discord_state, discord_id=7170, username="logger")
    first = await _send(client, _raid(0, range(27, 47)))
    second = await _send(client, _raid(10, range(27, 47), encounter=3022))

    move = f"{PULLS_PATH}/{first}/run"
    await login_as(client, discord_state, discord_id=7171, username="other")
    assert (await client.put(move, json={"pug": False})).status_code == 403
    await login_as(client, discord_state, discord_id=7170, username="logger")
    rows = (await client.get(f"{PULLS_PATH}?pug=true")).json()
    assert {(row["id"], row["can_move"]) for row in rows} == {(first, True), (second, True)}
    assert (await client.put(move, json={"pug": False})).json() == {"moved": 2, "owners": ["logger"]}
    assert (await client.put(move, json={"pug": False})).json() == {"moved": 0, "owners": []}
    third = await _send(client, _raid(30, range(28, 48), encounter=3024))
    listed = [row["id"] for row in (await client.get(PULLS_PATH)).json()]
    assert set(listed) == {first, second, third}
    await _send(client, _raid(40, range(46, 66), encounter=3025))  # nobody known: another group, left with the guild
    guild = await _send(client, _raid(50, range(28, 48), encounter=3026))  # back to the roster: 2 of 20
    assert guild in [row["id"] for row in (await client.get(f"{PULLS_PATH}?pug=true")).json()]

    await login_as(client, discord_state, discord_id=7172, username="boss", roles=[OFFICER_ROLE_ID])
    assert all(row["can_move"] for row in (await client.get(PULLS_PATH)).json())
    assert (await client.put(f"{PULLS_PATH}/{guild}/run", json={"pug": True})).json()["moved"] == 0  # it already is
    assert (await client.put(f"{PULLS_PATH}/{first}/run", json={"pug": True})).json()["moved"] == 4
    assert (await client.get(PULLS_PATH)).json() == []


async def test_every_pull_gets_notes_and_new_raids_get_a_channel(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    client, bot = member_client, {"X-API-Key": TEST_API_KEY}
    await _roster(db_sessionmaker, *range(10, 30))
    await login_as(client, discord_state, discord_id=7175)
    await client.put(f"{BOT_PULLS_PATH}/channel", json={"channel_id": "555"}, headers=bot)
    now = datetime.now(UTC).replace(microsecond=0)

    async def send(minutes_ago: int, players: range, encounter: int, *, private: bool = False) -> str:
        raid = _raid(0, players, encounter=encounter) | {"pug": private}
        raid["started_at"] = (now - timedelta(minutes=minutes_ago)).isoformat()
        raid["ended_at"] = (now - timedelta(minutes=minutes_ago - 5)).isoformat()
        return await _send(client, raid)

    async def queue() -> list[tuple[str, str | None]]:
        rows = (await client.get(f"{BOT_PULLS_PATH}/pending", headers=bot)).json()
        return [(row["id"], row["channel_id"]) for row in rows]

    async def finish(ref: str) -> None:
        review = {"status": "done", "headline": "Move", "notes": {}, "players": [], "next_pull": []}
        done = await client.put(f"{BOT_PULLS_PATH}/{ref}/review", json=review, headers=bot)
        assert done.status_code == 204, done.text

    async def post(ref: str) -> int:
        body = {"message_id": "12", "channel_id": "555"}
        return (await client.put(f"{BOT_PULLS_PATH}/{ref}/discord", json=body, headers=bot)).status_code

    old_raid = await send(60 * 30, range(10, 30), 3021)
    old_pug = await send(60 * 29, range(27, 47), 3022)
    async with db_sessionmaker() as session:
        await session.execute(
            update(Pull)
            .where(Pull.public_id.in_([old_raid, old_pug]))
            .values(created_at=now - timedelta(hours=29), review_status="skipped")
        )
        await session.commit()
    assert await queue() == []
    migration = import_module("sidequest_api.lib.migrations.versions.c7d2f18a53ee_review_every_pull")
    async with db_sessionmaker() as session:
        assert await (await session.connection()).run_sync(migration.queue_reviews) == 2
        await session.commit()

    pug = await send(20, range(27, 47), 3023)
    assert await queue() == [(pug, "555")], "new pulls first, and a pickup posts like any raid"
    assert await post(pug) == 204
    await finish(pug)
    assert (await client.get(f"{PULLS_PATH}/{pug}")).json()["review"]["headline"] == "Move"
    assert await queue() == [(old_raid, None)], "old ones take turns, and an old raid isn't news"
    await finish(old_raid)
    assert await queue() == [(old_pug, None)]
    await finish(old_pug)
    assert await queue() == []

    # A run marked as a PUG in Companion stays off Discord, until it's moved to the guild's list.
    private = await send(10, range(27, 47), 3024, private=True)
    assert await queue() == [(private, None)]
    assert await post(private) == 404
    await finish(private)
    assert await queue() == []
    assert (await client.put(f"{PULLS_PATH}/{private}/run", json={"pug": False})).json()["moved"] == 2
    rows = (await client.get(f"{BOT_PULLS_PATH}/pending", headers=bot)).json()
    assert [(row["id"], row["channel_id"], row["summary"]["pug"]) for row in rows] == [(private, "555", False)]


async def test_guildies_in_the_same_pickup_share_one_post(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    client, bot = member_client, {"X-API-Key": TEST_API_KEY}
    await _roster(db_sessionmaker, *range(10, 30))
    await client.put(f"{BOT_PULLS_PATH}/channel", json={"channel_id": "555"}, headers=bot)
    raid = _raid(0, range(27, 47))
    raid["started_at"] = (datetime.now(UTC) - timedelta(minutes=9)).isoformat()
    raid["ended_at"] = (datetime.now(UTC) - timedelta(minutes=4)).isoformat()
    uploads = []
    for discord_id, private in ((7176, True), (7177, False), (7178, False)):
        await login_as(client, discord_state, discord_id=discord_id)
        uploads.append(await _send(client, raid | {"pug": private}))
    hidden, first, second = uploads
    rows = (await client.get(f"{BOT_PULLS_PATH}/pending", headers=bot)).json()
    assert {row["id"]: row["channel_id"] for row in rows} == {hidden: None, first: "555", second: None}
    body = {"message_id": "12", "channel_id": "555"}
    assert (await client.put(f"{BOT_PULLS_PATH}/{first}/discord", json=body, headers=bot)).status_code == 204
    rows = (await client.get(f"{BOT_PULLS_PATH}/pending", headers=bot)).json()
    assert {row["id"]: row["channel_id"] for row in rows} == {hidden: None, first: "555", second: None}


async def test_pulls_already_here_are_sorted_once_by_the_migration(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    client = member_client
    await login_as(client, discord_state, discord_id=7180)
    pug = await _send(client, _raid(0, range(27, 47)))
    guild = await _send(client, _raid(600, range(10, 30)))
    unknown = await _send(client, _raid(1200, range(200, 220)))
    await _roster(db_sessionmaker, *range(10, 30))
    migration = import_module("sidequest_api.lib.migrations.versions.5e0d7c93ab14_sort_pickup_raids")
    async with db_sessionmaker() as session:
        connection = await session.connection()
        assert await connection.run_sync(migration.sort_pickups) == 1
        assert await connection.run_sync(migration.sort_pickups) == 0
        await session.commit()
        rows = (await session.execute(select(Pull.public_id, Pull.pug, Pull.review_status))).all()
    assert {tuple(row) for row in rows} == {
        (pug, True, "skipped"),
        (guild, False, "pending"),
        (unknown, False, "pending"),
    }


async def test_the_graph_uses_the_logs_own_timeline_or_what_an_older_log_kept(
    member_client: AsyncTestClient, discord_state: dict
) -> None:
    client = member_client
    await login_as(client, discord_state, discord_id=7190)
    old = _kill(0)  # 10 seconds, so four steps of three
    old["units"][1]["max_hp"] = 1000
    old["boss_hp"] = [[0, 100.0], [3000, 80.0], [6000, 90.0], [12000, 30.0]]
    hits = [
        {"t": t, "unit": 0, "source": 1, "spell_id": 5, "spell": "Rot", "amount": n}
        for t, n in ((100, 7), (9500, 3), (10400, 2))
    ]
    old["damage_hits"] = {"total": 3, "hits": hits}
    first = await _send(client, old)
    new = _kill(5)
    new["timeline"] = {
        "step_ms": 1000,
        "damage_done": list(range(1, 11)),
        "healing_done": [1] * 10,
        "damage_taken": [0] * 10,
    }
    await _send(client, new)
    capped = _kill(8)
    capped["boss_hp"] = []
    capped["damage_hits"] = {"total": 9, "hits": hits}
    await _send(client, capped)

    graphs = [fight["timeline"] for fight in (await client.get(f"{PULLS_PATH}/{first}/night")).json()]
    assert graphs == [
        {"step_ms": 3000, "damage": [200, 0, 300, 300], "healing": None, "taken": [7, 0, 0, 5], "estimated": True},
        {"step_ms": 3000, "damage": [6, 15, 24, 10], "healing": [3, 3, 3, 1], "taken": [0] * 4, "estimated": False},
        None,
    ]
    new["timeline"]["damage_taken"].pop()
    assert (await _upload(client, new)).status_code == 400
