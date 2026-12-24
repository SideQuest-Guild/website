"""The raid report: every fight of a pull's night in short form, so a page can add any of them together."""

from __future__ import annotations

import asyncio
import gzip
from collections import OrderedDict
from datetime import datetime
from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from sidequest_api.domain.pulls.parses import unit_owner
from sidequest_api.domain.pulls.rotation_sim import SPEC_ID_TO_CLASS
from sidequest_common.models import Pull
from sidequest_common.schemas import PullDamageTaken, PullDeath, PullUnit, PullUnitTotals

if TYPE_CHECKING:
    from collections.abc import Sequence
    from uuid import UUID

    from sqlalchemy.ext.asyncio import AsyncSession

_CACHE_SIZE = 256


class ReportPlayer(BaseModel):
    """One player and everything they summoned, in one fight."""

    name: str | None = Field(description="Null for summons nobody is recorded as owning.")
    character_class: str | None
    damage: int
    healing: int


class ReportAbility(BaseModel):
    """One ability's damage to the whole group in one fight."""

    spell_id: int
    spell: str
    hits: int
    amount: int


class ReportDeath(BaseModel):
    """One death."""

    name: str
    character_class: str | None
    t: int = Field(description="Milliseconds into the fight.")
    spell: str | None


class _Fight(BaseModel):
    players: list[ReportPlayer] = []
    taken: list[ReportAbility] = []
    deaths: list[ReportDeath] = []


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

    model_config = ConfigDict(from_attributes=True)

    item_id: int
    name: str
    quality: str = Field(description="Battle.net's quality constant, such as `EPIC`.")
    item_level: int
    icon_url: str | None


class _Projection(BaseModel):
    # Skip validating a whole night's tracks and casts.
    units: list[PullUnit] = []
    totals: list[PullUnitTotals] = []
    damage_taken: list[PullDamageTaken] = []
    deaths: list[PullDeath] = []


# A richer re-upload changes updated_at, invalidating its old result.
_cache: OrderedDict[tuple[UUID, datetime], _Fight] = OrderedDict()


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
            name=data.units[death.unit].name,
            character_class=klass(death.unit),
            t=death.t,
            spell=death.killing_blow.spell if death.killing_blow else None,
        )
        for death in data.deaths
        if 0 <= death.unit < len(data.units)
    ]
    return _Fight(players=list(players.values()), taken=list(taken.values()), deaths=deaths)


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
                players=fight.players,
                taken=fight.taken,
                deaths=fight.deaths,
            )
        )
    return report
