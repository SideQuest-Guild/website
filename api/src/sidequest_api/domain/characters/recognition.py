"""Private, actionable officer reminders based on the latest in-game ranks and earned badges."""

from collections import defaultdict
from datetime import timedelta
from typing import TYPE_CHECKING

from sqlalchemy import func, select
from sqlalchemy.orm import load_only

from sidequest_api.domain.member_links.services import MemberLinksService
from sidequest_common.models import (
    BattlenetCharacter,
    CharacterMilestone,
    GuildLogEntry,
    GuildRosterSnapshot,
    MemberBadge,
    WowCharacter,
)
from sidequest_common.schemas.characters import RankReminder, RecognitionPosted, character_key

if TYPE_CHECKING:
    from datetime import datetime

    from sqlalchemy.ext.asyncio import AsyncSession

LEVEL_CAP = 60
TENURE = timedelta(days=14)
DIGEST_SIZE = 10


async def _joins(session: AsyncSession) -> dict[str, datetime]:
    """Use the latest join, not an invitation or a membership from before a rejoin."""
    joins: dict[str, datetime] = {}
    statement = (
        select(GuildLogEntry.actor, func.max(GuildLogEntry.at))
        .where(GuildLogEntry.kind == "join")
        .group_by(GuildLogEntry.actor)
    )
    for actor, at in await session.execute(statement):
        key = character_key(actor)
        joins[key] = max(joins.get(key, at), at)
    return joins


async def pending_recognition(session: AsyncSession, now: datetime) -> list[RankReminder]:
    """One digest per sync. A fresh 60 can also be a rank review, never two separate posts."""
    ranks = await MemberLinksService(session).rank_names()
    eligible = [index for index, rank in ranks.items() if rank in {"New Arrival", "Adventurer"}]
    if not eligible:
        return []
    badges: dict[int, set[str]] = defaultdict(set)
    earned = select(MemberBadge.member_id, MemberBadge.badge_id).where(
        MemberBadge.badge_id.in_(("first_steps", "raid_regular"))
    )
    for member_id, badge in await session.execute(earned):
        badges[member_id].add(badge)
    # Same main as the addon's site import: explicit main, otherwise first character by key.
    mains: dict[int, str] = {}
    linked = (
        select(WowCharacter.member_id, WowCharacter.slug, WowCharacter.key)
        .where(WowCharacter.member_id.is_not(None))
        .order_by(WowCharacter.is_main.desc(), WowCharacter.key)
    )
    owners: dict[str, int] = {}
    for member_id, slug, key in await session.execute(linked):
        mains.setdefault(member_id, slug or key)
        owners.setdefault(slug or key, member_id)
    joins = await _joins(session)
    first_seen = dict(
        (await session.execute(select(WowCharacter.key, GuildRosterSnapshot.created_at).join(GuildRosterSnapshot)))
        .tuples()
        .all()
    )
    char = BattlenetCharacter
    milestone = CharacterMilestone
    query = (
        select(char, milestone.reached_at)
        .options(
            load_only(
                char.slug,
                char.name,
                char.surname,
                char.guild_rank,
                char.level,
                char.joined_roster_at,
                char.officer_recognition,
            )
        )
        .outerjoin(milestone, (milestone.slug == char.slug) & (milestone.level == LEVEL_CAP))
        .where(char.in_roster.is_(True), char.guild_rank.in_(eligible))
        .order_by(milestone.reached_at.desc().nulls_last(), char.slug)
    )
    result = []
    for row, reached in await session.execute(query):
        owner = owners.get(row.slug)
        if owner is not None and mains[owner] != row.slug:
            continue
        joined = row.joined_roster_at or first_seen.get(row.slug)
        if row.slug in joins:
            joined = max(joins[row.slug], row.joined_roster_at or joins[row.slug])
        earned_badges = badges[owner] if owner is not None else set()
        reminder = _reminder(row, ranks[row.guild_rank], earned_badges, joined=joined, reached=reached, now=now)
        if reminder:
            result.append(reminder)
            if len(result) == DIGEST_SIZE:
                break
    return result


def _reminder(
    row: BattlenetCharacter,
    rank: str,
    badges: set[str],
    *,
    joined: datetime | None,
    reached: datetime | None,
    now: datetime,
) -> RankReminder | None:
    sent = row.officer_recognition or {}
    hit = bool(
        reached and reached >= now - timedelta(days=1) and (not joined or reached >= joined) and "60" not in sent
    )
    promotion = None
    if row.level >= LEVEL_CAP and "raid_regular" in badges:
        promotion = "Seasoned Adventurer"
    elif rank == "New Arrival" and joined and now - joined >= TENURE and "first_steps" in badges:
        promotion = "Adventurer"
    if promotion in sent:
        promotion = None
    if not hit and not promotion:
        return None
    return RankReminder(slug=row.slug, name=f"{row.name} {row.surname}", rank=rank, hit_60=hit, promotion=promotion)


async def mark_recognition_posted(session: AsyncSession, data: RecognitionPosted) -> None:
    """Acknowledge only the milestones in the posted digest, not newly earned ones."""
    by_slug = {item.slug: item for item in data.items}
    char = BattlenetCharacter
    statement = (
        select(char)
        .options(load_only(char.slug, char.officer_recognition))
        .where(char.slug.in_(by_slug))
        .with_for_update()
    )
    for row in await session.scalars(statement):
        item = by_slug[row.slug]
        sent = dict(row.officer_recognition or {})
        if item.hit_60:
            sent["60"] = data.discord_message_id
        if item.promotion:
            sent[item.promotion] = data.discord_message_id
        row.officer_recognition = sent
    await session.commit()
