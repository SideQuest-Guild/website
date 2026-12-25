"""A member's view of a character's logged runs and recorded attendance."""

from datetime import timedelta
from typing import TYPE_CHECKING

from sqlalchemy import select

from sidequest_api.domain.characters.attendance import raid_appearances, wow_character_ids
from sidequest_api.domain.pulls.history import pull_appearances
from sidequest_api.domain.pvp.identity import score_character_id
from sidequest_common.models import BattlegroundMatch, BattlegroundScore, BattlenetCharacter
from sidequest_common.schemas.characters import CharacterAttempt, CharacterRun
from sidequest_common.schemas.pulls import NIGHT_GAP

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


async def character_history(session: AsyncSession, slug: str, *, guild_id: int, viewer_id: int) -> list[CharacterRun]:
    """Keep guild and pickup reviews separate even when they share a zone and start time."""
    blizzard_id = await session.scalar(select(BattlenetCharacter.blizzard_id).where(BattlenetCharacter.slug == slug))
    appearances = await pull_appearances(session, slug, blizzard_id, guild_id=guild_id, viewer_id=viewer_id)
    appearances.sort(key=lambda row: row.started_at)
    runs: list[CharacterRun] = []
    latest: dict[tuple[str, str], CharacterRun] = {}
    gap = timedelta(seconds=NIGHT_GAP)
    for row in appearances:
        key = (row.kind, row.zone)
        run = latest.get(key)
        if run is None or row.started_at - run.pulls[-1].started_at >= gap:
            run = CharacterRun(kind=row.kind, started_at=row.started_at, title=row.zone)
            latest[key] = run
            runs.append(run)
        run.pulls.append(
            CharacterAttempt(id=row.pull_id, started_at=row.started_at, encounter=row.title, success=row.success)
        )

    character_ids = await wow_character_ids(session, slug, blizzard_id)
    runs.extend(await raid_appearances(session, slug, character_ids=character_ids))
    if character_ids:
        matches = (
            select(BattlegroundMatch.id, BattlegroundMatch.map, BattlegroundMatch.ended_at, BattlegroundMatch.duration)
            .join(BattlegroundScore, BattlegroundScore.match_id == BattlegroundMatch.id)
            .where(score_character_id().in_(character_ids))
            .distinct()
        )
        for match_id, title, ended_at, duration in (await session.execute(matches)).tuples():
            runs.append(
                CharacterRun(
                    kind="pvp", title=title, match_id=match_id, started_at=ended_at - timedelta(seconds=duration)
                )
            )
    runs.sort(key=lambda run: run.started_at, reverse=True)
    return runs
