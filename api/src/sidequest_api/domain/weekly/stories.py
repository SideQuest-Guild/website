"""The Herald's real-highlights collector: short, public-safe ``Section``/``Line`` digests built straight from SQL.

Each ``_*`` helper looks at one slice of guild activity in ``[start, end)`` and returns a ``Section`` with 2-4 short
lines, or ``None`` when the week had nothing to say. Nothing here invents a fact: a section with no rows is simply
left out, except "Coming Up", which always carries at least the standing links.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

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
MOVER_MIN_PRICE = 500
"""5 silver: a copper item's swing is noise below this."""
MOVER_MIN_CHANGE = 10.0
MOVER_MIN_SOLD = 10.0
SECTION_LINE_LIMIT = 4


def _gold(copper: int) -> str:
    gold, remainder = divmod(copper, 10000)
    silver = remainder // 100
    return f"{gold}g{silver:02d}s" if gold else f"{silver}s"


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


_MIN_PRICED_DAYS = 2


def _window_change_pct(days: list, start_day: date, end_day: date) -> float | None:
    """Percent change between the first and last priced day of ``days`` inside ``[start_day, end_day)``."""
    priced = sorted(
        (parsed, market)
        for day, _low, market in days
        if market > 0 and start_day <= (parsed := date.fromisoformat(day)) < end_day
    )
    if len(priced) < _MIN_PRICED_DAYS:
        return None
    base, now = priced[0][1], priced[-1][1]
    if base <= 0:
        return None
    return (now - base) / base * 100


async def _market_movement(session: AsyncSession, start: datetime, end: datetime) -> Section | None:
    items = await session.stream_scalars(
        select(MarketItem)
        .where(MarketItem.market >= MOVER_MIN_PRICE, MarketItem.sold_per_day >= MOVER_MIN_SOLD)
        .execution_options(yield_per=200)
    )
    start_day, end_day = start.date(), end.date()
    movers: list[tuple[float, float, MarketItem]] = []
    async for item in items:
        change = _window_change_pct(item.days, start_day, end_day)
        if change is None or abs(change) < MOVER_MIN_CHANGE:
            continue
        movers.append((abs(change), change, item))
        movers.sort(key=lambda row: row[0], reverse=True)
        del movers[3:]
    if not movers:
        return None
    lines = []
    for _, change, item in movers[:3]:
        direction = "up" if change > 0 else "down"
        lines.append(
            Line(
                text=f"{item.name} {direction} {abs(change):.0f}% · House #{item.house_id} · "
                f"typical price {_gold(item.market)}",
                url=f"/items/detail/?id={item.item_id}&house={item.house_id}",
            )
        )
    return Section(title="Berkshire Market", lines=lines)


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
        await _market_movement(session, start, end),
    ]
    sections = [section for section in results if section is not None]
    sections.append(await _coming_up(session, end))
    return sections
