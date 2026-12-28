"""The raid report: every fight of a pull's night in short form, so a page can add any of them together."""

from __future__ import annotations

import asyncio
import gzip
import re
from collections import OrderedDict
from datetime import datetime
from itertools import chain, pairwise
from typing import TYPE_CHECKING

from pydantic import BaseModel, Field
from sqlalchemy import select

from sidequest_api.domain.pulls.parses import unit_owner
from sidequest_api.domain.pulls.pickup import player_id
from sidequest_api.domain.pulls.rotation_sim import SPEC_ID_TO_CLASS
from sidequest_common.models import BattlenetCharacter, Pull, PullParticipant
from sidequest_common.schemas import PullDamageHits, PullDamageTaken, PullDeath, PullTimeline, PullUnit, PullUnitTotals
from sidequest_common.schemas.characters import CHARACTER_SLUG_PATTERN, character_key

if TYPE_CHECKING:
    from collections.abc import Sequence
    from uuid import UUID

    from sqlalchemy.ext.asyncio import AsyncSession

_CACHE_SIZE = 256
STEP_MS = 3000


async def character_slugs(session: AsyncSession, players: dict[str, str]) -> dict[str, str]:
    """Character page slugs by GUID, for everyone in ``players`` (GUID to name) the site can put a full name to.

    A stored character's id comes first, since a name can change. Next is the name itself, when the log gave all of it,
    then the full name any other pull has for the same id: Companion sent only first names before 0.17.1.
    """
    ids = {guid: number for guid in players if (number := player_id(guid)) is not None}
    if not ids:
        return {}
    model = BattlenetCharacter
    statement = select(model.blizzard_id, model.slug).where(model.blizzard_id.in_(set(ids.values())))
    by_id = dict((await session.execute(statement)).tuples().all())
    slugs, unknown = {}, {}
    for guid, number in ids.items():
        if number in by_id:
            slugs[guid] = by_id[number]
        elif players[guid] != guid and re.fullmatch(CHARACTER_SLUG_PATTERN, key := character_key(players[guid])):
            slugs[guid] = key
        else:
            unknown[guid] = number
    if unknown:
        seen = (
            select(PullParticipant.blizzard_id, PullParticipant.character_slug)
            .where(PullParticipant.blizzard_id.in_(set(unknown.values())), PullParticipant.character_slug.is_not(None))
            .order_by(PullParticipant.created_at)
        )
        latest = dict((await session.execute(seen)).tuples().all())
        slugs |= {guid: latest[number] for guid, number in unknown.items() if number in latest}
    return slugs


class _Actor(BaseModel):
    guid: str | None = Field(exclude=True)
    full_name: str | None = Field(exclude=True)
    character_slug: str | None = None
    character_class: str | None


class ReportPlayer(_Actor):
    """One player and everything they summoned, in one fight."""

    name: str | None = Field(description="Null for summons nobody is recorded as owning.")
    damage: int
    healing: int


class ReportAbility(BaseModel):
    """One ability's damage to the whole group in one fight."""

    spell_id: int
    spell: str
    hits: int
    amount: int


class ReportDeath(_Actor):
    """One death."""

    name: str
    t: int = Field(description="Milliseconds into the fight.")
    spell: str | None


class ReportTimeline(BaseModel):
    """The whole group's totals in each step of a fight, for the graph."""

    step_ms: int
    damage: list[int]
    healing: list[int] | None = Field(description="Null when the log didn't record it over time.")
    taken: list[int] | None = Field(description="Null when the log didn't record it over time.")
    estimated: bool = Field(description="Damage is the boss's lost health: an older log without its own timeline.")


class _Fight(BaseModel):
    players: list[ReportPlayer] = []
    taken: list[ReportAbility] = []
    deaths: list[ReportDeath] = []
    timeline: ReportTimeline | None = None


class ReportFight(_Fight):
    """One pull of the night."""

    id: str
    encounter_name: str
    success: bool
    boss_hp_pct_end: float | None
    fight_ms: int
    started_at: datetime
    attempt: int


class GearItem(BaseModel):
    """One item somebody wore."""

    item_id: int
    name: str
    quality: str = Field(description="Battle.net's quality constant, such as `EPIC`.")
    icon_url: str | None


class _Length(BaseModel):
    fight_ms: int


class _Projection(BaseModel):
    # Skip validating a whole night's tracks and casts.
    units: list[PullUnit] = []
    totals: list[PullUnitTotals] = []
    damage_taken: list[PullDamageTaken] = []
    deaths: list[PullDeath] = []
    encounter: _Length
    boss_hp: list[list[float]] = []
    damage_hits: PullDamageHits | None = None
    timeline: PullTimeline | None = None


# A richer re-upload changes updated_at, invalidating its old result.
_cache: OrderedDict[tuple[UUID, datetime], _Fight] = OrderedDict()


def _merge(values: list[int], step_ms: int, steps: int) -> list[int]:
    merged = [0] * steps
    for i, value in enumerate(values):
        merged[min(i * step_ms // STEP_MS, steps - 1)] += value
    return merged


def _boss_damage(data: _Projection, steps: int) -> list[int]:
    """Damage to the boss from its health: what each drop was worth, spread over the time since the last reading."""
    max_hp = max((unit.max_hp or 0 for unit in data.units if unit.kind == "boss"), default=0)
    damage = [0.0] * steps
    for (start, before), (end, after) in pairwise(data.boss_hp):
        if before <= after:
            continue
        lost = (before - after) / 100 * max_hp
        first, last = (min(int(t) // STEP_MS, steps - 1) for t in (start, max(start, end - 1)))
        for step in range(first, last + 1):
            overlap = min(end, (step + 1) * STEP_MS) - max(start, step * STEP_MS)
            damage[step] += lost * overlap / (end - start) if first != last else lost
    return [round(value) for value in damage]


def _timeline(data: _Projection) -> ReportTimeline | None:
    steps = -(-data.encounter.fight_ms // STEP_MS)
    if steps <= 0:
        return None
    if recorded := data.timeline:
        series = (recorded.damage_done, recorded.healing_done, recorded.damage_taken)
        damage, healing, taken = (_merge(values, recorded.step_ms, steps) for values in series)
        return ReportTimeline(step_ms=STEP_MS, damage=damage, healing=healing, taken=taken, estimated=False)
    taken = None
    # Past its limit an upload keeps only the hardest hits, which would draw a false lull between them.
    if (hits := data.damage_hits) and hits.total == len(hits.hits):
        taken = [0] * steps
        for hit in hits.hits:
            taken[min(hit.t // STEP_MS, steps - 1)] += hit.amount
    damage = _boss_damage(data, steps)
    if not any(damage) and not taken:
        return None
    return ReportTimeline(step_ms=STEP_MS, damage=damage, healing=None, taken=taken, estimated=True)


def _summarize(payload: bytes) -> _Fight:
    data = _Projection.model_validate_json(gzip.decompress(payload))

    def klass(index: int | None) -> str | None:
        known = index is not None and index < len(data.units)
        return SPEC_ID_TO_CLASS.get(data.units[index].spec_id or 0) if known else None

    players: dict[int | None, ReportPlayer] = {}
    for row in data.totals:
        if not row.damage_done and not row.healing_done:
            continue
        owner = unit_owner(data.units, row.unit)
        player = players.setdefault(
            owner,
            ReportPlayer(
                guid=None if owner is None else data.units[owner].guid,
                full_name=None if owner is None else data.units[owner].full_name,
                name=None if owner is None else data.units[owner].name,
                character_class=klass(owner),
                damage=0,
                healing=0,
            ),
        )
        player.damage += row.damage_done
        player.healing += row.healing_done
    taken: dict[tuple[int, str], ReportAbility] = {}
    for hit in data.damage_taken:
        ability = taken.setdefault(
            (hit.spell_id, hit.spell), ReportAbility(spell_id=hit.spell_id, spell=hit.spell, hits=0, amount=0)
        )
        ability.hits += hit.hits
        ability.amount += hit.amount
    deaths = [
        ReportDeath(
            guid=data.units[death.unit].guid if data.units[death.unit].kind == "player" else None,
            full_name=data.units[death.unit].full_name,
            name=data.units[death.unit].name,
            character_class=klass(death.unit),
            t=death.t,
            spell=death.killing_blow.spell if death.killing_blow else None,
        )
        for death in data.deaths
        if 0 <= death.unit < len(data.units)
    ]
    return _Fight(players=list(players.values()), taken=list(taken.values()), deaths=deaths, timeline=_timeline(data))


async def night(session: AsyncSession, segment: Sequence[Pull]) -> list[ReportFight]:
    """Every pull in ``segment`` (one night, oldest first), with its totals."""
    fights: dict[UUID, _Fight] = {}
    missing = {}
    for pull in segment:
        key = (pull.id, pull.updated_at)
        if key in _cache:
            fights[pull.id] = _cache[key]
            _cache.move_to_end(key)
        else:
            missing[pull.id] = key
    if missing:
        blobs = select(Pull.id, Pull.payload_gz).where(Pull.id.in_(missing)).execution_options(yield_per=8)
        async for uid, payload in await session.stream(blobs):
            fights[uid] = _cache[missing[uid]] = await asyncio.to_thread(_summarize, payload)
            if len(_cache) > _CACHE_SIZE:
                _cache.popitem(last=False)
    # Cache combat data, not profile matches: a guest can be looked up after the log is uploaded.
    slugs = await character_slugs(
        session,
        {
            row.guid: row.full_name
            for fight in fights.values()
            for row in chain(fight.players, fight.deaths)
            if row.guid and row.full_name
        },
    )

    def linked[T: _Actor](row: T) -> T:
        if row.guid and row.guid in slugs:
            return row.model_copy(update={"character_slug": slugs[row.guid]})
        return row

    attempts: dict[int, int] = {}
    report = []
    for pull in segment:
        attempts[pull.encounter_id] = attempts.get(pull.encounter_id, 0) + 1
        fight = fights.get(pull.id, _Fight())
        report.append(
            ReportFight(
                id=pull.public_id,
                encounter_name=pull.encounter_name,
                success=pull.success,
                boss_hp_pct_end=pull.boss_hp_pct_end,
                fight_ms=pull.fight_ms,
                started_at=pull.started_at,
                attempt=attempts[pull.encounter_id],
                players=[linked(row) for row in fight.players],
                taken=fight.taken,
                deaths=[linked(row) for row in fight.deaths],
                timeline=fight.timeline,
            )
        )
    return report
