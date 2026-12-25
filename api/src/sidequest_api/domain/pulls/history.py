"""Character appearances in visible guild raids and the viewer's pickup logs."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import or_, select

from sidequest_api.domain.pulls.services import raid_filter
from sidequest_common.models import Pull as PullRow
from sidequest_common.models import PullParticipant as PullParticipantRow
from sidequest_common.schemas.characters import CharacterPullAppearance

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


async def pull_appearances(
    session: AsyncSession,
    slug: str,
    blizzard_id: int | None,
    *,
    guild_id: int,
    viewer_id: int,
) -> list[CharacterPullAppearance]:
    """This character's guild raids and the viewer's own PUGs in this guild, unordered: the caller sorts.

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
    statement = (
        select(
            PullRow.public_id, PullRow.started_at, PullRow.encounter_name, PullRow.zone, PullRow.success, PullRow.pug
        )
        .join(PullParticipantRow, PullParticipantRow.pull_id == PullRow.id)
        .where(PullRow.guild_id == guild_id, identity, scope)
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
