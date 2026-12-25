"""The Herald's real-highlights collector: short, public-safe ``Section``/``Line`` digests built straight from SQL.

Each ``_*`` helper looks at one slice of guild activity in ``[start, end)`` and returns a ``Section`` with 2-4 short
lines, or ``None`` when the week had nothing to say. Nothing here invents a fact: a section with no rows is simply
left out, except "Coming Up", which always carries at least the standing links.
"""

from __future__ import annotations

from datetime import date, timedelta
from statistics import median
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from sidequest_api.domain.market.report import MOVER_MIN_CHANGE, MOVER_MIN_PRICE, MOVER_MIN_SOLD
from sidequest_api.domain.weekly.raids import MIN_RAIDERS, raid_results
from sidequest_api.domain.weekly.schemas import Line, Section
from sidequest_common.models import (
    BattlenetCharacter,
    CharacterMilestone,
    EventSignup,
    GuildEvent,
    LootAward,
    MarketItem,
    Member,
    SessionCharacterPresence,
    WowCharacter,
)

if TYPE_CHECKING:
    from datetime import datetime

    from sqlalchemy.ext.asyncio import AsyncSession

QUALITY_NAMES: dict[int, str] = {1: "Common", 2: "Uncommon", 3: "Rare", 4: "Epic", 5: "Legendary"}
MIN_PRICED_DAYS = 5
MARKET_LIMIT = 3
SECTION_LINE_LIMIT = 4


def _gold(copper: int) -> str:
    gold, remainder = divmod(copper, 10000)
    silver, coins = divmod(remainder, 100)
    price = f"{gold}g{silver:02d}s" if gold else f"{silver}s"
    return f"{price}{coins:02d}c" if coins else price


async def _milestones(session: AsyncSession, start: datetime, end: datetime) -> Section | None:
    rows = (
        (
            await session.execute(
                select(CharacterMilestone)
                .join(BattlenetCharacter, BattlenetCharacter.slug == CharacterMilestone.slug)
                .where(
                    BattlenetCharacter.in_roster.is_(True),
                    CharacterMilestone.level.in_((40, 60)),
                    CharacterMilestone.reached_at >= start,
                    CharacterMilestone.reached_at < end,
                )
                .order_by(CharacterMilestone.level.desc(), CharacterMilestone.reached_at)
            )
        )
        .scalars()
        .all()
    )
    if not rows:
        return None
    lines = [Line(text=f"{row.name}-{row.surname} reached level {row.level}") for row in rows]
    return Section(title="Milestones", lines=lines)


async def _roster(session: AsyncSession, start: datetime, end: datetime) -> Section | None:
    # Count confirmations, not officer audit notes or Discord handles, on the public page.
    lines = []
    for field, label in (
        (Member.roster_confirmed_at, "Roster confirmations"),
        (Member.trial_started_at, "New raid trials"),
    ):
        total = await session.scalar(
            select(func.count())
            .select_from(Member)
            .where(Member.is_guild_member.is_(True), Member.roster_removed_at.is_(None), field >= start, field < end)
        )
        if total:
            lines.append(Line(text=f"{label}: {total}"))
    if not lines:
        return None
    return Section(title="Roster", lines=lines[:SECTION_LINE_LIMIT])


async def _raid_nights(session: AsyncSession, start: datetime, end: datetime) -> Section | None:
    rows = await session.execute(
        select(GuildEvent, EventSignup.member_id)
        .join(EventSignup, EventSignup.event_id == GuildEvent.id)
        .join(Member, Member.id == EventSignup.member_id)
        .where(
            GuildEvent.kind == "raid",
            GuildEvent.starts_at >= start,
            GuildEvent.starts_at < end,
            GuildEvent.status != "cancelled",
            EventSignup.attended.is_(True),
            EventSignup.bench.is_(False),
            Member.is_guild_member.is_(True),
            Member.roster_removed_at.is_(None),
        )
        .order_by(GuildEvent.starts_at)
    )
    attendance: dict[GuildEvent, set[int]] = {}
    for event, member_id in rows:
        attendance.setdefault(event, set()).add(member_id)
    events = [event for event, members in attendance.items() if len(members) >= MIN_RAIDERS]
    if not events:
        return None
    attended = len({member for event in events for member in attendance[event]})
    count = "1 raid" if len(events) == 1 else f"{len(events)} raids"
    lines = [Line(text=f"{count} · {attended} raiders", url="/events/")]
    lines.extend(
        Line(text=f"{event.title} on {event.starts_at.astimezone(ZoneInfo('America/Chicago')):%A}")
        for event in events[: SECTION_LINE_LIMIT - 1]
    )
    return Section(title="Raid Nights", lines=lines)


def _boss_kills(kills: dict[int, tuple[str, str]], prior: set[int]) -> Section | None:
    if not kills:
        return None
    firsts = sorted({name for boss, (name, _) in kills.items() if boss not in prior})
    lines = []
    if firsts:
        word = "kill" if len(firsts) == 1 else "kills"
        lines.append(Line(text=f"First recorded {word}: {', '.join(firsts[:3])}", url="/pulls/"))
    for name, zone in kills.values():
        if len(lines) >= SECTION_LINE_LIMIT:
            break
        lines.append(Line(text=f"Downed {name} in {zone}", url="/pulls/"))
    return Section(title="Boss Kills", lines=lines)


def _closest_wipe(wipe: tuple[str, float] | None) -> Section | None:
    if wipe is None:
        return None
    return Section(
        title="Closest Wipe",
        lines=[Line(text=f"{wipe[0]} had {wipe[1]:.1f}% health left", url="/pulls/")],
    )


async def _standout_loot(session: AsyncSession, start: datetime, end: datetime) -> Section | None:
    guild_sessions = (
        select(SessionCharacterPresence.session_id)
        .join(WowCharacter, WowCharacter.id == SessionCharacterPresence.character_id)
        .join(Member, Member.id == WowCharacter.member_id)
        .where(
            SessionCharacterPresence.standby.is_(False),
            Member.is_guild_member.is_(True),
            Member.roster_removed_at.is_(None),
        )
        .group_by(SessionCharacterPresence.session_id)
        .having(func.count(Member.id.distinct()) >= MIN_RAIDERS)
    )
    rows = (
        await session.execute(
            select(LootAward, WowCharacter.name, WowCharacter.surname)
            .outerjoin(WowCharacter, WowCharacter.id == LootAward.character_id)
            .outerjoin(
                BattlenetCharacter, BattlenetCharacter.slug == func.coalesce(WowCharacter.slug, WowCharacter.key)
            )
            .where(
                LootAward.at >= start,
                LootAward.at < end,
                LootAward.voided_at.is_(None),
                LootAward.character_id.is_(None) | BattlenetCharacter.in_roster.is_(True),
            )
            .where(LootAward.session_id.is_(None) | LootAward.session_id.in_(guild_sessions))
            .order_by(LootAward.quality.desc(), LootAward.at)
            .limit(3)
        )
    ).all()
    if not rows:
        return None
    lines = []
    for award, char_name, char_surname in rows:
        quality = QUALITY_NAMES.get(award.quality, "item")
        winner = f"{char_name}-{char_surname}" if char_name else "the guild"
        lines.append(Line(text=f"{winner} won {award.item_name} ({quality})", url=f"/items/detail/?id={award.item_id}"))
    return Section(title="Standout Loot", lines=lines)


def _weekly_lows(days: list, end: date) -> tuple[int, int] | None:
    """Compare the medians of daily low asks in the two weeks before the UTC cutoff."""
    recent = end - timedelta(days=7)
    before = recent - timedelta(days=7)
    lows = {d: low for day, low, _ in days if low > 0 and before <= (d := date.fromisoformat(day)) < end}
    old = [p for d, p in lows.items() if d < recent]
    new = [p for d, p in lows.items() if d >= recent]
    if min(len(old), len(new)) < MIN_PRICED_DAYS:
        return None
    return round(median(old)), round(median(new))


async def _market_movement(session: AsyncSession, end: datetime) -> Section | None:
    items = await session.stream_scalars(
        select(MarketItem)
        .where(
            MarketItem.stack_size > 1,
            MarketItem.vendor_buy == 0,
            MarketItem.sale_price >= MOVER_MIN_PRICE,
            MarketItem.sold_per_day >= MOVER_MIN_SOLD,
        )
        .order_by(MarketItem.house_id, MarketItem.item_id)
        .execution_options(yield_per=200)
    )
    movers: list[tuple[float, Line]] = []
    cutoff = end.date()
    async for item in items:
        prices = _weekly_lows(item.days, cutoff)
        if not prices or min(prices) < MOVER_MIN_PRICE:
            continue
        old, new = prices
        # Require actual sales in the same price range as both weeks of listings.
        if not max(prices) / 2 <= item.sale_price <= min(prices) * 2:
            continue
        change = abs(new - old) / old * 100
        if change < MOVER_MIN_CHANGE or (len(movers) == MARKET_LIMIT and change <= movers[-1][0]):
            continue
        direction = "up" if new > old else "down"
        line = Line(
            text=f"{item.name} {direction} {change:.0f}% · Median daily low: {_gold(old)} to {_gold(new)} "
            f"week over week · House #{item.house_id}",
            url=f"/items/detail/?id={item.item_id}&house={item.house_id}",
        )
        movers.append((change, line))
        movers.sort(key=lambda row: row[0], reverse=True)
        del movers[MARKET_LIMIT:]
    if not movers:
        return None
    return Section(title="Berkshire Market", lines=[line for _, line in movers])


async def _coming_up(session: AsyncSession, end: datetime) -> Section:
    next_end = end + timedelta(days=7)
    events = (
        (
            await session.execute(
                select(GuildEvent)
                .where(
                    GuildEvent.starts_at >= end,
                    GuildEvent.starts_at < next_end,
                    GuildEvent.status == "scheduled",
                )
                .order_by(GuildEvent.starts_at)
                .limit(SECTION_LINE_LIMIT - 1)
            )
        )
        .scalars()
        .all()
    )
    lines = [
        Line(
            text=f"{event.title} on {event.starts_at.astimezone(ZoneInfo('America/Chicago')):%A %H:%M %Z}",
            url=f"/events/detail/?id={event.id}",
        )
        for event in events
    ]
    lines.append(Line(text="Full calendar and sign-ups", url="/events/"))
    return Section(title="Coming Up", lines=lines[:SECTION_LINE_LIMIT])


async def stories(session: AsyncSession, start: datetime, end: datetime, guild_id: int) -> list[Section]:
    """Real guild highlights for ``[start, end)``: milestones, roster, raids, loot, market, and what's next."""
    kills, prior, wipe = await raid_results(session, start, end, guild_id)
    results = [
        await _milestones(session, start, end),
        await _roster(session, start, end),
        await _raid_nights(session, start, end),
        _boss_kills(kills, prior),
        _closest_wipe(wipe),
        await _standout_loot(session, start, end),
        await _market_movement(session, end),
    ]
    sections = [section for section in results if section is not None]
    sections.append(await _coming_up(session, end))
    return sections
