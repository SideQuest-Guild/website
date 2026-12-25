"""Confirmed attendance only: a signup alone doesn't establish that the character played."""

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy import func, or_, select

from sidequest_common.models import EventSignup, GuildEvent, RaidSession, SessionCharacterPresence, WowCharacter
from sidequest_common.schemas.characters import CharacterRun, character_key

if TYPE_CHECKING:
    from collections.abc import Sequence
    from uuid import UUID

    from sqlalchemy.ext.asyncio import AsyncSession


async def wow_character_ids(session: AsyncSession, slug: str, blizzard_id: int | None) -> list[UUID]:
    """Use the strongest identity on each addon record, never an alt or a conflicting ID."""
    identity = (WowCharacter.slug == slug) | (WowCharacter.slug.is_(None) & (WowCharacter.key == slug))
    if blizzard_id is not None:
        identity = (WowCharacter.blizzard_id == blizzard_id) | (WowCharacter.blizzard_id.is_(None) & identity)
    return list(await session.scalars(select(WowCharacter.id).where(identity)))


async def raid_appearances(session: AsyncSession, slug: str, *, character_ids: Sequence[UUID]) -> list[CharacterRun]:
    """Prefer the raid recorder when it covers an attended event, preserving standby status."""
    runs: list[CharacterRun] = []
    recorded: set[UUID] = set()
    if character_ids:
        presence = (
            select(
                RaidSession.started_at,
                RaidSession.instance_name,
                RaidSession.event_id,
                GuildEvent.title,
                SessionCharacterPresence.standby,
            )
            .select_from(SessionCharacterPresence)
            .join(RaidSession, SessionCharacterPresence.session_id == RaidSession.id)
            .outerjoin(GuildEvent, RaidSession.event_id == GuildEvent.id)
            .where(SessionCharacterPresence.character_id.in_(character_ids))
        )
        for row in await session.execute(presence):
            if row.event_id is not None:
                recorded.add(row.event_id)
            runs.append(
                CharacterRun(
                    kind="raid",
                    started_at=row.started_at,
                    title=row.title or row.instance_name,
                    event_id=row.event_id,
                    standby=row.standby,
                )
            )

    # Include legacy "First Surname-Realm" rows, but never people who share only a first name.
    name = func.lower(func.replace(func.trim(EventSignup.character), " ", "-"))
    events = (
        select(GuildEvent.id, GuildEvent.starts_at, GuildEvent.title, EventSignup.bench, EventSignup.character)
        .join(EventSignup, EventSignup.event_id == GuildEvent.id)
        .where(
            EventSignup.attended.is_(True),
            or_(name == slug, name.startswith(f"{slug}-", autoescape=True)),
            GuildEvent.status != "cancelled",
            GuildEvent.starts_at <= datetime.now(UTC),
        )
    )
    for event in await session.execute(events):
        if event.id in recorded or character_key(event.character) != slug:
            continue
        recorded.add(event.id)
        runs.append(
            CharacterRun(
                kind="event", started_at=event.starts_at, title=event.title, event_id=event.id, standby=event.bench
            )
        )
    return runs
