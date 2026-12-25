"""Private history alongside an otherwise public character sheet."""

from datetime import timedelta
from typing import TYPE_CHECKING

from sidequest_common.models import BattlenetCharacter, WowCharacter
from tests.unit.api.conftest import login_as
from tests.unit.api.test_pulls import BASE_START, _pull_payload, _upload
from tests.unit.api.test_pvp import _score, _seed_match

if TYPE_CHECKING:
    from litestar.testing import AsyncTestClient
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

HISTORY = "/api/characters/Legs-Behindhead/history"


async def test_history_requires_membership(member_client: AsyncTestClient, discord_state: dict) -> None:
    assert (await member_client.get(HISTORY)).status_code == 401
    await login_as(member_client, discord_state, discord_id=81001, is_guild_member=False)
    assert (await member_client.get(HISTORY)).status_code == 403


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
