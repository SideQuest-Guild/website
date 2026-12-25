"""``stories()``: real guild highlights collected into Section/Line digests for one week window."""

from __future__ import annotations

import gzip
import json
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from sidequest_api.domain.weekly.stories import stories
from sidequest_common import models
from sidequest_common.models import (
    BattlenetCharacter,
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


def _character(name: str, surname: str, blizzard_id: int, *, current: bool = True) -> BattlenetCharacter:
    return BattlenetCharacter(
        slug=f"{name}-{surname}".lower(),
        name=name,
        surname=surname,
        blizzard_id=blizzard_id,
        level=60,
        in_roster=current,
    )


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
                _character("Legs", "Behindhead", 1),
                _character("Old", "Timer", 2),
                _character("Former", "Raider", 3, current=False),
                CharacterMilestone(
                    slug="legs-behindhead", name="Legs", surname="Behindhead", level=60, reached_at=INSIDE
                ),
                CharacterMilestone(slug="former-raider", name="Former", surname="Raider", level=40, reached_at=INSIDE),
                CharacterMilestone(slug="not-found", name="Not", surname="Found", level=60, reached_at=INSIDE),
                CharacterMilestone(slug="old-timer", name="Old", surname="Timer", level=60, reached_at=BEFORE),
            ]
        )
        await session.commit()
        sections = await stories(session, START, END, 1)
    milestones = _section(sections, "Milestones")
    assert [line.text for line in milestones.lines] == ["Legs-Behindhead reached level 60"]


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
        session.add(
            Member(
                discord_id=9003,
                username="Former",
                is_guild_member=True,
                trial_started_at=INSIDE,
                roster_removed_at=INSIDE + timedelta(days=1),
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
        members = [Member(discord_id=i, username=f"Raider{i}", is_guild_member=i != 3) for i in range(1, 4)]
        session.add_all(members)
        await session.flush()
        session.add_all(
            [EventSignup(event_id=event.id, member_id=m.id, attended=True, bench=m == members[1]) for m in members]
        )
        await session.flush()
        assert "Raid Nights" not in _titles(await stories(session, START, END, 1))
        second = GuildEvent(kind="raid", title="Hyjal", location="Hyjal", starts_at=INSIDE, status="completed")
        session.add(second)
        await session.flush()
        session.add_all([EventSignup(event_id=second.id, member_id=m.id, attended=True) for m in members])
        await session.flush()
        raid_nights = _section(await stories(session, START, END, 1), "Raid Nights")
        assert raid_nights.lines[0].text == "1 raid · 2 raiders"
        assert raid_nights.lines[1].text.startswith("Hyjal on ")


def _pull(
    key: str, boss: int, *names: str, at: datetime = INSIDE, hp: float | None = None, zone: str = "Hyjal Summit"
) -> Pull:
    units = [{"guid": f"Player-1-{i}", "name": name, "kind": "player"} for i, name in enumerate(names)]
    units.append({"guid": "Pet-1", "name": "Pip Fox", "kind": "pet"})
    return Pull(
        public_id=key,
        guild_id=1,
        encounter_id=boss,
        encounter_name=f"Boss {boss}",
        zone=zone,
        difficulty_id=1,
        group_size=40,
        success=hp is None,
        boss_hp_pct_end=hp,
        fight_ms=90000,
        started_at=at,
        ended_at=at + timedelta(seconds=90),
        payload_gz=gzip.compress(json.dumps({"units": units}).encode()),
    )


async def test_solo_pugs_do_not_earn_or_preempt_guild_credit(db_sessionmaker: async_sessionmaker[AsyncSession]) -> None:
    async with db_sessionmaker() as session:
        owner = Member(discord_id=9002, username="Raider", is_guild_member=True)
        session.add(owner)
        await session.flush()
        for i, name in enumerate(("Rook", "Pip", "Alt", "Former"), 1):
            slug = f"{name.lower()}-fox"
            session.add(
                models.BattlenetCharacter(
                    slug=slug, name=name, surname="Fox", level=60, blizzard_id=i, in_roster=name != "Former"
                )
            )
            if name in {"Rook", "Alt"}:
                session.add(WowCharacter(name=name, surname="Fox", realm="Forever", key=slug, member_id=owner.id))
        solo = ("Rook Fox", "ROOK-Fox", "Alt Fox", "Former Fox", "Pip", "Guest Fox")
        guild = ("Rook Fox-Realm", "Pip-Fox", "Guest Fox")
        session.add_all(
            [
                _pull("pug", 1, *solo),
                _pull("different", 1, "Pip Fox", "Guest Fox"),
                _pull("pugwipe", 1, *solo, hp=0.1),
                _pull("empty", 2),
                _pull("dungeon", 3, *guild, zone="Scholomance"),
            ]
        )
        await session.flush()
        sections = await stories(session, START, END, 1)
        assert {"Boss Kills", "Closest Wipe"}.isdisjoint(_titles(sections))
        session.add_all(
            [
                _pull("oldpug", 1, *solo, at=BEFORE),
                _pull("prior", 2, *guild, at=BEFORE),
                _pull("first", 1, *guild),
                _pull("repeat", 2, *guild),
                _pull("zero", 1, *guild, hp=0),
                _pull("close", 2, *guild, hp=2.5),
                _pull("far", 1, *guild, hp=40),
            ]
        )
        await session.flush()
        sections = await stories(session, START, END, 1)
        assert "Boss Kills" not in _titles(await stories(session, START, END, 2))
        lines = _section(sections, "Boss Kills").lines
        assert lines[0].text == "First recorded kill: Boss 1"
        assert {line.text for line in lines[1:]} == {"Downed Boss 1 in Hyjal Summit", "Downed Boss 2 in Hyjal Summit"}
        assert _section(sections, "Closest Wipe").lines[0].text == "Boss 2 had 2.5% health left"


async def test_standout_loot_ranks_by_quality(db_sessionmaker: async_sessionmaker[AsyncSession]) -> None:
    async with db_sessionmaker() as session:
        character = WowCharacter(name="Legs", surname="Behindhead", realm="Whitemane", key="legs-behindhead")
        former = WowCharacter(name="Former", surname="Raider", realm="Whitemane", key="former-raider")
        session.add_all(
            [character, former, _character("Legs", "Behindhead", 1), _character("Former", "Raider", 2, current=False)]
        )
        await session.flush()
        session.add(
            LootAward(
                external_id="loot-legendary",
                character_id=former.id,
                item_id=3,
                item_name="Sulfuras",
                quality=5,
                inv_type="INVTYPE_WEAPONMAINHAND",
                response="main spec",
                gp=50,
                at=INSIDE,
                officer="Officer",
            )
        )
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
    assert [line.text for line in loot.lines] == [
        "Legs-Behindhead won Thunderfury (Epic)",
        "Legs-Behindhead won Worn Boots (Common)",
    ]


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
