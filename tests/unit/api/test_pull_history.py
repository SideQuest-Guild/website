"""``domain/pulls/history``: a character's pull appearances, and the ``pull_participant`` rows behind them.

Covers matching by Battle.net id, the canonical-name fallback when no id resolves, scope (guild raids plus only the
viewer's own PUGs), a richer re-upload replacing a pull's group without duplicating rows, refusing to conflate two
real characters that share a canonical name, and the migration backfill for pulls stored before this feature.
"""

from __future__ import annotations

import gzip
import json
from datetime import timedelta
from importlib import import_module
from typing import TYPE_CHECKING
from uuid import uuid4

from sqlalchemy import delete, func, select, update

from sidequest_api.domain.pulls.history import pull_appearances
from sidequest_common.models import BattlenetCharacter, Member
from sidequest_common.models import Pull as PullRow
from sidequest_common.models import PullParticipant as PullParticipantRow
from tests.unit.api.conftest import login_as
from tests.unit.api.test_pull_parses import _raid, _roster
from tests.unit.api.test_pulls import BASE_START, _pull_payload, _upload

if TYPE_CHECKING:
    from litestar.testing import AsyncTestClient
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.conftest import GUILD_ID

_backfill_migration = import_module("sidequest_api.lib.migrations.versions.d8012159da82_add_pull_participants")
_trends_migration = import_module("sidequest_api.lib.migrations.versions.a93d5f07c1be_character_trends")
_charmed_migration = import_module("sidequest_api.lib.migrations.versions.b4c81e7f2a56_charmed_players")


async def _member_id(sessions: async_sessionmaker[AsyncSession], discord_id: int) -> int:
    async with sessions() as session:
        return (await session.execute(select(Member.id).where(Member.discord_id == discord_id))).scalar_one()


def _group(
    minute: int,
    players: list[tuple[str, str]],
    *,
    encounter: int = 3021,
    zone: str = "Hyjal Summit",
    pug: bool = False,
    sample_count: int = 2,
) -> dict:
    """A kill with these exact (guid, name) players, not generated from a range."""
    pull = _pull_payload(
        started_at=BASE_START + timedelta(minutes=minute),
        encounter_id=encounter,
        zone=zone,
        pug=pug,
        sample_count=sample_count,
    )
    boss = pull["units"][1]
    pull["units"] = [{"guid": guid, "name": name, "kind": "player"} for guid, name in players]
    pull["units"].append(boss)
    pull["totals"] = pull["deaths"] = []
    return pull


async def _send(client: AsyncTestClient, pull: dict) -> str:
    response = await _upload(client, pull, gzip_body=True)
    assert response.status_code in (200, 201), response.text
    return response.json()["id"]


async def test_matches_by_battlenet_id(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    client = member_client
    await login_as(client, discord_state, discord_id=9001)
    await _roster(db_sessionmaker, *range(10, 20))
    pull_id = await _send(client, _raid(0, range(10, 20)))
    viewer_id = await _member_id(db_sessionmaker, 9001)

    async with db_sessionmaker() as session:
        appearances = await pull_appearances(session, "guildie-15", 15, guild_id=GUILD_ID, viewer_id=viewer_id)

    assert len(appearances) == 1
    appearance = appearances[0]
    assert appearance.kind == "guild"
    assert appearance.pull_id == pull_id
    assert appearance.zone == "Hyjal Summit"
    assert appearance.success is True


async def test_falls_back_to_canonical_name_without_a_reliable_id(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    client = member_client
    await login_as(client, discord_state, discord_id=9002)
    await _roster(db_sessionmaker, *range(30, 40))
    filler = [(f"Player-9-{n:08X}", f"Someone {n}") for n in range(30, 40)]
    guest = ("Player-9-unknown", "Melly Stormwind-Forever")
    pull_id = await _send(client, _group(0, [*filler, guest], encounter=3022))
    viewer_id = await _member_id(db_sessionmaker, 9002)

    async with db_sessionmaker() as session:
        appearances = await pull_appearances(session, "melly-stormwind", 70, guild_id=GUILD_ID, viewer_id=viewer_id)

    assert [a.pull_id for a in appearances] == [pull_id]


async def test_scope_is_guild_raids_and_only_the_viewers_own_pugs(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    client = member_client
    await _roster(db_sessionmaker, *range(40, 50))
    filler = [(f"Player-9-{n:08X}", f"Someone {n}") for n in range(40, 50)]
    target = ("Player-9-00FF0002", "Lira-Ashwood")
    players = [*filler, target]

    await login_as(client, discord_state, discord_id=9003)
    viewer_id = await _member_id(db_sessionmaker, 9003)
    # A guild pull in a zone that isn't a recognized raid never counts toward a character's history.
    await _send(client, _group(0, players, encounter=3023, zone="Scarlet Monastery"))
    # Another member's own PUG, even in a real raid, is theirs alone.
    await login_as(client, discord_state, discord_id=9004)
    await _send(client, _group(10, players, encounter=3024, pug=True))
    # The viewer's own PUG counts.
    await login_as(client, discord_state, discord_id=9003)
    own_pug = await _send(client, _group(20, players, encounter=3025, pug=True))

    async with db_sessionmaker() as session:
        appearances = await pull_appearances(session, "lira-ashwood", None, guild_id=GUILD_ID, viewer_id=viewer_id)

    assert [a.pull_id for a in appearances] == [own_pug]
    assert appearances[0].kind == "pug"


async def test_richer_reupload_replaces_the_group_without_duplicates(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    client = member_client
    await login_as(client, discord_state, discord_id=9005)
    await _roster(db_sessionmaker, *range(50, 60))
    viewer_id = await _member_id(db_sessionmaker, 9005)
    filler = [(f"Player-9-{n:08X}", f"Someone {n}") for n in range(50, 60)]
    leaving = ("Player-9-00FF0003", "Outgoing-Guildmate")
    joining = ("Player-9-00FF0004", "Incoming-Guildmate")

    first = await _send(client, _group(0, [*filler, leaving], encounter=3026, sample_count=2))
    richer = await _send(client, _group(0, [*filler, joining], encounter=3026, sample_count=50))
    assert richer == first  # same dedupe window: a replace, not a second pull

    async with db_sessionmaker() as session:
        gone = await pull_appearances(session, "outgoing-guildmate", None, guild_id=GUILD_ID, viewer_id=viewer_id)
        stayed = await pull_appearances(session, "incoming-guildmate", None, guild_id=GUILD_ID, viewer_id=viewer_id)
        count = await session.scalar(
            select(func.count())
            .select_from(PullParticipantRow)
            .join(PullRow, PullRow.id == PullParticipantRow.pull_id)
            .where(PullRow.public_id == first)
        )

    assert gone == []
    assert [a.pull_id for a in stayed] == [first]
    assert count == len(filler) + 1  # the old group's extra member was replaced, not kept alongside the new one


async def test_does_not_conflate_two_characters_sharing_a_canonical_name(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    client = member_client
    await login_as(client, discord_state, discord_id=9006)
    await _roster(db_sessionmaker, *range(60, 70))
    viewer_id = await _member_id(db_sessionmaker, 9006)
    async with db_sessionmaker() as session:
        session.add(
            BattlenetCharacter(
                slug="melly-stormwind",
                blizzard_id=70,
                name="Melly",
                surname="Stormwind",
                level=60,
                in_roster=True,
            )
        )
        await session.commit()
    filler = [(f"Player-9-{n:08X}", f"Someone {n}") for n in range(60, 70)]
    known = ("Player-9-00000046", "Melly-Stormwind")  # 0x46 == 70: the registered character
    stranger = ("Player-9-00FF0005", "Melly-Stormwind")  # unregistered id, same display name

    known_pull = await _send(client, _group(0, [*filler, known], encounter=3027))
    await _send(client, _group(10, [*filler, stranger], encounter=3028))

    async with db_sessionmaker() as session:
        appearances = await pull_appearances(session, "melly-stormwind", 70, guild_id=GUILD_ID, viewer_id=viewer_id)

    assert [a.pull_id for a in appearances] == [known_pull]


async def test_backfill_covers_pulls_stored_before_this_feature(
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    await _roster(db_sessionmaker, 80)
    payload = _group(0, [(f"Player-9-{80:08X}", "Someone 80"), ("Player-9-00FF0006", "Relic-Dustwind")])
    payload_gz = gzip.compress(json.dumps(payload).encode())

    async with db_sessionmaker() as session:
        session.add(
            PullRow(
                public_id=f"legacy{uuid4().hex[:8]}",
                guild_id=GUILD_ID,
                uploaded_by=None,
                encounter_id=payload["encounter"]["id"],
                encounter_name=payload["encounter"]["name"],
                zone=payload["encounter"]["zone"],
                difficulty_id=payload["encounter"]["difficulty"],
                group_size=payload["encounter"]["group_size"],
                success=payload["encounter"]["success"],
                fight_ms=payload["encounter"]["fight_ms"],
                started_at=BASE_START,
                ended_at=BASE_START + timedelta(seconds=1),
                death_count=0,
                track_sample_count=0,
                payload_gz=payload_gz,
            )
        )
        await session.commit()

        await session.run_sync(
            lambda sync_session: _backfill_migration._backfill(sync_session.connection(), PullParticipantRow.__table__)
        )
        roster = await pull_appearances(session, "guildie-80", 80, guild_id=GUILD_ID, viewer_id=-1)
        assert len(roster) == 1

        appearances = await pull_appearances(session, "relic-dustwind", None, guild_id=GUILD_ID, viewer_id=-1)

    assert len(appearances) == 1
    assert appearances[0].zone == "Hyjal Summit"


async def test_the_trends_migration_fills_in_what_an_upload_would_store(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    await login_as(member_client, discord_state, discord_id=9011)
    # One brought back, one dead twice, one untouched with a pet's pet, and a log from before totals.
    pull = _group(
        0, [("Player-9-000000A1", "Ada One"), ("Player-9-000000A2", "Bo Two"), ("Player-9-000000A3", "Cy Six")]
    )
    pull["encounter"]["fight_ms"] = 60_000
    count = len(pull["units"])
    pull["units"] += [
        {"guid": "Pet-1", "name": "Wolf", "kind": "pet", "owner": 2},
        {"guid": "Pet-2", "name": "Spirit", "kind": "pet", "owner": count},
    ]
    pull["totals"] = [
        {"unit": unit, "damage_done": damage, "healing_done": 5, "overhealing": 0, "damage_taken": 0}
        for unit, damage in [(0, 100), (2, 300), (count, 40), (count + 1, 2)]
    ]
    pull["deaths"] = [{"unit": unit, "t": t, "x": 0, "y": 0} for unit, t in [(0, 10_000), (1, 5000), (1, 50_000)]]
    pull["tracks"]["units"] = {"0": [[30_000, 0, 0, 50]], "1": [[6000, 0, 0, 1], [20_000, 0, 0, 80]]}
    await _send(member_client, pull)
    await _send(member_client, _group(10, [("Player-9-000000A1", "Ada One")]))

    columns = (PullParticipantRow.damage, PullParticipantRow.healing, PullParticipantRow.alive_ms)
    stored = select(PullParticipantRow.pull_id, PullParticipantRow.guid, *columns).order_by(PullParticipantRow.id)
    async with db_sessionmaker() as session:
        uploaded = (await session.execute(stored)).all()
        await session.execute(update(PullParticipantRow).values(damage=None, healing=None, alive_ms=None))
        await session.run_sync(lambda sync_session: _trends_migration._backfill(sync_session.connection()))
        assert (await session.execute(stored)).all() == uploaded
    assert [row[2:4] for row in uploaded if row.guid.endswith("A1")].count((None, None)) == 1
    assert {tuple(row[1:]) for row in uploaded if row.damage is not None} == {
        ("Player-9-000000A1", 100, 5, 40_000),
        ("Player-9-000000A2", 0, 0, 35_000),
        ("Player-9-000000A3", 342, 15, 60_000),
    }


async def test_a_charmed_player_is_a_player_in_new_uploads_and_in_stored_ones(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    await login_as(member_client, discord_state, discord_id=9012)
    pull = _group(0, [("Player-9-000000A1", "Ada One"), ("Player-9-000000A2", "Bo-Two-Normal-US")])
    pull["encounter"]["fight_ms"] = 60_000
    # What Companion sent for someone a boss charmed: a pet, owned by nobody.
    pull["units"][1]["kind"] = "pet"
    pull["units"].append({"guid": "Pet-1", "name": "Imp", "kind": "pet", "owner": 1})
    pull["totals"] = [
        {"unit": unit, "damage_done": damage, "healing_done": 5, "overhealing": 0, "damage_taken": 0}
        for unit, damage in [(0, 100), (1, 300), (3, 40)]
    ]
    pull["deaths"] = [{"unit": 1, "t": 45_000, "x": 0, "y": 0}]
    public_id = await _send(member_client, pull)

    async def report() -> list[dict]:
        detail = (await member_client.get(f"/api/pulls/{public_id}")).json()
        assert detail["character_slugs"]["Player-9-000000A2"] == "bo-two"
        return detail["summary"]["units"]

    bo = (await report())[1]
    assert (bo["kind"], bo["name"], bo["surname"], bo["owner"]) == ("player", "Bo", "Two", None)

    row = PullParticipantRow
    stored = select(row.guid, row.blizzard_id, row.character_slug, row.damage, row.healing, row.alive_ms).order_by(
        row.guid
    )
    async with db_sessionmaker() as session:
        uploaded = (await session.execute(stored)).all()
        assert tuple(uploaded[1]) == ("Player-9-000000A2", 0xA2, "bo-two", 340, 10, 45_000)
        # As it was stored before the site knew better.
        await session.execute(delete(row).where(row.guid == "Player-9-000000A2"))
        await session.execute(update(PullRow).values(payload_gz=gzip.compress(json.dumps(pull).encode())))
        await session.run_sync(lambda sync_session: _charmed_migration._repair(sync_session.connection()))
        await session.run_sync(lambda sync_session: _charmed_migration._repair(sync_session.connection()))
        assert (await session.execute(stored)).all() == uploaded
        await session.commit()
    assert (await report())[1] == bo
