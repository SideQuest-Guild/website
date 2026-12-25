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

from sqlalchemy import func, select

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
