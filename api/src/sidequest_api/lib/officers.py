"""Officer-rank detection shared by ``GuildHubService.get_officers`` and ``RecruitmentService``'s officer rule.

Whether a character's guild rank (or that of a linked member's other characters) counts as officer, by
``GuildRank.is_officer`` (rank 0 alone until any have been imported).
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID  # noqa: TC003 - SQLAlchemy needs it at runtime

from sqlalchemy import select

from sidequest_common.models import GuildRank, GuildRosterSnapshot, WowCharacter

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


async def officer_rank_indices(session: AsyncSession) -> set[int]:
    """Rank indices that count as officer.

    ``GuildRank.is_officer`` true, or rank 0 (Guild Master) alone until an addon with officer access has ever
    imported rank flags.
    """
    rank_rows = (await session.execute(select(GuildRank))).scalars().all()
    return {rank.rank_index for rank in rank_rows if rank.is_officer} if rank_rows else {0}


async def is_officer_rank(session: AsyncSession, character_id: UUID) -> bool:
    """Whether this character's latest roster rank is an officer rank. No roster row: not an officer."""
    officer_indices = await officer_rank_indices(session)
    if not officer_indices:
        return False
    rank_index = (
        await session.execute(
            select(GuildRosterSnapshot.rank_index).where(GuildRosterSnapshot.character_id == character_id)
        )
    ).scalar_one_or_none()
    return rank_index is not None and rank_index in officer_indices


async def is_officer_character(session: AsyncSession, character_id: UUID | None) -> bool:
    """Whether this character, or any other character linked to the same member, holds an officer rank.

    Catches a GM's (or other officer's) alt: linking an alt to an officer's member can't let that alt win either.
    """
    if character_id is None:
        return False
    if await is_officer_rank(session, character_id):
        return True
    member_id = (
        await session.execute(select(WowCharacter.member_id).where(WowCharacter.id == character_id))
    ).scalar_one_or_none()
    if member_id is None:
        return False
    other_ids = (
        (await session.execute(select(WowCharacter.id).where(WowCharacter.member_id == member_id))).scalars().all()
    )
    for other_id in other_ids:
        if other_id != character_id and await is_officer_rank(session, other_id):
            return True
    return False
