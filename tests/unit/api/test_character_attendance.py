"""Unit tests for ``sidequest_api.domain.characters.attendance``: raid-session presence and attended events."""

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sidequest_api.domain.characters.attendance import raid_appearances, wow_character_ids
from sidequest_common.models import EventSignup, GuildEvent, RaidSession, SessionCharacterPresence, WowCharacter

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

PAST = datetime(2026, 1, 1, tzinfo=UTC)


async def test_wow_character_ids_matches_by_blizzard_id_slug_or_addon_key(
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    async with db_sessionmaker() as session:
        by_blizzard = WowCharacter(name="Legs", realm="forever", key="other-key", blizzard_id=42)
        by_slug = WowCharacter(name="Legs", realm="forever", key="other-key-2", slug="legs-behindhead")
        by_addon_key = WowCharacter(name="Legs", realm="forever", key="legs-behindhead")
        unrelated = WowCharacter(name="Someone", realm="forever", key="someone-else")
        session.add_all([by_blizzard, by_slug, by_addon_key, unrelated])
        await session.commit()

        ids = await wow_character_ids(session, "legs-behindhead", 42)
        assert set(ids) == {by_blizzard.id, by_slug.id, by_addon_key.id}

        ids_without_blizzard = await wow_character_ids(session, "legs-behindhead", None)
        assert set(ids_without_blizzard) == {by_slug.id, by_addon_key.id}


async def test_wow_character_ids_never_matches_an_unrelated_character(
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    async with db_sessionmaker() as session:
        session.add(WowCharacter(name="Someone", realm="forever", key="someone-else-surname"))
        session.add(
            WowCharacter(name="Legs", realm="forever", key="legs-other", slug="legs-behindhead", blizzard_id=99)
        )
        session.add(WowCharacter(name="Legs", realm="forever", key="legs-behindhead", slug="legs-other"))
        await session.commit()

        assert await wow_character_ids(session, "legs-behindhead", 42) == []


async def test_raid_appearances_reports_a_recorded_raid_session_with_standby_flagged(
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    async with db_sessionmaker() as session:
        character = WowCharacter(name="Legs", realm="forever", key="legs-behindhead")
        session.add(character)
        await session.flush()
        raid_session = RaidSession(
            external_id="sess-1",
            instance_name="Molten Core",
            instance_id=409,
            difficulty_id=1,
            size=40,
            recorder="Officer-Leader",
            started_at=PAST,
            ended_at=PAST,
        )
        session.add(raid_session)
        await session.flush()
        session.add(
            SessionCharacterPresence(
                session_id=raid_session.id,
                character_id=character.id,
                first_seen=PAST,
                last_seen=PAST,
                standby=True,
            )
        )
        await session.commit()

        runs = await raid_appearances(session, "legs-behindhead", character_ids=[character.id])

    assert len(runs) == 1
    assert runs[0].kind == "raid"
    assert runs[0].title == "Molten Core"
    assert runs[0].standby is True
    assert runs[0].event_id is None


async def test_raid_appearances_reports_an_attended_event_with_no_recorded_session(
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    async with db_sessionmaker() as session:
        event = GuildEvent(kind="dungeon", title="BRD Farm", location="", starts_at=PAST, status="completed")
        session.add(event)
        await session.flush()
        session.add(
            EventSignup(
                event_id=event.id,
                member_id=1,
                character="Legs Behindhead-Forever",
                wow_class="paladin",
                role="tank",
                status="signed",
                attended=True,
            )
        )
        await session.commit()

        runs = await raid_appearances(session, "legs-behindhead", character_ids=[])

    assert len(runs) == 1
    assert runs[0].kind == "event"
    assert runs[0].title == "BRD Farm"
    assert runs[0].standby is False
    assert runs[0].event_id == event.id


async def test_raid_appearances_excludes_other_characters_future_cancelled_and_unmarked_events(
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    future = datetime(2099, 1, 1, tzinfo=UTC)
    async with db_sessionmaker() as session:
        other_character_event = GuildEvent(
            kind="raid", title="Other character's raid", location="", starts_at=PAST, status="completed"
        )
        cancelled_event = GuildEvent(
            kind="raid", title="Cancelled raid", location="", starts_at=PAST, status="cancelled"
        )
        future_event = GuildEvent(kind="raid", title="Future raid", location="", starts_at=future, status="scheduled")
        no_show_event = GuildEvent(kind="raid", title="No-show raid", location="", starts_at=PAST, status="completed")
        unmarked_event = GuildEvent(kind="raid", title="Unmarked raid", location="", starts_at=PAST, status="completed")
        session.add_all([other_character_event, cancelled_event, future_event, no_show_event, unmarked_event])
        await session.flush()
        session.add_all(
            [
                EventSignup(
                    event_id=other_character_event.id,
                    member_id=1,
                    character="Someone-Else",
                    status="signed",
                    attended=True,
                ),
                EventSignup(
                    event_id=cancelled_event.id,
                    member_id=1,
                    character="Legs-Behindhead",
                    status="signed",
                    attended=True,
                ),
                EventSignup(
                    event_id=future_event.id, member_id=1, character="Legs-Behindhead", status="signed", attended=True
                ),
                EventSignup(
                    event_id=no_show_event.id, member_id=1, character="Legs-Behindhead", status="signed", attended=False
                ),
                EventSignup(
                    event_id=unmarked_event.id, member_id=1, character="Legs-Behindhead", status="signed", attended=None
                ),
            ]
        )
        await session.commit()

        runs = await raid_appearances(session, "legs-behindhead", character_ids=[])

    assert runs == []


async def test_raid_appearances_dedupes_an_event_already_covered_by_its_raid_session(
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    async with db_sessionmaker() as session:
        character = WowCharacter(name="Legs", realm="forever", key="legs-behindhead")
        session.add(character)
        await session.flush()
        event = GuildEvent(kind="raid", title="Tuesday Raid", location="", starts_at=PAST, status="completed")
        session.add(event)
        await session.flush()
        session.add(
            EventSignup(event_id=event.id, member_id=1, character="Legs-Behindhead", status="signed", attended=True)
        )
        raid_session = RaidSession(
            external_id="sess-2",
            event_id=event.id,
            instance_name="Molten Core",
            instance_id=409,
            difficulty_id=1,
            size=40,
            recorder="Officer-Leader",
            started_at=PAST,
            ended_at=PAST,
        )
        session.add(raid_session)
        await session.flush()
        session.add(
            SessionCharacterPresence(
                session_id=raid_session.id,
                character_id=character.id,
                first_seen=PAST,
                last_seen=PAST,
                standby=False,
            )
        )
        await session.commit()

        runs = await raid_appearances(session, "legs-behindhead", character_ids=[character.id])

    assert len(runs) == 1
    assert runs[0].kind == "raid"
    assert runs[0].title == "Tuesday Raid"
    assert runs[0].event_id == event.id
