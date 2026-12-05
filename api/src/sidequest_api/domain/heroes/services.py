"""Hall of Heroes: a members-only leaderboard and per-member profile.

Not an ``advanced_alchemy`` repository service: it spans several tables (members, signups, events, levels,
badges, guild roles) rather than owning one, like ``GmService``. Attendance for raids/events/EP/attendance-rate is
defined once in ``sidequest_api.lib.attendance.attended_condition``; every stat here is derived from it.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from litestar.exceptions import NotFoundException
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: TC002

from sidequest_api.domain.characters.services import character_display_name
from sidequest_api.lib.attendance import attended_condition
from sidequest_api.lib.discord import avatar_url
from sidequest_common.leveling import level_progress
from sidequest_common.models import (
    BattlenetCharacter,
    EventSignup,
    GroupSession,
    GroupSessionMember,
    GuildEvent,
    GuildRole,
    LevelRole,
    Member,
    MemberActivityHour,
    MemberBadge,
    MemberLevel,
    WowCharacter,
    XPGrant,
)
from sidequest_common.schemas import (
    BADGES,
    COUNTED_GROUP_MINUTES,
    EVENT_KIND_EP,
    SEASONS,
    EarnedBadge,
    HeroActivity,
    HeroCharacter,
    HeroDay,
    HeroLeaderboard,
    HeroLevelReward,
    HeroProfile,
    HeroRecentEvent,
    HeroRow,
    HeroSeasonStats,
    HeroXPSources,
    StatsHourCell,
    WowClass,
    XPSource,
    event_ep,
)

if TYPE_CHECKING:
    from sidequest_common.schemas import Season
    from sidequest_common.settings import WebSettings

RECENT_EVENTS_LIMIT = 5
GUILD_TZ = ZoneInfo("America/Chicago")
MIN_COUNTED_PEAK_SIZE = 2
"""A group counts toward activity only once two or more members were ever present together, like group XP."""
ACTIVITY_DAYS = 30
"""Days shown on the profile's daily activity chart and used for the 30-day chat/voice ranks."""
HEATMAP_DAYS = 90

_WOW_CLASSES = tuple(cls.value for cls in WowClass)

_EP_CASE = case(*[(GuildEvent.kind == kind.value, value) for kind, value in EVENT_KIND_EP.items()], else_=0)
_EP_EXPR = func.coalesce(GuildEvent.ep_override, _EP_CASE)


def _wow_class(value: str | None) -> WowClass | None:
    """``value`` as a :class:`WowClass`, or ``None`` if it's missing or not a playable class."""
    try:
        return WowClass(value) if value else None
    except ValueError:
        return None


def _season_window(season: str, now: datetime) -> tuple[datetime | None, datetime | None, str, str]:
    """``(starts_at, ends_at, id, name)`` for a season id, ``"all"``, or ``"month"`` (the current calendar month)."""
    if season == "all":
        return None, None, "all", "All Time"
    if season == "month":
        local_now = now.astimezone(GUILD_TZ)
        month_start = datetime(local_now.year, local_now.month, 1, tzinfo=GUILD_TZ)
        return month_start.astimezone(UTC), None, "month", "This Month"
    for entry in SEASONS:
        if entry.id == season:
            return entry.starts_at, entry.ends_at, entry.id, entry.name
    msg = f"No season {season!r}"
    raise NotFoundException(msg)


def _current_season() -> Season:
    """The season with no end date: the one currently running."""
    return SEASONS[-1]


def _streaks(active_days: set[date], today: date) -> tuple[int, int]:
    """``(current, longest)`` consecutive-day streaks of ``active_days``. Current counts back from ``today``."""
    if not active_days:
        return 0, 0
    current = 0
    day = today
    while day in active_days:
        current += 1
        day -= timedelta(days=1)
    longest = 0
    run = 0
    previous: date | None = None
    for day in sorted(active_days):
        run = run + 1 if previous is not None and day == previous + timedelta(days=1) else 1
        longest = max(longest, run)
        previous = day
    return current, longest


class HeroesService:
    """Reads behind the Hall of Heroes: the leaderboard and member profiles."""

    def __init__(self, session: AsyncSession, web_settings: WebSettings) -> None:
        self._session = session
        self._web_settings = web_settings

    # --- Stat aggregation ----------------------------------------------------------------------------------

    async def _attended_stats(
        self, *, since: datetime | None, until: datetime | None, now: datetime, member_ids: list[int] | None = None
    ) -> dict[int, dict[str, int]]:
        """``{member_id: {"ep", "raids", "events"}}`` over attended sign-ups in ``[since, until)``."""
        conditions = [attended_condition(now=now)]
        if since is not None:
            conditions.append(GuildEvent.starts_at >= since)
        if until is not None:
            conditions.append(GuildEvent.starts_at < until)
        if member_ids is not None:
            conditions.append(EventSignup.member_id.in_(member_ids))
        statement = (
            select(
                EventSignup.member_id,
                func.sum(_EP_EXPR).label("ep"),
                func.sum(case((GuildEvent.kind == "raid", 1), else_=0)).label("raids"),
                func.count().label("events"),
            )
            .join(GuildEvent, EventSignup.event_id == GuildEvent.id)
            .where(*conditions)
            .group_by(EventSignup.member_id)
        )
        rows = (await self._session.execute(statement)).all()
        return {
            row.member_id: {"ep": int(row.ep or 0), "raids": int(row.raids), "events": int(row.events)} for row in rows
        }

    async def _signed_up_counts(
        self, *, since: datetime | None, until: datetime | None, now: datetime, member_ids: list[int] | None = None
    ) -> dict[int, int]:
        """Signups for completed (past, not cancelled) events in ``[since, until)``, the attendance-rate denominator."""
        conditions = [GuildEvent.starts_at < now, GuildEvent.status != "cancelled"]
        if since is not None:
            conditions.append(GuildEvent.starts_at >= since)
        if until is not None:
            conditions.append(GuildEvent.starts_at < until)
        if member_ids is not None:
            conditions.append(EventSignup.member_id.in_(member_ids))
        statement = (
            select(EventSignup.member_id, func.count())
            .join(GuildEvent, EventSignup.event_id == GuildEvent.id)
            .where(*conditions)
            .group_by(EventSignup.member_id)
        )
        return dict((await self._session.execute(statement)).tuples().all())

    async def _season_stats(
        self, *, since: datetime | None, until: datetime | None, now: datetime, member_ids: list[int] | None = None
    ) -> dict[int, HeroSeasonStats]:
        attended = await self._attended_stats(since=since, until=until, now=now, member_ids=member_ids)
        signed_up = await self._signed_up_counts(since=since, until=until, now=now, member_ids=member_ids)
        stats: dict[int, HeroSeasonStats] = {}
        for member_id in set(attended) | set(signed_up):
            row = attended.get(member_id, {"ep": 0, "raids": 0, "events": 0})
            denom = signed_up.get(member_id, 0)
            rate = row["events"] / denom if denom > 0 else 0.0
            stats[member_id] = HeroSeasonStats(
                ep=row["ep"], raids_attended=row["raids"], events_attended=row["events"], attendance_rate=rate
            )
        return stats

    # --- Class ------------------------------------------------------------------------------------------------

    async def _signup_classes(self, member_ids: list[int] | None = None) -> dict[int, str]:
        """The class of each member's most recent signup that named one, newest event first."""
        statement = (
            select(EventSignup.member_id, EventSignup.wow_class)
            .join(GuildEvent, EventSignup.event_id == GuildEvent.id)
            .where(EventSignup.wow_class.is_not(None))
            .order_by(GuildEvent.starts_at.desc())
        )
        if member_ids is not None:
            statement = statement.where(EventSignup.member_id.in_(member_ids))
        classes: dict[int, str] = {}
        for member_id, wow_class in (await self._session.execute(statement)).tuples().all():
            if wow_class is not None:
                classes.setdefault(member_id, wow_class)
        return classes

    async def _discord_role_classes(self, members: list[Member]) -> dict[int, str]:
        """Fallback class from a Discord role literally named after a class, for members with no signup class."""
        role_rows = (
            await self._session.execute(
                select(GuildRole.role_id, GuildRole.name).where(GuildRole.guild_id == self._web_settings.GUILD_ID)
            )
        ).all()
        role_id_by_class: dict[str, int] = {}
        for role_id, name in role_rows:
            lowered = name.strip().lower()
            if lowered in _WOW_CLASSES and lowered not in role_id_by_class:
                role_id_by_class[lowered] = role_id
        classes: dict[int, str] = {}
        for member in members:
            member_role_ids = set(member.roles)
            for wow_class in _WOW_CLASSES:
                role_id = role_id_by_class.get(wow_class)
                if role_id is not None and role_id in member_role_ids:
                    classes[member.id] = wow_class
                    break
        return classes

    async def _classes_for(self, members: list[Member]) -> dict[int, str | None]:
        member_ids = [member.id for member in members]
        signup_classes = await self._signup_classes(member_ids)
        missing = [member for member in members if member.id not in signup_classes]
        role_classes = await self._discord_role_classes(missing) if missing else {}
        return {member.id: signup_classes.get(member.id) or role_classes.get(member.id) for member in members}

    # --- Characters ----------------------------------------------------------------------------------------

    async def _characters_by_member(self, member_ids: list[int]) -> dict[int, list[HeroCharacter]]:
        """Each member's linked characters, main first, then highest level, then name.

        The main is the one the member marked; if none is marked, their highest-level character stands in.
        """
        if not member_ids:
            return {}
        statement = (
            select(WowCharacter, BattlenetCharacter)
            .outerjoin(BattlenetCharacter, BattlenetCharacter.slug == WowCharacter.slug)
            .where(WowCharacter.member_id.in_(member_ids))
        )
        grouped: dict[int, list[tuple[WowCharacter, BattlenetCharacter | None]]] = {}
        for character, battlenet in (await self._session.execute(statement)).tuples().all():
            if character.member_id is not None:
                grouped.setdefault(character.member_id, []).append((character, battlenet))
        result: dict[int, list[HeroCharacter]] = {}
        for member_id, pairs in grouped.items():
            by_level = sorted(
                pairs,
                key=lambda pair: (
                    -(pair[1].level if pair[1] is not None else 0),
                    character_display_name(pair[0]).casefold(),
                ),
            )
            main = next((pair for pair in by_level if pair[0].is_main), by_level[0])
            ordered = [main, *(pair for pair in by_level if pair is not main)]
            result[member_id] = [
                HeroCharacter(
                    name=character_display_name(character),
                    slug=character.slug,
                    wow_class=_wow_class(battlenet.wow_class if battlenet is not None else None)
                    or _wow_class(character.wow_class),
                    race=battlenet.race if battlenet is not None else None,
                    spec=battlenet.spec if battlenet is not None else None,
                    level=battlenet.level if battlenet is not None else None,
                    item_level=battlenet.item_level if battlenet is not None else None,
                    is_main=index == 0,
                )
                for index, (character, battlenet) in enumerate(ordered)
            ]
        return result

    # --- Badges -------------------------------------------------------------------------------------------

    async def _badges_for(self, member_id: int) -> list[EarnedBadge]:
        statement = select(MemberBadge).where(MemberBadge.member_id == member_id).order_by(MemberBadge.earned_at.desc())
        rows = (await self._session.execute(statement)).scalars().all()
        badges: list[EarnedBadge] = []
        for row in rows:
            definition = BADGES.get(row.badge_id)
            if definition is None:
                continue
            badges.append(
                EarnedBadge(
                    id=definition.id,
                    name=definition.name,
                    description=definition.description,
                    icon=definition.icon,
                    earned_at=row.earned_at,
                )
            )
        return badges

    async def _badge_ids_by_member(self, member_ids: list[int]) -> dict[int, list[str]]:
        if not member_ids:
            return {}
        statement = select(MemberBadge.member_id, MemberBadge.badge_id).where(MemberBadge.member_id.in_(member_ids))
        badge_ids: dict[int, list[str]] = {}
        for member_id, badge_id in (await self._session.execute(statement)).tuples().all():
            badge_ids.setdefault(member_id, []).append(badge_id)
        return badge_ids

    # --- Chat level -----------------------------------------------------------------------------------------

    async def _levels_by_member(self, members: list[Member]) -> dict[int, MemberLevel]:
        discord_ids = [member.discord_id for member in members]
        if not discord_ids:
            return {}
        statement = select(MemberLevel).where(
            MemberLevel.guild_id == self._web_settings.GUILD_ID, MemberLevel.user_id.in_(discord_ids)
        )
        rows = (await self._session.execute(statement)).scalars().all()
        by_discord = {level.user_id: level for level in rows}
        return {member.id: by_discord[member.discord_id] for member in members if member.discord_id in by_discord}

    # --- Public reads -----------------------------------------------------------------------------------------

    async def get_leaderboard(self, season: str, *, now: datetime | None = None) -> HeroLeaderboard:
        """Everyone on the roster, holding a badge or with EP in the season (an id, ``"all"``, or ``"month"``).

        Highest EP first, then raids, then name. Only members with EP this season get a ``rank``.
        """
        reference = now or datetime.now(UTC)
        since, until, season_id, season_name = _season_window(season, reference)
        stats = await self._season_stats(since=since, until=until, now=reference)
        listed = select(Member).where(
            or_(
                Member.id.in_([member_id for member_id, stat in stats.items() if stat.ep > 0]),
                and_(Member.is_guild_member.is_(True), Member.roster_confirmed_at.is_not(None)),
                Member.id.in_(select(MemberBadge.member_id)),
            )
        )
        members = list((await self._session.execute(listed)).scalars())
        if not members:
            return HeroLeaderboard(season_id=season_id, season_name=season_name, rows=[])
        member_ids = [member.id for member in members]
        members_by_id = {member.id: member for member in members}
        classes = await self._classes_for(members)
        levels = await self._levels_by_member(members)
        badge_ids = await self._badge_ids_by_member(member_ids)
        characters = await self._characters_by_member(member_ids)
        zero_stats = HeroSeasonStats(ep=0, raids_attended=0, events_attended=0, attendance_rate=0.0)
        ordered = sorted(
            member_ids,
            key=lambda mid: (
                -stats.get(mid, zero_stats).ep,
                -stats.get(mid, zero_stats).raids_attended,
                members_by_id[mid].display_name.casefold(),
                mid,
            ),
        )
        rows = []
        for position, member_id in enumerate(ordered, start=1):
            member = members_by_id[member_id]
            stat = stats.get(member_id, zero_stats)
            level = levels.get(member_id)
            main = next(iter(characters.get(member_id, [])), None)
            rows.append(
                HeroRow(
                    rank=position if stat.ep > 0 else None,
                    member_id=member_id,
                    discord_id=str(member.discord_id),
                    display_name=member.display_name,
                    avatar_url=avatar_url(member.discord_id, member.avatar_hash),
                    wow_class=main.wow_class if main is not None and main.wow_class else classes.get(member_id),
                    chat_level=level.level if level else 0,
                    ep=stat.ep,
                    raids_attended=stat.raids_attended,
                    events_attended=stat.events_attended,
                    badge_ids=sorted(badge_ids.get(member_id, [])),
                    main=main,
                )
            )
        return HeroLeaderboard(season_id=season_id, season_name=season_name, rows=rows)

    async def get_profile(self, member_id: int, *, now: datetime | None = None) -> HeroProfile:
        """A member's full profile: per-season and all-time stats, rank, chat level, recent events, badges."""
        member = await self._session.get(Member, member_id)
        if member is None:
            msg = f"No member {member_id}"
            raise NotFoundException(msg)
        reference = now or datetime.now(UTC)

        seasons: dict[str, HeroSeasonStats] = {}
        rank: int | None = None
        zero_stats = HeroSeasonStats(ep=0, raids_attended=0, events_attended=0, attendance_rate=0.0)
        for entry in SEASONS:
            stats = await self._season_stats(since=entry.starts_at, until=entry.ends_at, now=reference)
            seasons[entry.id] = stats.get(member_id, zero_stats)

        current = _current_season()
        leaderboard = await self.get_leaderboard(current.id, now=reference)
        for row in leaderboard.rows:
            if row.member_id == member_id:
                rank = row.rank
                break

        all_time_stats = await self._season_stats(since=None, until=None, now=reference)
        all_time = all_time_stats.get(member_id, zero_stats)

        classes = await self._classes_for([member])
        member_characters = (await self._characters_by_member([member_id])).get(member_id, [])
        main_class = member_characters[0].wow_class if member_characters else None
        levels = await self._levels_by_member([member])
        level = levels.get(member_id)
        progress = level_progress(level.xp) if level else level_progress(0)

        first_event_row = (
            await self._session.execute(
                select(func.min(GuildEvent.starts_at))
                .join(EventSignup, EventSignup.event_id == GuildEvent.id)
                .where(EventSignup.member_id == member_id, attended_condition(now=reference))
            )
        ).scalar_one_or_none()
        first_event_date = first_event_row.astimezone(GUILD_TZ).date() if first_event_row is not None else None

        recent_rows = (
            (
                await self._session.execute(
                    select(GuildEvent)
                    .join(EventSignup, EventSignup.event_id == GuildEvent.id)
                    .where(EventSignup.member_id == member_id, attended_condition(now=reference))
                    .order_by(GuildEvent.starts_at.desc())
                    .limit(RECENT_EVENTS_LIMIT)
                )
            )
            .scalars()
            .all()
        )
        recent_events = [
            HeroRecentEvent(
                id=event.id,
                kind=event.kind,
                title=event.title,
                starts_at=event.starts_at,
                ep=event_ep(event.kind, event.ep_override),
            )
            for event in recent_rows
        ]

        badges = await self._badges_for(member_id)

        return HeroProfile(
            member_id=member.id,
            discord_id=str(member.discord_id),
            display_name=member.display_name,
            avatar_url=avatar_url(member.discord_id, member.avatar_hash),
            wow_class=main_class or classes.get(member_id),
            rank=rank,
            chat_level=level.level if level else 0,
            chat_xp=level.xp if level else 0,
            chat_xp_into_level=progress.xp_into_level,
            chat_xp_for_next_level=progress.xp_for_next_level,
            seasons=seasons,
            all_time=all_time,
            first_event_date=first_event_date,
            recent_events=recent_events,
            badges=badges,
            characters=member_characters,
        )

    async def get_activity(  # noqa: PLR0915 - one cohesive stats assembly, splitting hides the shared row/reference state
        self, member_id: int, *, now: datetime | None = None
    ) -> HeroActivity:
        """MEE6-style stats for a member's Hall of Heroes profile: level/XP, ranks, streaks, charts."""
        member = await self._session.get(Member, member_id)
        if member is None:
            msg = f"No member {member_id}"
            raise NotFoundException(msg)
        reference = now or datetime.now(UTC)
        guild_id = self._web_settings.GUILD_ID
        discord_id = member.discord_id

        level = (
            await self._session.execute(
                select(MemberLevel).where(MemberLevel.guild_id == guild_id, MemberLevel.user_id == discord_id)
            )
        ).scalar_one_or_none()
        xp = level.xp if level else 0
        progress = level_progress(xp)

        xp_rank = None
        if xp > 0:
            higher = (
                await self._session.execute(
                    select(func.count())
                    .select_from(MemberLevel)
                    .where(MemberLevel.guild_id == guild_id, MemberLevel.xp > xp)
                )
            ).scalar_one()
            xp_rank = higher + 1
        ranked_members = (
            await self._session.execute(
                select(func.count())
                .select_from(MemberLevel)
                .where(MemberLevel.guild_id == guild_id, MemberLevel.xp > 0)
            )
        ).scalar_one()

        next_reward = None
        reward_row = (
            await self._session.execute(
                select(LevelRole)
                .where(LevelRole.guild_id == guild_id, LevelRole.level > progress.level)
                .order_by(LevelRole.level.asc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if reward_row is not None:
            role = (
                await self._session.execute(
                    select(GuildRole).where(GuildRole.guild_id == guild_id, GuildRole.role_id == reward_row.role_id)
                )
            ).scalar_one_or_none()
            role_name = role.name if role is not None else f"Role {reward_row.role_id}"
            next_reward = HeroLevelReward(level=reward_row.level, role_name=role_name)

        activity_rows = (
            (
                await self._session.execute(
                    select(MemberActivityHour).where(
                        MemberActivityHour.guild_id == guild_id, MemberActivityHour.user_id == discord_id
                    )
                )
            )
            .scalars()
            .all()
        )
        voice_minutes = sum(row.voice_minutes for row in activity_rows)
        chat_xp_total = sum(row.chat_xp for row in activity_rows)
        voice_xp_total = sum(row.voice_xp for row in activity_rows)

        cutoff_30d = reference - timedelta(days=ACTIVITY_DAYS)
        messages_30d = sum(row.messages for row in activity_rows if row.hour_start >= cutoff_30d)
        voice_minutes_30d = sum(row.voice_minutes for row in activity_rows if row.hour_start >= cutoff_30d)
        chat_rank_30d = await self._rank_among_30d(guild_id, cutoff_30d, discord_id, by="messages")
        voice_rank_30d = await self._rank_among_30d(guild_id, cutoff_30d, discord_id, by="voice_minutes")

        active_days = {
            row.hour_start.astimezone(GUILD_TZ).date()
            for row in activity_rows
            if row.messages > 0 or row.voice_minutes > 0
        }
        current_streak, longest_streak = _streaks(active_days, reference.astimezone(GUILD_TZ).date())

        events_attended = (
            await self._session.execute(
                select(func.count())
                .select_from(EventSignup)
                .join(GuildEvent, GuildEvent.id == EventSignup.event_id)
                .where(EventSignup.member_id == member_id, attended_condition(now=reference))
            )
        ).scalar_one()
        groups_joined = (
            await self._session.execute(
                select(func.count())
                .select_from(GroupSessionMember)
                .join(GroupSession, GroupSession.id == GroupSessionMember.session_id)
                .where(
                    GroupSessionMember.discord_id == discord_id,
                    GroupSession.ended_at.is_not(None),
                    GroupSession.peak_size >= MIN_COUNTED_PEAK_SIZE,
                    GroupSession.grouped_minutes >= COUNTED_GROUP_MINUTES,
                    GroupSessionMember.minutes >= COUNTED_GROUP_MINUTES,
                )
            )
        ).scalar_one()

        grant_rows = (
            await self._session.execute(
                select(XPGrant.source, func.sum(XPGrant.amount))
                .where(XPGrant.guild_id == guild_id, XPGrant.user_id == discord_id)
                .group_by(XPGrant.source)
            )
        ).all()
        grant_totals = {source: int(total) for source, total in grant_rows}
        event_xp = grant_totals.get(XPSource.EVENT.value, 0)
        group_xp = grant_totals.get(XPSource.GROUP.value, 0)
        tracked = chat_xp_total + voice_xp_total + event_xp + group_xp
        xp_sources = HeroXPSources(
            chat=chat_xp_total, voice=voice_xp_total, events=event_xp, groups=group_xp, earlier=max(0, xp - tracked)
        )

        days: list[HeroDay] = []
        today = reference.astimezone(GUILD_TZ).date()
        daily: dict[object, dict[str, int]] = {}
        for row in activity_rows:
            local_date = row.hour_start.astimezone(GUILD_TZ).date()
            if local_date < today - timedelta(days=ACTIVITY_DAYS - 1):
                continue
            entry = daily.setdefault(local_date, {"messages": 0, "voice_minutes": 0})
            entry["messages"] += row.messages
            entry["voice_minutes"] += row.voice_minutes
        for offset in range(ACTIVITY_DAYS - 1, -1, -1):
            day = today - timedelta(days=offset)
            entry = daily.get(day, {"messages": 0, "voice_minutes": 0})
            days.append(HeroDay(day=day, messages=entry["messages"], voice_minutes=entry["voice_minutes"]))

        heatmap_cutoff = today - timedelta(days=HEATMAP_DAYS - 1)
        hour_counts: dict[tuple[int, int], dict[str, int]] = {}
        for row in activity_rows:
            local = row.hour_start.astimezone(GUILD_TZ)
            if local.date() < heatmap_cutoff:
                continue
            key = (local.weekday(), local.hour)
            entry = hour_counts.setdefault(key, {"messages": 0, "voice_minutes": 0})
            entry["messages"] += row.messages
            entry["voice_minutes"] += row.voice_minutes
        heatmap = sorted(
            (
                StatsHourCell(weekday=w, hour=h, messages=v["messages"], voice_minutes=v["voice_minutes"])
                for (w, h), v in hour_counts.items()
                if v["messages"] or v["voice_minutes"]
            ),
            key=lambda cell: (cell.weekday, cell.hour),
        )

        tracking_since = (
            await self._session.execute(
                select(func.min(MemberActivityHour.hour_start)).where(MemberActivityHour.guild_id == guild_id)
            )
        ).scalar_one_or_none()

        return HeroActivity(
            member_id=member_id,
            level=progress.level,
            xp=xp,
            xp_into_level=progress.xp_into_level,
            xp_for_next_level=progress.xp_for_next_level,
            xp_rank=xp_rank,
            ranked_members=ranked_members,
            next_reward=next_reward,
            message_count=level.message_count if level else 0,
            voice_minutes=voice_minutes,
            events_attended=events_attended,
            groups_joined=groups_joined,
            messages_30d=messages_30d,
            voice_minutes_30d=voice_minutes_30d,
            chat_rank_30d=chat_rank_30d,
            voice_rank_30d=voice_rank_30d,
            current_streak_days=current_streak,
            longest_streak_days=longest_streak,
            xp_sources=xp_sources,
            days=days,
            heatmap=heatmap,
            tracking_since=tracking_since,
        )

    async def _rank_among_30d(self, guild_id: int, cutoff: datetime, discord_id: int, *, by: str) -> int | None:
        """1-based rank among guild members by ``by`` (``"messages"`` or ``"voice_minutes"``) since ``cutoff``."""
        column = MemberActivityHour.messages if by == "messages" else MemberActivityHour.voice_minutes
        stmt = (
            select(MemberActivityHour.user_id, func.sum(column))
            .where(MemberActivityHour.guild_id == guild_id, MemberActivityHour.hour_start >= cutoff)
            .group_by(MemberActivityHour.user_id)
        )
        totals = {int(user_id): int(total or 0) for user_id, total in (await self._session.execute(stmt)).all()}
        value = totals.get(discord_id, 0)
        if value <= 0:
            return None
        higher = sum(1 for other in totals.values() if other > value)
        return higher + 1
