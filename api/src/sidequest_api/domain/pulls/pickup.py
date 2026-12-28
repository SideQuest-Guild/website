"""Whether a raid was the guild's or a pickup group, going by who was in it."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import or_, select

from sidequest_common.models import BattlenetCharacter
from sidequest_common.schemas.characters import character_key

if TYPE_CHECKING:
    from datetime import datetime

    from sqlalchemy.ext.asyncio import AsyncSession

    from sidequest_common.schemas import PullSummary

SAME_GROUP_SHARE = 0.5
"""A group that keeps at least this share of its players is still the same run."""


def group(summary: PullSummary) -> dict[str, str]:
    """The full names of the players in a pull, by GUID."""
    return {
        unit.guid: unit.full_name for unit in summary.units if unit.kind == "player" and unit.guid.startswith("Player-")
    }


def player_id(guid: str) -> int | None:
    """The Battle.net id in a combat-log player GUID, when present."""
    if not guid.startswith("Player-"):
        return None
    try:
        number = int(guid.rsplit("-", 1)[-1], 16)
    except ValueError:
        return None
    return number if 0 < number < 2**63 else None


def same_group(now: dict[str, str], before: dict[str, str]) -> bool:
    """Whether ``before``'s players mostly carried on into ``now``."""
    return bool(now) and len(now.keys() & before.keys()) >= SAME_GROUP_SHARE * len(now)


async def is_pickup(session: AsyncSession, players: dict[str, str], when: datetime) -> bool:
    """Whether fewer than half of ``players`` were in the guild at the time.

    A character's GUID ends in its Battle.net id, in hex; the name is a second way to know it. Nobody matching at all
    says the roster or the log can't be read, not that it was a pickup: that stays with the guild.
    """
    ids = {number: guid for guid in players if (number := player_id(guid)) is not None}
    names = {character_key(name): guid for guid, name in players.items()}
    model = BattlenetCharacter
    statement = select(model.blizzard_id, model.slug).where(
        or_(model.blizzard_id.in_(list(ids)), model.slug.in_(list(names))),
        or_(model.in_roster.is_(True), model.left_roster_at > when),
    )
    guildies = {
        guid
        for character_id, slug in (await session.execute(statement)).all()
        for guid in (ids.get(character_id), names.get(slug))
        if guid
    }
    return 0 < len(guildies) < len(players) / 2
