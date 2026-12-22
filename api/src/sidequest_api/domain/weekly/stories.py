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
from sidequest_api.domain.weekly.schemas import Line, Section
from sidequest_common.models import (
    CharacterMilestone,
    EventSignup,
    GuildEvent,
    LootAward,
    MarketItem,
    Member,
    Pull,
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
                .where(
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
            .where(Member.is_guild_member.is_(True), field >= start, field < end)
        )
        if total:
            lines.append(Line(text=f"{label}: {total}"))
    if not lines:
        return None
    return Section(title="Roster", lines=lines[:SECTION_LINE_LIMIT])


async def _raid_nights(session: AsyncSession, start: datetime, end: datetime) -> Section | None:
    events = (
        (
            await session.execute(
                select(GuildEvent)
                .where(
                    GuildEvent.kind == "raid",
                    GuildEvent.starts_at >= start,
                    GuildEvent.starts_at < end,
                    GuildEvent.status != "cancelled",
                    (GuildEvent.status == "completed")
                    | select(EventSignup.id)
                    .where(EventSignup.event_id == GuildEvent.id, EventSignup.attended.is_(True))
                    .exists(),
                )
                .order_by(GuildEvent.starts_at)
            )
        )
        .scalars()
        .all()
    )
    if not events:
        return None
    event_ids = [event.id for event in events]
    attended = (
        await session.execute(
            select(func.count(EventSignup.member_id.distinct()))
            .select_from(EventSignup)
            .where(EventSignup.event_id.in_(event_ids), EventSignup.attended.is_(True))
        )
    ).scalar_one()
    count = "1 raid" if len(events) == 1 else f"{len(events)} raids"
    attendance = f" · {attended} {'raider' if attended == 1 else 'raiders'}" if attended else ""
    lines = [Line(text=f"{count}{attendance}", url="/events/")]
    lines.extend(
        Line(text=f"{event.title} on {event.starts_at.astimezone(ZoneInfo('America/Chicago')):%A}")
        for event in events[: SECTION_LINE_LIMIT - 1]
    )
    return Section(title="Raid Nights", lines=lines[:SECTION_LINE_LIMIT])


async def _boss_kills(session: AsyncSession, start: datetime, end: datetime, guild_id: int) -> Section | None:
    kills = (
        await session.execute(
            select(Pull.encounter_id, Pull.encounter_name, Pull.zone)
            .where(Pull.guild_id == guild_id, Pull.success.is_(True), Pull.started_at >= start, Pull.started_at < end)
            .order_by(Pull.started_at)
        )
    ).all()
    if not kills:
        return None
    encounter_ids = {pull.encounter_id for pull in kills}
    prior_ids = set(
        (
            await session.execute(
                select(Pull.encounter_id)
                .where(
                    Pull.guild_id == guild_id,
                    Pull.success.is_(True),
                    Pull.started_at < start,
                    Pull.encounter_id.in_(encounter_ids),
                )
                .distinct()
            )
        )
        .scalars()
        .all()
    )
    firsts = sorted({pull.encounter_name for pull in kills if pull.encounter_id not in prior_ids})
    lines = []
    if firsts:
        word = "kill" if len(firsts) == 1 else "kills"
        lines.append(Line(text=f"First recorded {word}: {', '.join(firsts[:3])}", url="/pulls/"))
    seen: set[str] = set()
    for pull in kills:
        if pull.encounter_name in seen or len(lines) >= SECTION_LINE_LIMIT:
            continue
        seen.add(pull.encounter_name)
        lines.append(Line(text=f"Downed {pull.encounter_name} in {pull.zone}", url="/pulls/"))
    return Section(title="Boss Kills", lines=lines[:SECTION_LINE_LIMIT])


async def _closest_wipe(session: AsyncSession, start: datetime, end: datetime, guild_id: int) -> Section | None:
    wipe = (
        await session.execute(
            select(Pull.encounter_name, Pull.boss_hp_pct_end)
            .where(
                Pull.guild_id == guild_id,
                Pull.success.is_(False),
                Pull.started_at >= start,
                Pull.started_at < end,
                Pull.boss_hp_pct_end.is_not(None),
            )
            .order_by(Pull.boss_hp_pct_end)
            .limit(1)
        )
    ).one_or_none()
    if wipe is None or wipe.boss_hp_pct_end is None:
        return None
    return Section(
        title="Closest Wipe",
        lines=[Line(text=f"{wipe.encounter_name} had {wipe.boss_hp_pct_end:.1f}% health left", url="/pulls/")],
    )


async def _standout_loot(session: AsyncSession, start: datetime, end: datetime) -> Section | None:
    rows = (
        await session.execute(
            select(LootAward, WowCharacter.name, WowCharacter.surname)
            .outerjoin(WowCharacter, WowCharacter.id == LootAward.character_id)
            .where(LootAward.at >= start, LootAward.at < end, LootAward.voided_at.is_(None))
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
    results = [
        await _milestones(session, start, end),
        await _roster(session, start, end),
        await _raid_nights(session, start, end),
        await _boss_kills(session, start, end, guild_id),
        await _closest_wipe(session, start, end, guild_id),
        await _standout_loot(session, start, end),
        await _market_movement(session, end),
    ]
    sections = [section for section in results if section is not None]
    sections.append(await _coming_up(session, end))
    return sections
