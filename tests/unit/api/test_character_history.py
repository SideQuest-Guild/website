"""Private history alongside an otherwise public character sheet."""

from datetime import timedelta
from typing import TYPE_CHECKING

import pytest

from sidequest_common.models import BattlenetCharacter, WowCharacter
from tests.unit.api.conftest import login_as
from tests.unit.api.test_pulls import BASE_START, _pull_payload, _upload
from tests.unit.api.test_pvp import _score, _seed_match

if TYPE_CHECKING:
    from litestar.testing import AsyncTestClient
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

HISTORY = "/api/characters/Legs-Behindhead/history"
TRENDS = "/api/characters/Legs-Behindhead/trends"


@pytest.mark.parametrize("path", [HISTORY, TRENDS])
async def test_history_requires_membership(member_client: AsyncTestClient, discord_state: dict, path: str) -> None:
    assert (await member_client.get(path)).status_code == 401
    await login_as(member_client, discord_state, discord_id=81001, is_guild_member=False)
    assert (await member_client.get(path)).status_code == 403


async def test_linked_battleground_appearance_does_not_match_another_legs(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    async with db_sessionmaker() as session:
        player = WowCharacter(name="Legs", realm="Forever", key="legs-behindhead", slug="legs-behindhead")
        session.add(player)
        match = await _seed_match(session, external_id="warsong", ended_at=BASE_START)
        other = await _seed_match(session, external_id="different-legs", ended_at=BASE_START)
        session.add(_score(match, name="Legs", character_id=player.id))
        session.add(_score(other, name="Legs"))
        match_id = str(match.id)
        await session.commit()
    await login_as(member_client, discord_state, discord_id=81004, roles=[])
    runs = (await member_client.get(HISTORY)).json()
    assert [(run["kind"], run["match_id"], run["title"]) for run in runs] == [("pvp", match_id, "Warsong Gulch")]


async def test_character_nights_separate_pickups_and_restrict_them_to_the_uploader(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    async with db_sessionmaker() as session:
        session.add(
            BattlenetCharacter(slug="legs-behindhead", name="Legs", surname="Behindhead", blizzard_id=1, level=60)
        )
        await session.commit()
    await login_as(member_client, discord_state, discord_id=81002, roles=[])
    ids = []
    # Upload the pickup last so the next guild pull doesn't inherit the previous upload's pickup status.
    for minutes, pug in [(0, False), (10, False), (190, False), (5, True)]:
        payload = _pull_payload(started_at=BASE_START + timedelta(minutes=minutes), logger_name="Legs", pug=pug)
        payload["encounter"]["success"] = minutes == 10
        ids.append((await _upload(member_client, payload)).json()["id"])

    response = await member_client.get(HISTORY)
    assert "no-store" in response.headers["cache-control"]
    runs = response.json()
    assert [run["kind"] for run in runs] == ["guild", "pug", "guild"]
    assert [run["title"] for run in runs] == ["Hyjal Summit"] * 3
    assert [[attempt["id"] for attempt in run["pulls"]] for run in runs] == [[ids[2]], [ids[3]], [ids[0], ids[1]]]
    assert [attempt["success"] for attempt in runs[-1]["pulls"]] == [False, True]
    await login_as(member_client, discord_state, discord_id=81003, roles=[])
    assert (await member_client.get(HISTORY)).json() == [runs[0], runs[2]]


async def test_trends_group_every_pull_by_boss_and_night(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    async with db_sessionmaker() as session:
        session.add(
            BattlenetCharacter(slug="legs-behindhead", name="Legs", surname="Behindhead", blizzard_id=1, level=60)
        )
        await session.commit()
    await login_as(member_client, discord_state, discord_id=81005, roles=[])
    ids = []
    # A wipe and a kill one night, another boss, a week later, and a pickup that only its uploader may see.
    week = 7 * 24 * 60
    pulls = [(0, 3021, False), (10, 3021, False), (20, 3022, False), (week, 3021, False), (week + 5, 3021, True)]
    for minutes, encounter, pug in pulls:
        payload = _pull_payload(
            started_at=BASE_START + timedelta(minutes=minutes), logger_name="Legs", encounter_id=encounter, pug=pug
        )
        payload["encounter"] |= {"success": minutes == 10, "fight_ms": 100_000}
        payload["units"] = [
            {"guid": "Player-9-00000001", "name": "Legs Behindhead", "kind": "player"},
            {"guid": "Player-9-00000002", "name": "Nox Zul", "kind": "player"},
            {"guid": "Pet-1", "name": "Imp", "kind": "pet", "owner": 0},
        ]
        payload["totals"] = [
            {"unit": unit, "damage_done": damage, "healing_done": 7, "overhealing": 0, "damage_taken": 0}
            for unit, damage in [(0, 5000), (1, 100), (2, 1000)]
        ]
        # Legs falls 40s in and is back 20s later. Nox falls 80s in, and that late reading is only his corpse's.
        payload["deaths"] = [{"unit": 0, "t": 40_000, "x": 0, "y": 0}, {"unit": 1, "t": 80_000, "x": 0, "y": 0}]
        payload["tracks"]["units"] = {
            "0": [[0, 0, 0, 100], [40_500, 0, 0, 3], [60_000, 0, 0, 40]],
            "1": [[0, 0, 0, 100], [90_000, 0, 0, 0]],
        }
        response = await _upload(member_client, payload)
        assert response.status_code == 201, response.text
        ids.append(response.json()["id"])

    response = await member_client.get(TRENDS)
    assert "no-store" in response.headers["cache-control"]
    first, other = response.json()
    assert [[pull["id"] for pull in night["pulls"]] for night in first["nights"]] == [ids[:2], [ids[3]], [ids[4]]]
    assert [night["pug"] for night in first["nights"]] == [False, False, True]
    assert [[pull["id"] for pull in night["pulls"]] for night in other["nights"]] == [[ids[2]]]
    pull = first["nights"][0]["pulls"][1]
    assert pull["success"]
    # The imp's damage is Legs' too.
    assert (pull["damage"], pull["healing"], pull["fight_ms"]) == (6000, 14, 100_000)
    assert (pull["alive_ms"], pull["raid_alive_ms"]) == (80_000, 80_000)

    await login_as(member_client, discord_state, discord_id=81006, roles=[])
    assert [len(boss["nights"]) for boss in (await member_client.get(TRENDS)).json()] == [2, 1]
