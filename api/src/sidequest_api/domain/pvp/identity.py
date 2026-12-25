"""Recover unlinked Forever scores without re-importing a match or modifying it on a read."""

from typing import TYPE_CHECKING

from sqlalchemy import case, func, select

from sidequest_common.models import BattlegroundScore, WowCharacter

if TYPE_CHECKING:
    from uuid import UUID

    from sqlalchemy.sql.elements import ColumnElement


def score_character_id() -> ColumnElement[UUID]:
    """Prefer the saved link; otherwise match the full scoreboard name, never a first name alone.

    Older imports recorded ``First Surname`` but looked for it in the first-name column. A synced
    character may still have a legacy realm key, so use its Battle.net slug when the key misses.
    Correlate only the score: callers can join the resulting ID to WowCharacter in the outer query.
    """
    key = func.lower(func.replace(func.trim(BattlegroundScore.name), " ", "-"))
    candidates = select(WowCharacter.id).correlate(BattlegroundScore).where(key.contains("-"))
    exact = candidates.where(WowCharacter.key == key).scalar_subquery()
    # Slugs are indexed but not unique; don't assign an ambiguous historical score.
    legacy = candidates.where(WowCharacter.slug == key)
    unique_slug = case((~legacy.offset(1).exists(), legacy.limit(1).scalar_subquery()))
    return func.coalesce(BattlegroundScore.character_id, exact, unique_slug)
