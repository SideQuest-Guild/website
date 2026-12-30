"""Warcraft Logs percentiles for a pull and for a character, asked for once a day and kept in Postgres."""

import asyncio
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

import httpx
from advanced_alchemy.exceptions import IntegrityError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError as DatabaseIntegrityError

from sidequest_api.lib.warcraftlogs import CHARACTER_URL, Ask, Metric, WarcraftLogs
from sidequest_common.models import WclRanking
from sidequest_common.schemas.warcraftlogs import BossParse, CharacterParses, PullParse, RaidParses

if TYPE_CHECKING:
    from collections.abc import Callable

    from sqlalchemy.ext.asyncio import AsyncSession

    from sidequest_common.schemas import PullSummary

KEEP = timedelta(days=1)
KEEP_WITHOUT_KILL = timedelta(minutes=15), timedelta(hours=2)
"""How soon to look again for a kill that isn't ranked yet, while it's new enough that it still might be: the soonest
right after it, since Warcraft Logs ranks a raid within minutes of an upload, and the latest."""
NEW_KILL = timedelta(days=2)
MAX_ASKS = 40
"""Characters per request: a raid's worth, so one slow answer can't hold up more than that."""
RAIDS = {
    3002: ("Hyjal Summit", range(3337, 3350)),
    3003: ("Barrow Deeps", range(3483, 3492)),
    3001: ("Onyxia's Lair", range(251084, 251085)),
}
"""Warcraft Logs' raids and the bosses in them. The boss ids are the game's own, except Onyxia's."""
ONYXIA, WCL_ONYXIA = 1084, 251084
SAME_KILL_MS = 1000
SAME_KILL_WINDOW = timedelta(minutes=30)
"""Uploaders' clocks differ by minutes, but the game writes the same fight length into everyone's log."""
HEALER_SPECS = {"Discipline", "Holy", "Restoration"}

_lock = asyncio.Lock()


def _scope(ask: Ask) -> str:
    return f"{ask.kind}:{ask.id}:{ask.metric}"


async def rankings(
    session: AsyncSession,
    wcl: WarcraftLogs,
    asks: list[Ask],
    outdated: Callable[[dict[str, Any] | None, datetime], bool] = lambda _, asked_at: (
        asked_at < datetime.now(UTC) - KEEP
    ),
) -> tuple[dict[Ask, dict[str, Any] | None], bool]:
    """Warcraft Logs' answers, and whether they are all current.

    An answer that is too old is used anyway when Warcraft Logs can't give a newer one. One that was never given is
    left out.
    """
    # One at a time: two people opening the same report would otherwise both pay for it.
    async with _lock:
        now = datetime.now(UTC)
        wanted = {(ask.slug, _scope(ask)): ask for ask in asks}
        found = await session.scalars(select(WclRanking).where(WclRanking.slug.in_({ask.slug for ask in asks})))
        rows = {(row.slug, row.scope): row for row in found if (row.slug, row.scope) in wanted}
        answers = {wanted[key]: row.answer for key, row in rows.items()}
        stale = [
            ask for key, ask in wanted.items() if key not in rows or outdated(rows[key].answer, rows[key].asked_at)
        ]
        complete = True
        for start in range(0, len(stale), MAX_ASKS):
            try:
                fresh = await wcl.rankings(stale[start : start + MAX_ASKS])
            except httpx.HTTPError, ValueError, KeyError:
                return answers, False
            complete = complete and len(fresh) == len(stale[start : start + MAX_ASKS])
            for ask, answer in fresh.items():
                answers[ask] = answer
                key = (ask.slug, _scope(ask))
                if key not in rows:
                    rows[key] = WclRanking(slug=ask.slug, scope=key[1])
                    session.add(rows[key])
                rows[key].answer, rows[key].asked_at = answer, now
            try:
                await session.commit()
            except IntegrityError, DatabaseIntegrityError:
                await session.rollback()  # another server stored the same answers first
                return answers, complete
        return answers, complete


def _boss_of(encounter_id: int) -> int | None:
    """Warcraft Logs' id for one of our bosses, if it ranks that boss."""
    boss = WCL_ONYXIA if encounter_id == ONYXIA else encounter_id
    return boss if any(boss in bosses for _, bosses in RAIDS.values()) else None


def _bosses(answer: dict[str, Any]) -> list[BossParse]:
    return [
        BossParse(
            encounter_id=row["encounter"]["id"],
            name=row["encounter"]["name"],
            best=row["rankPercent"],
            median=row["medianPercent"],
            kills=row["totalKills"],
            amount=row["bestAmount"],
            spec=row["spec"],
        )
        for row in answer.get("rankings") or ()
        if row.get("totalKills") and row.get("rankPercent") is not None
    ]


def _this_kill(answer: dict[str, Any] | None, summary: PullSummary) -> float | None:
    """The percentile of this very kill, if anyone uploaded it."""
    for row in (answer or {}).get("ranks") or ():
        apart = datetime.fromtimestamp(row["startTime"] / 1000, UTC) - summary.started_at
        if abs(row["duration"] - summary.encounter.fight_ms) <= SAME_KILL_MS and abs(apart) <= SAME_KILL_WINDOW:
            return row["rankPercent"]
    return None


async def pull_parses(
    session: AsyncSession, wcl: WarcraftLogs, summary: PullSummary, slugs: dict[str, str]
) -> tuple[list[PullParse], bool]:
    """Everyone's percentiles on this pull's boss, by healing for those who mostly healed. ``slugs`` is by GUID."""
    boss = _boss_of(summary.encounter.id)
    if boss is None:
        return [], True
    healers = {row.unit for row in summary.totals if row.healing_done > row.damage_done}
    asks = {
        index: Ask(slugs[unit.guid], "encounter", boss, "hps" if index in healers else "dps")
        for index, unit in enumerate(summary.units)
        if unit.kind == "player" and unit.guid in slugs
    }
    now = datetime.now(UTC)
    awaited = summary.encounter.success and summary.started_at > now - NEW_KILL

    def outdated(answer: dict[str, Any] | None, asked_at: datetime) -> bool:
        keep = KEEP
        if awaited and _this_kill(answer, summary) is None:
            soonest, latest = KEEP_WITHOUT_KILL
            keep = min(max((asked_at - summary.started_at) / 3, soonest), latest)
        return asked_at < now - keep

    answers, complete = await rankings(session, wcl, list(asks.values()), outdated)
    if awaited and any(_this_kill(answer, summary) is None for answer in answers.values()):
        complete = False  # a browser that kept this for an hour would miss it
    return [
        PullParse(
            unit=index,
            slug=ask.slug,
            metric=ask.metric,
            url=CHARACTER_URL.format(id=answer["id"]),
            this_kill=_this_kill(answer, summary) if summary.encounter.success else None,
            best=max((row["rankPercent"] for row in answer.get("ranks") or ()), default=None),
            kills=answer.get("totalKills") or 0,
        )
        for index, ask in asks.items()
        if (answer := answers.get(ask)) is not None
    ], complete


async def character_parses(
    session: AsyncSession, wcl: WarcraftLogs, slug: str, spec: str | None
) -> tuple[CharacterParses, bool]:
    """A character's best on every boss they've killed, by healing for a healer's ``spec``."""
    metric: Metric = "hps" if spec in HEALER_SPECS else "dps"
    asks = {zone: Ask(slug, "zone", zone, metric) for zone in RAIDS}
    answers, complete = await rankings(session, wcl, list(asks.values()))
    raids, url = [], None
    for zone, ask in asks.items():
        answer = answers.get(ask)
        if answer is None:
            continue
        url = CHARACTER_URL.format(id=answer["id"])
        if bosses := _bosses(answer):
            raids.append(
                RaidParses(
                    name=RAIDS[zone][0],
                    metric=metric,
                    average=answer.get("bestPerformanceAverage"),
                    bosses=bosses,
                )
            )
    return CharacterParses(url=url, raids=raids), complete
