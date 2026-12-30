"""SideQuest parses: one best per character per talent tree, never an external or realm rank."""

from __future__ import annotations

import asyncio
import gzip
from bisect import bisect_left, bisect_right
from collections import Counter, OrderedDict, defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING

from litestar.exceptions import HTTPException
from pydantic import BaseModel
from sqlalchemy import select, tuple_

from sidequest_api.domain.pulls.rotation_sim import SPEC_ID_TO_CLASS
from sidequest_api.domain.talents.services import talent_node_trees
from sidequest_common.models import Pull
from sidequest_common.schemas import PullUnit, PullUnitTotals, WowClass
from sidequest_common.schemas.pulls import PersonalRecord

if TYPE_CHECKING:
    from collections.abc import Sequence
    from uuid import UUID

    from sqlalchemy import ColumnElement
    from sqlalchemy.ext.asyncio import AsyncSession
    from wow import AsyncClient

    from sidequest_common.schemas import PullSummary

MIN_PEERS = 5
_CACHE_SIZE = 256
_REVIVE_AFTER_MS = 1500
"""Seen this long after dying means brought back, like the pull page's rule."""


class ProgressPoint(BaseModel):
    """Throughput for a single successful attempt."""

    started_at: datetime
    value: float


class ParseMetric(BaseModel):
    """Current kill vs personal history and the comparison group's best results."""

    percentile: int | None
    samples: int
    best: float
    previous_best: float | None
    record: bool
    history: list[ProgressPoint]


class ParsePlayer(BaseModel):
    """An owner and all their summons, at the time of the encounter."""

    unit: int
    name: str
    character_class: str | None
    spec: str | None
    dps: float
    hps: float
    damage: ParseMetric | None
    healing: ParseMetric | None


class ParseBoard(BaseModel):
    """Either the participants on one pull or the best results across comparable kills."""

    pug: bool
    kills: int
    players: list[ParsePlayer]


class _Projection(BaseModel):
    # Skip validation and allocation of unrelated tracks, casts, etc. on historical reads.
    units: list[PullUnit] = []
    totals: list[PullUnitTotals] = []


@dataclass(slots=True)
class _Score:
    unit: int
    guid: str
    name: str
    klass: str | None
    talents: list[tuple[int, int, int]] | None
    dps: float
    hps: float


type _Boss = tuple[int, int, int]
type _Identity = tuple[str, str | None, str | None]


@dataclass(slots=True)
class _Fight:
    id: UUID
    boss: _Boss
    time: datetime
    scores: list[_Score]


# Cache only the compact projection. A richer re-upload changes updated_at, invalidating its old result.
_cache: OrderedDict[tuple[UUID, datetime], list[_Score]] = OrderedDict()


def unit_owner(units: list[PullUnit], index: int) -> int | None:
    """The player a unit belongs to, through any chain of summons. Never credits a broken link or a cycle."""
    for _ in units:
        if not 0 <= index < len(units):
            break
        actor = units[index]
        if actor.owner is None:
            if actor.kind == "player" and actor.guid and not actor.guid.startswith(("Pet-", "Creature-", "Vehicle-")):
                return index
            break
        index = actor.owner
    return None


def _alive_ms(summary: PullSummary, unit: int) -> int:
    """How much of the fight a player was on their feet. A battle res starts the clock again."""
    fight = summary.encounter.fight_ms
    deaths = sorted(min(death.t, fight) for death in summary.deaths if death.unit == unit)
    if not deaths:
        return fight
    seen = sorted(
        [int(row[0]) for row in summary.tracks.units.get(str(unit), ()) if row[3] > 0]
        + [cast.t for cast in summary.player_casts or () if cast.unit == unit]
    )
    alive, since = 0, 0
    for died in deaths:
        if died < since:
            continue
        alive += died - since
        after = bisect_left(seen, died + _REVIVE_AFTER_MS + 1)
        if after == len(seen):
            return alive
        since = min(seen[after], fight)
    return alive + fight - since


def performances(summary: PullSummary) -> dict[str, tuple[int | None, int | None, int]]:
    """Every player's damage and healing, summons included, and milliseconds alive, by GUID."""
    totals: dict[int, tuple[int, int]] = {}
    for row in summary.totals:
        owner = unit_owner(summary.units, row.unit)
        if owner is not None:
            damage, healing = totals.get(owner, (0, 0))
            totals[owner] = damage + row.damage_done, healing + row.healing_done
    played: dict[str, tuple[int | None, int | None, int]] = {}
    for index, unit in enumerate(summary.units):
        if unit.kind == "player":
            damage, healing = totals.get(index, (0, 0)) if summary.totals else (None, None)
            played[unit.guid] = damage, healing, _alive_ms(summary, index)
    return played


def _scores(payload: bytes, duration: int) -> list[_Score]:
    if duration <= 0:
        return []
    data = _Projection.model_validate_json(gzip.decompress(payload))
    totals: dict[int, tuple[int, int]] = {}
    for row in data.totals:
        owner = unit_owner(data.units, row.unit)
        if owner is None or (owner != row.unit and not row.damage_done and not row.healing_done):
            continue
        damage, healing = totals.get(owner, (0, 0))
        totals[owner] = damage + row.damage_done, healing + row.healing_done
    players = []
    seen: set[str] = set()
    for i, (damage, healing) in totals.items():
        player = data.units[i]
        if player.guid in seen:
            continue
        seen.add(player.guid)
        klass = SPEC_ID_TO_CLASS.get(player.spec_id or 0)
        players.append(
            _Score(
                i, player.guid, player.name, klass, player.talents, damage * 1000 / duration, healing * 1000 / duration
            )
        )
    return players


def _boss(pull: Pull) -> _Boss:
    return pull.encounter_id, pull.difficulty_id, pull.group_size


async def _kills(
    session: AsyncSession, scope: ColumnElement[bool], bosses: set[_Boss], through: datetime | None
) -> list[_Fight]:
    stmt = select(
        Pull.id, Pull.updated_at, Pull.started_at, Pull.encounter_id, Pull.difficulty_id, Pull.group_size
    ).where(
        scope,
        Pull.success.is_(True),
        Pull.fight_ms > 0,
        tuple_(Pull.encounter_id, Pull.difficulty_id, Pull.group_size).in_(bosses),
    )
    if through is not None:
        stmt = stmt.where(Pull.started_at <= through)
    rows = (await session.execute(stmt.order_by(Pull.started_at, Pull.id))).all()
    scores = {}
    missing = {}
    for row in rows:
        key = (row.id, row.updated_at)
        if key in _cache:
            scores[row.id] = _cache[key]
            _cache.move_to_end(key)
        else:
            missing[row.id] = key
    if missing:
        blobs = (
            select(Pull.id, Pull.payload_gz, Pull.fight_ms)
            .where(scope, Pull.id.in_(missing))
            .execution_options(yield_per=8)
        )
        async for uid, payload, duration in await session.stream(blobs):
            scores[uid] = _cache[missing[uid]] = await asyncio.to_thread(_scores, payload, duration)
            if len(_cache) > _CACHE_SIZE:
                _cache.popitem(last=False)
    return [
        _Fight(r.id, (r.encounter_id, r.difficulty_id, r.group_size), r.started_at, scores[r.id])
        for r in rows
        if r.id in scores
    ]


async def _trees(fights: Sequence[_Fight], client: AsyncClient | None) -> dict[str, dict[int, str]]:
    if not client:
        return {}
    classes = {p.klass for f in fights for p in f.scores if p.klass and p.talents}

    async def load(klass: str) -> dict[int, str]:
        try:
            async with asyncio.timeout(5):
                return await talent_node_trees(WowClass(klass), client)
        except HTTPException, TimeoutError:
            # A missing Battle.net tree must not prevent the rest of the raid from getting a report.
            return {}

    return dict(zip(classes, await asyncio.gather(*(load(cls) for cls in classes)), strict=True))


def _identity(score: _Score, trees: dict[str, dict[int, str]]) -> _Identity:
    nodes = trees.get(score.klass or "", {})
    points: Counter[str] = Counter()
    for node, _, rank in score.talents or ():
        if node not in nodes:
            return score.guid, score.klass, None
        points[nodes[node]] += rank
    top = points.most_common(2)
    spec = top[0][0] if top and (len(top) == 1 or top[0][1] > top[1][1]) else None
    return score.guid, score.klass, spec


def _metric(history: list[ProgressPoint], pool: list[float], *, leaderboard: bool) -> ParseMetric | None:
    if not history:
        return None
    best = max(point.value for point in history)
    value = best if leaderboard else history[-1].value
    previous = max((p.value for p in history[:-1]), default=None)
    percentile = None
    if value and len(pool) >= MIN_PEERS:
        # Compare against *other* players' bests. Half credit for ties, excluding our own entry.
        below = bisect_left(pool, value)
        tied = bisect_right(pool, value) - below - int(value == best)
        percentile = round(100 * (below + tied / 2) / (len(pool) - 1))
    return ParseMetric(
        percentile=percentile,
        samples=len(pool),
        best=best,
        previous_best=previous,
        record=not leaderboard and previous is not None and value > previous,
        history=history,
    )


async def board(
    session: AsyncSession, pull: Pull, scope: ColumnElement[bool], client: AsyncClient | None, *, leaderboard: bool
) -> ParseBoard:
    """Compute as-of-pull parses, or the all-time bests for a member's selected encounter."""
    fights = await _kills(session, scope, {_boss(pull)}, None if leaderboard else pull.started_at)
    kills = len(fights)
    ranked = leaderboard or (pull.success and pull.fight_ms > 0)
    if not ranked:
        fights.append(_Fight(pull.id, _boss(pull), pull.started_at, _scores(pull.payload_gz, pull.fight_ms)))
    trees = await _trees(fights, client)
    players: dict[_Identity, _Score] = {}
    histories: dict[tuple[_Identity, str], list[ProgressPoint]] = defaultdict(list)
    for fight in fights:
        for score in fight.scores:
            key = _identity(score, trees)
            if leaderboard or fight.id == pull.id:
                players[key] = score
            if ranked:
                histories[key, "dps"].append(ProgressPoint(started_at=fight.time, value=score.dps))
                histories[key, "hps"].append(ProgressPoint(started_at=fight.time, value=score.hps))
    pools: dict[tuple[str, str, str], list[float]] = defaultdict(list)
    for ((_, klass, spec), metric), history in histories.items():
        if klass and spec and (best := max(p.value for p in history)) > 0:
            pools[klass, spec, metric].append(best)
    for pool in pools.values():
        pool.sort()
    result = []
    for identity, score in players.items():
        _, klass, spec = identity
        damage, healing = (
            _metric(histories[identity, stat], pools.get((klass or "", spec or "", stat), []), leaderboard=leaderboard)
            for stat in ("dps", "hps")
        )
        result.append(
            ParsePlayer(
                unit=score.unit,
                name=score.name,
                character_class=klass,
                spec=spec,
                dps=damage.best if leaderboard and damage else score.dps,
                hps=healing.best if leaderboard and healing else score.hps,
                damage=damage,
                healing=healing,
            )
        )
    return ParseBoard(pug=pull.pug, kills=kills, players=result)


async def night_records(
    session: AsyncSession, attempts: Sequence[Pull], scope: ColumnElement[bool], client: AsyncClient | None
) -> dict[UUID, list[PersonalRecord]]:
    """Compare each kill to strictly earlier results, even when importing an older night."""
    targets = {p.id for p in attempts if p.success}
    if not targets:
        return {}
    kills = await _kills(session, scope, {_boss(p) for p in attempts if p.success}, attempts[-1].started_at)
    trees = await _trees(kills, client)
    records: dict[UUID, list[PersonalRecord]] = defaultdict(list)
    bests: dict[tuple[_Boss, _Identity, str], float] = {}
    for fight in kills:
        for score in fight.scores:
            identity = _identity(score, trees)
            for metric, value in (("DPS", score.dps), ("HPS", score.hps)):
                key = fight.boss, identity, metric
                prior = bests.get(key)
                if prior is None or value > prior:
                    bests[key] = value
                    if fight.id in targets and prior is not None:
                        records[fight.id].append(
                            PersonalRecord(name=score.name, metric=metric, value=value, previous_best=prior)
                        )
    return records
