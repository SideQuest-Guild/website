"""``stories()``: real guild highlights collected into Section/Line digests for one week window."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from sidequest_api.domain.weekly.stories import stories
from sidequest_common.models import (
    CharacterMilestone,
    EventSignup,
    GuildEvent,
    LootAward,
    MarketItem,
    Member,
    OfficerAudit,
    Pull,
    WowCharacter,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

START = datetime(2026, 12, 14, 0, tzinfo=UTC)
END = START + timedelta(days=7)
INSIDE = START + timedelta(days=2)
BEFORE = START - timedelta(days=1)


def _titles(sections: list) -> list[str]:
    return [section.title for section in sections]


def _section(sections: list, title: str):
    return next(section for section in sections if section.title == title)


async def test_empty_week_only_has_coming_up(db_sessionmaker: async_sessionmaker[AsyncSession]) -> None:
    async with db_sessionmaker() as session:
        sections = await stories(session, START, END, 1)
    assert _titles(sections) == ["Coming Up"]
    assert _section(sections, "Coming Up").lines[-1].text == "Full calendar and sign-ups"


async def test_milestones_section_lists_level_ups_in_window(
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    async with db_sessionmaker() as session:
        session.add_all(
            [
                CharacterMilestone(
                    slug="legs-behindhead", name="Legs", surname="Behindhead", level=60, reached_at=INSIDE
                ),
                CharacterMilestone(slug="old-timer", name="Old", surname="Timer", level=60, reached_at=BEFORE),
            ]
        )
        await session.commit()
        sections = await stories(session, START, END, 1)
    milestones = _section(sections, "Milestones")
    assert milestones.lines == [milestones.lines[0]]
    assert milestones.lines[0].text == "Legs-Behindhead reached level 60"


async def test_roster_section_combines_joins_and_trials(db_sessionmaker: async_sessionmaker[AsyncSession]) -> None:
    async with db_sessionmaker() as session:
        session.add(
            OfficerAudit(
                actor_name="Questmaster",
                action="roster.confirm",
                subject_type="member",
                subject_id="1",
                summary="Confirmed Newbie on the roster",
                created_at=INSIDE,
            )
        )
        session.add(
            Member(
                discord_id=9001,
                username="Trialist",
                is_guild_member=True,
                raid_status="trial",
                trial_started_at=INSIDE,
                roster_confirmed_at=INSIDE,
            )
        )
        # Outside the window: must not appear.
        session.add(
            OfficerAudit(
                actor_name="Questmaster",
                action="roster.confirm",
                subject_type="member",
                subject_id="2",
                summary="Confirmed Too Early on the roster",
                created_at=BEFORE,
            )
        )
        await session.commit()
        sections = await stories(session, START, END, 1)
    roster = _section(sections, "Roster")
    texts = [line.text for line in roster.lines]
    assert texts == ["Roster confirmations: 1", "New raid trials: 1"]


async def test_raid_nights_counts_events_and_attendance(db_sessionmaker: async_sessionmaker[AsyncSession]) -> None:
    async with db_sessionmaker() as session:
        event = GuildEvent(kind="raid", title="Molten Core", location="MC", starts_at=INSIDE, status="completed")
        session.add(event)
        await session.flush()
        member = Member(discord_id=9002, username="Raider", is_guild_member=True)
        session.add(member)
        await session.flush()
        session.add(EventSignup(event_id=event.id, member_id=member.id, status="signed", attended=True))
        await session.commit()
        sections = await stories(session, START, END, 1)
    raid_nights = _section(sections, "Raid Nights")
    assert raid_nights.lines[0].text == "1 raid · 1 raider"


async def test_boss_kills_flags_first_kill_and_lists_downed_bosses(
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    async with db_sessionmaker() as session:
        session.add(
            Pull(
                public_id="firstkill1",
                guild_id=1,
                encounter_id=101,
                encounter_name="Onyxia",
                zone="Onyxia's Lair",
                difficulty_id=1,
                group_size=40,
                success=True,
                fight_ms=120_000,
                started_at=INSIDE,
                ended_at=INSIDE + timedelta(minutes=2),
                payload_gz=b"",
            )
        )
        # Already killed before the window: not a first.
        session.add(
            Pull(
                public_id="priorkill1",
                guild_id=1,
                encounter_id=202,
                encounter_name="Ragnaros",
                zone="Molten Core",
                difficulty_id=1,
                group_size=40,
                success=True,
                fight_ms=120_000,
                started_at=BEFORE - timedelta(days=30),
                ended_at=BEFORE - timedelta(days=30) + timedelta(minutes=2),
                payload_gz=b"",
            )
        )
        session.add(
            Pull(
                public_id="rekill1",
                guild_id=1,
                encounter_id=202,
                encounter_name="Ragnaros",
                zone="Molten Core",
                difficulty_id=1,
                group_size=40,
                success=True,
                fight_ms=90_000,
                started_at=INSIDE,
                ended_at=INSIDE + timedelta(minutes=1, seconds=30),
                payload_gz=b"",
            )
        )
        await session.commit()
        sections = await stories(session, START, END, 1)
    boss_kills = _section(sections, "Boss Kills")
    texts = [line.text for line in boss_kills.lines]
    async with db_sessionmaker() as other:
        assert "Boss Kills" not in _titles(await stories(other, START, END, 2))
    assert texts[0] == "First recorded kill: Onyxia"
    assert any("Downed Onyxia in Onyxia's Lair" in text for text in texts)
    assert any("Downed Ragnaros in Molten Core" in text for text in texts)


async def test_closest_wipe_picks_lowest_boss_health(db_sessionmaker: async_sessionmaker[AsyncSession]) -> None:
    async with db_sessionmaker() as session:
        session.add(
            Pull(
                public_id="wipeclose1",
                guild_id=1,
                encounter_id=303,
                encounter_name="Nefarian",
                zone="Blackwing Lair",
                difficulty_id=1,
                group_size=40,
                success=False,
                boss_hp_pct_end=2.5,
                fight_ms=300_000,
                started_at=INSIDE,
                ended_at=INSIDE + timedelta(minutes=5),
                payload_gz=b"",
            )
        )
        session.add(
            Pull(
                public_id="wipefar1",
                guild_id=1,
                encounter_id=303,
                encounter_name="Nefarian",
                zone="Blackwing Lair",
                difficulty_id=1,
                group_size=40,
                success=False,
                boss_hp_pct_end=40.0,
                fight_ms=60_000,
                started_at=INSIDE,
                ended_at=INSIDE + timedelta(minutes=1),
                payload_gz=b"",
            )
        )
        await session.commit()
        sections = await stories(session, START, END, 1)
    closest = _section(sections, "Closest Wipe")
    assert closest.lines[0].text == "Nefarian had 2.5% health left"


async def test_standout_loot_ranks_by_quality(db_sessionmaker: async_sessionmaker[AsyncSession]) -> None:
    async with db_sessionmaker() as session:
        character = WowCharacter(name="Legs", surname="Behindhead", realm="Whitemane", key="legs-behindhead")
        session.add(character)
        await session.flush()
        session.add(
            LootAward(
                external_id="loot-epic-1",
                character_id=character.id,
                item_id=1,
                item_name="Thunderfury",
                quality=4,
                inv_type="INVTYPE_WEAPONMAINHAND",
                response="main spec",
                gp=30,
                at=INSIDE,
                officer="Officer",
            )
        )
        session.add(
            LootAward(
                external_id="loot-uncommon-1",
                character_id=character.id,
                item_id=2,
                item_name="Worn Boots",
                quality=1,
                inv_type="INVTYPE_FEET",
                response="main spec",
                gp=1,
                at=INSIDE,
                officer="Officer",
            )
        )
        await session.commit()
        sections = await stories(session, START, END, 1)
    loot = _section(sections, "Standout Loot")
    assert loot.lines[0].text == "Legs-Behindhead won Thunderfury (Epic)"


async def test_market_movement_uses_two_weeks_of_daily_lows(db_sessionmaker: async_sessionmaker[AsyncSession]) -> None:
    def item(key, name, lows, **kwargs):
        days = [
            [(END - timedelta(days=14 - i)).date().isoformat(), low, 52_400 if i == 13 else 380]
            for i, low in enumerate(lows)
        ]
        return MarketItem(
            house_id=111,
            item_id=key,
            name=name,
            market=52_400,
            sold_per_day=15,
            days=days,
            **{"sale_price": 15_000, "stack_size": 20, **kwargs},
        )

    up = [10_000] * 7 + [20_000] * 7
    async with db_sessionmaker() as session:
        session.add_all(
            [
                item(1, "Arcanite Bar", [10_000] * 7 + [20_000] * 6 + [999_999, 1]),
                item(2, "Runecloth", [20_000] * 7 + [10_001] * 7),
                item(3, "Blank Parchment", up, vendor_buy=125),
                item(4, "Dig Rat", [10_000] * 7 + [0] * 3 + [20_000] * 4),
                item(5, "Twice-Spiced Raptor Slice", [10_000] * 13 + [52_400]),
                item(6, "Gear", up, stack_size=1),
                item(7, "Inflated", [10_000] * 7 + [1_300_000] * 7),
                item(8, "No sales", up, sale_price=0),
            ]
        )
        await session.commit()
        sections = await stories(session, START, END, 1)
    market = _section(sections, "Berkshire Market")
    assert [line.text for line in market.lines] == [
        "Arcanite Bar up 100% · Median daily low: 1g00s to 2g00s week over week · House #111",
        "Runecloth down 50% · Median daily low: 2g00s to 1g00s01c week over week · House #111",
    ]
    assert market.lines[0].url == "/items/detail/?id=1&house=111"


async def test_coming_up_lists_next_weeks_scheduled_events(db_sessionmaker: async_sessionmaker[AsyncSession]) -> None:
    async with db_sessionmaker() as session:
        session.add(
            GuildEvent(
                kind="raid",
                title="Blackwing Lair",
                location="BWL",
                starts_at=END + timedelta(days=1),
                status="scheduled",
            )
        )
        # Cancelled: must not appear.
        session.add(
            GuildEvent(
                kind="raid",
                title="Cancelled Raid",
                location="MC",
                starts_at=END + timedelta(days=2),
                status="cancelled",
            )
        )
        # Beyond next week: must not appear.
        session.add(
            GuildEvent(
                kind="raid",
                title="Too Far Out",
                location="MC",
                starts_at=END + timedelta(days=10),
                status="scheduled",
            )
        )
        await session.commit()
        sections = await stories(session, START, END, 1)
    coming_up = _section(sections, "Coming Up")
    texts = [line.text for line in coming_up.lines]
    assert any("Blackwing Lair" in text for text in texts)
    assert not any("Cancelled Raid" in text for text in texts)
    assert not any("Too Far Out" in text for text in texts)
