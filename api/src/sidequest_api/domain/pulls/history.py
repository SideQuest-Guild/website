"""Character appearances in visible guild raids and the viewer's pickup logs, and how they did in each."""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING

from sqlalchemy import func, or_, select
from sqlalchemy.orm import aliased

from sidequest_api.domain.pulls.services import raid_filter
from sidequest_common.models import Pull as PullRow
from sidequest_common.models import PullParticipant as PullParticipantRow
from sidequest_common.schemas.characters import BossTrend, CharacterPullAppearance, TrendNight, TrendPull
from sidequest_common.schemas.pulls import NIGHT_GAP

if TYPE_CHECKING:
    from sqlalchemy import ColumnElement
    from sqlalchemy.ext.asyncio import AsyncSession

TREND_NIGHTS = 12
"""How many nights of a boss a character's trends go back."""


def _appearances(
    slug: str, blizzard_id: int | None, *, guild_id: int, viewer_id: int
) -> tuple[ColumnElement[bool], ...]:
    """This character's guild raids and the viewer's own PUGs in this guild.

    Match by Battle.net id when known on both sides, otherwise only by a full name from the log.
    """
    if blizzard_id is not None:
        # A name-only fallback never overrides a participant whose id we do know and that isn't this character: two
        # characters that happen to share a canonical name must not get credited with each other's pulls.
        identity = or_(
            PullParticipantRow.blizzard_id == blizzard_id,
            PullParticipantRow.blizzard_id.is_(None) & (PullParticipantRow.character_slug == slug),
        )
    else:
        identity = PullParticipantRow.character_slug == slug
    scope = raid_filter() | (PullRow.pug.is_(True) & (PullRow.uploaded_by == viewer_id))
    return PullRow.guild_id == guild_id, identity, scope


async def pull_appearances(
    session: AsyncSession, slug: str, blizzard_id: int | None, *, guild_id: int, viewer_id: int
) -> list[CharacterPullAppearance]:
    """Every pull they were in that the viewer may see, unordered: the caller sorts."""
    statement = (
        select(
            PullRow.public_id, PullRow.started_at, PullRow.encounter_name, PullRow.zone, PullRow.success, PullRow.pug
        )
        .join(PullParticipantRow, PullParticipantRow.pull_id == PullRow.id)
        .where(*_appearances(slug, blizzard_id, guild_id=guild_id, viewer_id=viewer_id))
        .distinct()
    )
    rows = (await session.execute(statement)).all()
    return [
        CharacterPullAppearance(
            started_at=row.started_at,
            title=row.encounter_name,
            kind="pug" if row.pug else "guild",
            zone=row.zone,
            pull_id=row.public_id,
            success=row.success,
        )
        for row in rows
    ]


async def pull_trends(
    session: AsyncSession, slug: str, blizzard_id: int | None, *, guild_id: int, viewer_id: int
) -> list[BossTrend]:
    """How they did on every boss, night by night, wipes included. The boss pulled last comes first."""
    others = aliased(PullParticipantRow)
    raid_alive = select(func.avg(others.alive_ms)).where(others.pull_id == PullRow.id).scalar_subquery()
    statement = (
        select(
            PullRow.public_id,
            PullRow.started_at,
            PullRow.encounter_id,
            PullRow.encounter_name,
            PullRow.difficulty_id,
            PullRow.zone,
            PullRow.success,
            PullRow.boss_hp_pct_end,
            PullRow.fight_ms,
            PullRow.pug,
            PullParticipantRow.damage,
            PullParticipantRow.healing,
            PullParticipantRow.alive_ms,
            raid_alive.label("raid_alive_ms"),
        )
        .join(PullParticipantRow, PullParticipantRow.pull_id == PullRow.id)
        .where(
            *_appearances(slug, blizzard_id, guild_id=guild_id, viewer_id=viewer_id),
            PullRow.fight_ms > 0,
            PullParticipantRow.damage.is_not(None),
        )
        .order_by(PullRow.started_at, PullRow.id)
    )
    gap = timedelta(seconds=NIGHT_GAP)
    bosses: dict[tuple[int, int], BossTrend] = {}
    for row in await session.execute(statement):
        # Out and back in, so the boss pulled last ends up last.
        key = (row.encounter_id, row.difficulty_id)
        boss = bosses[key] = bosses.pop(key, None) or BossTrend(name=row.encounter_name, zone=row.zone, nights=[])
        night = boss.nights[-1] if boss.nights else None
        if night is None or night.pug != row.pug or row.started_at - night.pulls[-1].started_at >= gap:
            night = TrendNight(pug=row.pug, pulls=[])
            boss.nights.append(night)
        night.pulls.append(
            TrendPull(
                id=row.public_id,
                started_at=row.started_at,
                success=row.success,
                boss_hp_pct_end=row.boss_hp_pct_end,
                fight_ms=row.fight_ms,
                damage=row.damage,
                healing=row.healing,
                alive_ms=row.alive_ms,
                raid_alive_ms=round(row.raid_alive_ms),
            )
        )
    for boss in bosses.values():
        del boss.nights[:-TREND_NIGHTS]
    return list(reversed(bosses.values()))
