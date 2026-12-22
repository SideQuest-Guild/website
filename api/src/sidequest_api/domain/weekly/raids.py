"""Guild participation in combat logs. The upload destination alone says nothing about the group."""

from __future__ import annotations

import gzip
from typing import TYPE_CHECKING

from pydantic import BaseModel
from sqlalchemy import func, select

from sidequest_api.domain.pulls.services import raid_filter
from sidequest_common.models import BattlenetCharacter, Pull, WowCharacter
from sidequest_common.schemas.characters import character_key

if TYPE_CHECKING:
    from datetime import datetime

    from sqlalchemy.ext.asyncio import AsyncSession

MIN_RAIDERS = 2


class _Unit(BaseModel):
    kind: str
    name: str
    guid: str


class _Participants(BaseModel):
    # Project only the unit identities, not the combat timeline or gear arrays.
    units: list[_Unit] = []


async def _roster(session: AsyncSession) -> dict[str, int | str]:
    rows = await session.execute(
        select(BattlenetCharacter.slug, WowCharacter.member_id)
        .outerjoin(WowCharacter, func.coalesce(WowCharacter.slug, WowCharacter.key) == BattlenetCharacter.slug)
        .where(BattlenetCharacter.in_roster.is_(True))
    )
    return {slug: member_id or slug for slug, member_id in rows}


def _qualifies(payload: bytes, roster: dict[str, int | str]) -> bool:
    if not payload:
        return False
    members: set[int | str] = set()
    players: set[str] = set()
    for unit in _Participants.model_validate_json(gzip.decompress(payload)).units:
        if unit.kind != "player" or not unit.guid or unit.guid in players:
            continue
        member = roster.get(character_key(unit.name))
        if member is not None:
            players.add(unit.guid)
            members.add(member)
            if len(members) >= MIN_RAIDERS:
                return True
    return False


async def raid_results(
    session: AsyncSession, start: datetime, end: datetime, guild_id: int
) -> tuple[dict[int, tuple[str, str]], set[int], tuple[str, float] | None]:
    """Return this week's kills, previously defeated bosses and the closest eligible wipe."""
    roster = await _roster(session)
    kills: dict[int, tuple[str, str]] = {}
    prior: set[int] = set()
    wipe = None
    if len(roster) < MIN_RAIDERS:
        return kills, prior, wipe
    candidates = (
        select(Pull.encounter_id, Pull.encounter_name, Pull.zone, Pull.success, Pull.boss_hp_pct_end, Pull.payload_gz)
        .where(
            Pull.guild_id == guild_id,
            raid_filter(),
            Pull.started_at >= start,
            Pull.started_at < end,
            Pull.success.is_(True) | (Pull.boss_hp_pct_end > 0),
        )
        .order_by(Pull.started_at)
        .execution_options(yield_per=8)
    )
    async for boss, name, zone, success, hp, payload in await session.stream(candidates):
        if success and boss not in kills and _qualifies(payload, roster):
            kills[boss] = (name, zone)
        elif not success and hp is not None and (wipe is None or hp < wipe[1]) and _qualifies(payload, roster):
            wipe = (name, hp)
    if kills:
        history = (
            select(Pull.encounter_id, Pull.payload_gz)
            .where(
                Pull.guild_id == guild_id,
                raid_filter(),
                Pull.success.is_(True),
                Pull.started_at < start,
                Pull.encounter_id.in_(kills.keys()),
            )
            .order_by(Pull.started_at.desc())
            .execution_options(yield_per=8)
        )
        rows = await session.stream(history)
        try:
            async for boss, payload in rows:
                if boss not in prior and _qualifies(payload, roster):
                    prior.add(boss)
                    if len(prior) == len(kills):
                        break
        finally:
            await rows.close()
    return kills, prior, wipe
