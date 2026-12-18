"""Guild hub v2: the SQX1: v2 import sections, the SQI1: v2 game-import shape, and the /api/guild/* + officer
recruiting/notes HTTP endpoints. See ``local://addon-contract-v2.md``."""

import base64
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

from sqlalchemy import select

from sidequest_common.models import (
    AuctionHousePriceRow,
    BattlenetCharacter,
    CharacterProfession,
    GuildAnnouncement,
    GuildNewsEvent,
    GuildRank,
    GuildRecruit,
    GuildRosterSnapshot,
    Member,
    MemberNote,
    RaidSession,
    RecruitVote,
    SessionCharacterPresence,
    WowCharacter,
)
from tests.conftest import GUILD_ID, TEST_API_KEY
from tests.unit.api.conftest import OFFICER_ROLE_ID, login_as

if TYPE_CHECKING:
    from litestar.testing import AsyncTestClient
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

RECORDER = "Officername-Whitemane"
EXPORTED_AT = 1793500000
FIXTURES_DIR = Path(__file__).parent / "fixtures"
BOT = {"X-API-Key": TEST_API_KEY}


def _export_string(payload: dict) -> str:
    encoded = base64.b64encode(json.dumps(payload).encode()).decode()
    return f"SQX1:{encoded}"


def _base_payload(**overrides: object) -> dict:
    payload: dict[str, object] = {
        "v": 2,
        "addon_version": "1.0.0",
        "exported_at": EXPORTED_AT,
        "guild": "SideQuest",
        "realm": "Whitemane",
        "recorder": RECORDER,
        "sessions": [],
        "encounters": [],
        "loot": [],
        "awards": [],
        "roster": None,
        "professions": [],
        "signups": [],
        "bank": [],
        "announcements": [],
        "recruits": [],
        "member_notes": [],
    }
    payload.update(overrides)
    return payload


async def _login_officer(client: AsyncTestClient, discord_state: dict, *, discord_id: int = 100) -> None:
    response = await login_as(client, discord_state, discord_id=discord_id, roles=[OFFICER_ROLE_ID])
    assert response.status_code == 302, response.text


async def _create_member_sync_token(
    client: AsyncTestClient, discord_state: dict, *, discord_id: int, name: str = "Companion"
) -> str:
    """Any guild member's device-sign-in flow (no officer role needed): create, self-approve, and poll for the
    token, same as SideQuest Companion does."""
    created = await client.post("/api/epgp/device-authorizations", json={"device_name": name})
    assert created.status_code == 201, created.text
    await login_as(client, discord_state, discord_id=discord_id, roles=[])
    approve = await client.post(f"/api/epgp/device-authorizations/{created.json()['user_code']}/approve")
    assert approve.status_code == 204, approve.text
    poll = await client.post(
        "/api/epgp/device-authorizations/token", json={"device_code": created.json()["device_code"]}
    )
    assert poll.status_code == 200, poll.text
    assert poll.json()["status"] == "approved", poll.text
    return poll.json()["token"]


# --- roster: level-up milestones, left_guild_at sweep -----------------------------------------------------------


async def test_roster_import_upserts_and_level_up_news_only_at_multiples_of_ten(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    await _login_officer(member_client, discord_state, discord_id=7001)
    payload = _base_payload(
        roster={
            "taken_at": EXPORTED_AT,
            "members": [
                {"character": "Leveler-Whitemane", "rank": "Member", "rank_index": 2, "level": 15, "class": "mage"}
            ],
        }
    )
    first = await member_client.post("/api/epgp/imports", json={"payload": _export_string(payload)})
    assert first.status_code == 200, first.text
    assert first.json()["roster"]["updated"] == 1

    async with db_sessionmaker() as session:
        news = (await session.execute(select(GuildNewsEvent).where(GuildNewsEvent.kind == "level"))).scalars().all()
        assert news == []  # 15 is not a multiple of 10: no news yet

    # Level up to 20 (a milestone): exactly one level-up news row.
    second_payload = _base_payload(
        roster={
            "taken_at": EXPORTED_AT + 3600,
            "members": [
                {"character": "Leveler-Whitemane", "rank": "Member", "rank_index": 2, "level": 20, "class": "mage"}
            ],
        }
    )
    second = await member_client.post("/api/epgp/imports", json={"payload": _export_string(second_payload)})
    assert second.status_code == 200, second.text

    async with db_sessionmaker() as session:
        news = (await session.execute(select(GuildNewsEvent).where(GuildNewsEvent.kind == "level"))).scalars().all()
        assert len(news) == 1
        assert "level 20" in news[0].text

    # Re-importing the identical level-20 sweep must not duplicate the news row.
    third = await member_client.post("/api/epgp/imports", json={"payload": _export_string(second_payload)})
    assert third.status_code == 200, third.text
    async with db_sessionmaker() as session:
        news = (await session.execute(select(GuildNewsEvent).where(GuildNewsEvent.kind == "level"))).scalars().all()
        assert len(news) == 1


async def test_roster_import_marks_left_guild_at_after_thirty_days(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    await _login_officer(member_client, discord_state, discord_id=7002)
    first = await member_client.post(
        "/api/epgp/imports",
        json={
            "payload": _export_string(
                _base_payload(
                    roster={
                        "taken_at": EXPORTED_AT,
                        "members": [{"character": "Ghost-Whitemane", "rank": "Member", "rank_index": 2, "level": 60}],
                    }
                )
            )
        },
    )
    assert first.status_code == 200, first.text

    async with db_sessionmaker() as session:
        character = (
            await session.execute(select(WowCharacter).where(WowCharacter.key == "ghost-whitemane"))
        ).scalar_one()
        snapshot = (
            await session.execute(select(GuildRosterSnapshot).where(GuildRosterSnapshot.character_id == character.id))
        ).scalar_one()
        assert snapshot.left_guild_at is None

    # A later sweep (31 days on) that doesn't mention Ghost ages its snapshot past the cutoff.
    later_taken_at = EXPORTED_AT + int(timedelta(days=31).total_seconds())
    second = await member_client.post(
        "/api/epgp/imports",
        json={
            "payload": _export_string(
                _base_payload(
                    roster={
                        "taken_at": later_taken_at,
                        "members": [{"character": "Other-Whitemane", "rank": "Member", "rank_index": 2, "level": 60}],
                    }
                )
            )
        },
    )
    assert second.status_code == 200, second.text

    async with db_sessionmaker() as session:
        character = (
            await session.execute(select(WowCharacter).where(WowCharacter.key == "ghost-whitemane"))
        ).scalar_one()
        snapshot = (
            await session.execute(select(GuildRosterSnapshot).where(GuildRosterSnapshot.character_id == character.id))
        ).scalar_one()
        assert snapshot.left_guild_at is not None


async def test_roster_import_with_ranks_stores_officer_flags(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    await _login_officer(member_client, discord_state, discord_id=7003)
    first = await member_client.post(
        "/api/epgp/imports",
        json={
            "payload": _export_string(
                _base_payload(
                    roster={
                        "taken_at": EXPORTED_AT,
                        "members": [],
                        "ranks": [
                            {"index": 0, "name": "Guild Master", "officer": True},
                            {"index": 1, "name": "Officer", "officer": True},
                            {"index": 2, "name": "Member", "officer": False},
                        ],
                    }
                )
            )
        },
    )
    assert first.status_code == 200, first.text

    async with db_sessionmaker() as session:
        ranks = {rank.rank_index: rank for rank in (await session.execute(select(GuildRank))).scalars().all()}
        assert ranks[0].name == "Guild Master"
        assert ranks[0].is_officer is True
        assert ranks[1].name == "Officer"
        assert ranks[1].is_officer is True
        assert ranks[2].name == "Member"
        assert ranks[2].is_officer is False

    # A later export that no longer reports rank 2 deletes it; ranks it still reports are updated in place.
    second = await member_client.post(
        "/api/epgp/imports",
        json={
            "payload": _export_string(
                _base_payload(
                    roster={
                        "taken_at": EXPORTED_AT + 3600,
                        "members": [],
                        "ranks": [
                            {"index": 0, "name": "Guild Master", "officer": True},
                            {"index": 1, "name": "Raid Officer", "officer": True},
                        ],
                    }
                )
            )
        },
    )
    assert second.status_code == 200, second.text

    async with db_sessionmaker() as session:
        ranks = {rank.rank_index: rank for rank in (await session.execute(select(GuildRank))).scalars().all()}
        assert set(ranks) == {0, 1}
        assert ranks[1].name == "Raid Officer"


async def test_roster_import_without_ranks_still_imports(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    """An export from an older addon with no ``ranks`` key still imports members, leaving ranks untouched."""
    await _login_officer(member_client, discord_state, discord_id=7004)
    payload = _base_payload(
        roster={
            "taken_at": EXPORTED_AT,
            "members": [{"character": "Oldaddon-Whitemane", "rank": "Member", "rank_index": 2, "level": 60}],
        }
    )
    response = await member_client.post("/api/epgp/imports", json={"payload": _export_string(payload)})
    assert response.status_code == 200, response.text
    assert response.json()["roster"]["updated"] == 1

    async with db_sessionmaker() as session:
        character = (
            await session.execute(select(WowCharacter).where(WowCharacter.key == "oldaddon-whitemane"))
        ).scalar_one()
        snapshot = (
            await session.execute(select(GuildRosterSnapshot).where(GuildRosterSnapshot.character_id == character.id))
        ).scalar_one()
        assert snapshot.rank_index == 2
        ranks = (await session.execute(select(GuildRank))).scalars().all()
        assert ranks == []


# --- officers endpoint: officer-rank members, left_guild_at excluded, rank-0 fallback -----------------------------


async def test_guild_officers_endpoint_lists_only_officer_rank_current_members(
    member_client: AsyncTestClient, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    async with db_sessionmaker() as session:
        session.add_all(
            [
                GuildRank(rank_index=0, name="Guild Master", is_officer=True),
                GuildRank(rank_index=1, name="Officer", is_officer=True),
                GuildRank(rank_index=2, name="Member", is_officer=False),
            ]
        )
        officer_char = WowCharacter(name="Boss", surname="Goldleaf", realm="", key="boss-goldleaf", source="import")
        member_char = WowCharacter(name="Grunt", realm="Whitemane", key="grunt-whitemane", source="import")
        left_char = WowCharacter(name="Gone", realm="Whitemane", key="gone-whitemane", source="import")
        session.add_all([officer_char, member_char, left_char])
        await session.flush()
        now = datetime.now(UTC)
        session.add_all(
            [
                GuildRosterSnapshot(
                    character_id=officer_char.id,
                    rank="Officer",
                    rank_index=1,
                    level=60,
                    zone="Orgrimmar",
                    online=True,
                    last_seen_at=now,
                ),
                GuildRosterSnapshot(
                    character_id=member_char.id,
                    rank="Member",
                    rank_index=2,
                    level=60,
                    zone="Orgrimmar",
                    last_seen_at=now,
                ),
                GuildRosterSnapshot(
                    character_id=left_char.id,
                    rank="Officer",
                    rank_index=1,
                    level=60,
                    zone="Orgrimmar",
                    last_seen_at=now,
                    left_guild_at=now,
                ),
            ]
        )
        await session.commit()

    response = await member_client.get("/api/guild/officers")
    assert response.status_code == 200, response.text
    officers = response.json()["officers"]
    assert [row["character"] for row in officers] == ["Boss-Goldleaf"]
    assert officers[0]["name"] == "Boss Goldleaf"
    assert officers[0]["rank_index"] == 1
    assert officers[0]["online"] is True


async def test_guild_officers_endpoint_falls_back_to_rank_zero_without_flags(
    member_client: AsyncTestClient, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    """Before any export has reported rank flags, only rank 0 (Guild Master) counts as an officer rank."""
    async with db_sessionmaker() as session:
        gm_char = WowCharacter(name="Founder", realm="Whitemane", key="founder-whitemane", source="import")
        officer_char = WowCharacter(name="Lieutenant", realm="Whitemane", key="lieutenant-whitemane", source="import")
        session.add_all([gm_char, officer_char])
        await session.flush()
        now = datetime.now(UTC)
        session.add_all(
            [
                GuildRosterSnapshot(
                    character_id=gm_char.id, rank="Guild Master", rank_index=0, level=60, last_seen_at=now
                ),
                GuildRosterSnapshot(
                    character_id=officer_char.id, rank="Officer", rank_index=1, level=60, last_seen_at=now
                ),
            ]
        )
        await session.commit()

    response = await member_client.get("/api/guild/officers")
    assert response.status_code == 200, response.text
    officers = response.json()["officers"]
    assert [row["character"] for row in officers] == ["Founder-Whitemane"]


# --- professions: upsert, recipes replaced wholesale -------------------------------------------------------------


async def test_professions_import_upserts_skill_and_replaces_recipes(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    await _login_officer(member_client, discord_state, discord_id=7003)
    payload = _base_payload(
        professions=[
            {
                "character": "Crafter-Whitemane",
                "profession": "Blacksmithing",
                "skill": 100,
                "max_skill": 150,
                "scanned_at": EXPORTED_AT,
                "recipes": [{"id": 2662, "name": "Copper Chain Pants", "item_id": 2852}],
            }
        ]
    )
    first = await member_client.post("/api/epgp/imports", json={"payload": _export_string(payload)})
    assert first.status_code == 200, first.text
    assert first.json()["professions"]["updated"] == 1

    payload2 = _base_payload(
        professions=[
            {
                "character": "Crafter-Whitemane",
                "profession": "Blacksmithing",
                "skill": 150,
                "max_skill": 150,
                "scanned_at": EXPORTED_AT + 100,
                "recipes": [{"id": 2663, "name": "Heavy Grinding Stone", "item_id": 2853}],
            }
        ]
    )
    second = await member_client.post("/api/epgp/imports", json={"payload": _export_string(payload2)})
    assert second.status_code == 200, second.text

    async with db_sessionmaker() as session:
        rows = (await session.execute(select(CharacterProfession))).scalars().all()
        assert len(rows) == 1
        assert rows[0].skill == 150

    response = await member_client.get("/api/guild/crafters", params={"q": "Heavy Grinding Stone"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body["results"]) == 1
    assert body["results"][0]["recipe_name"] == "Heavy Grinding Stone"
    assert body["results"][0]["crafters"][0]["character"] == "crafter-whitemane"
    # The old recipe was replaced, not accumulated.
    old = await member_client.get("/api/guild/crafters", params={"q": "Copper Chain Pants"})
    assert old.json()["results"] == []


async def test_crafters_search_matches_profession_substring(
    member_client: AsyncTestClient, discord_state: dict
) -> None:
    await _login_officer(member_client, discord_state, discord_id=7004)
    payload = _base_payload(
        professions=[
            {
                "character": "Tailor-Whitemane",
                "profession": "Tailoring",
                "skill": 50,
                "max_skill": 150,
                "scanned_at": EXPORTED_AT,
                "recipes": [{"id": 9001, "name": "Bolt of Linen Cloth", "item_id": 9002}],
            }
        ]
    )
    response = await member_client.post("/api/epgp/imports", json={"payload": _export_string(payload)})
    assert response.status_code == 200, response.text

    search = await member_client.get("/api/guild/crafters", params={"profession": "Tailoring"})
    assert search.status_code == 200, search.text
    assert any(row["profession"] == "Tailoring" for row in search.json()["professions"])


async def test_bot_crafters_route_matches_the_member_route(member_client: AsyncTestClient, discord_state: dict) -> None:
    await _login_officer(member_client, discord_state, discord_id=7005)
    payload = _base_payload(
        professions=[
            {
                "character": "Smith-Whitemane",
                "profession": "Blacksmithing",
                "skill": 100,
                "max_skill": 150,
                "scanned_at": EXPORTED_AT,
                "recipes": [{"id": 2662, "name": "Copper Chain Pants", "item_id": 2852}],
            }
        ]
    )
    import_response = await member_client.post("/api/epgp/imports", json={"payload": _export_string(payload)})
    assert import_response.status_code == 200, import_response.text

    member_route = await member_client.get("/api/guild/crafters", params={"q": "Copper Chain Pants"})
    bot_route = await member_client.get(
        f"/api/guilds/{GUILD_ID}/crafters", params={"q": "Copper Chain Pants"}, headers=BOT
    )

    assert bot_route.status_code == 200, bot_route.text
    assert bot_route.json() == member_route.json()


async def test_bot_crafters_route_requires_the_bot_key(member_client: AsyncTestClient) -> None:
    assert (await member_client.get(f"/api/guilds/{GUILD_ID}/crafters")).status_code == 401


async def test_bot_crafters_route_404s_for_another_guild(member_client: AsyncTestClient) -> None:
    response = await member_client.get(f"/api/guilds/{GUILD_ID + 1}/crafters", headers=BOT)
    assert response.status_code == 404


# --- signups: newest-wins, unlinked skipped -----------------------------------------------------------------------


async def test_signups_v2_newest_wins_and_unlinked_characters_are_skipped(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    from sidequest_common.models import GuildEvent

    async with db_sessionmaker() as session:
        event = GuildEvent(
            kind="raid", title="Signup Test Raid", location="", starts_at=datetime.now(UTC), status="scheduled"
        )
        session.add(event)
        await session.flush()
        member = Member(discord_id=7101, username="signuptester", is_guild_member=True)
        session.add(member)
        await session.flush()
        character = WowCharacter(
            name="Linked", realm="Whitemane", key="linked-whitemane", member_id=member.id, source="claim"
        )
        session.add(character)
        await session.commit()
        event_id, member_id = event.id, member.id

    await _login_officer(member_client, discord_state, discord_id=7102)
    now = datetime.now(UTC)
    older_at = int((now - timedelta(hours=2)).timestamp())
    stale_at = int((now - timedelta(hours=3)).timestamp())
    older = await member_client.post(
        "/api/epgp/imports",
        json={
            "payload": _export_string(
                _base_payload(
                    signups=[
                        {
                            "id": "su-1",
                            "event_id": str(event_id),
                            "character": "Linked-Whitemane",
                            "status": "signed",
                            "role": "tank",
                            "class": "warrior",
                            "at": older_at,
                        },
                        {
                            "id": "su-unlinked",
                            "event_id": str(event_id),
                            "character": "Nobody-Whitemane",
                            "status": "signed",
                            "at": older_at,
                        },
                    ]
                )
            )
        },
    )
    assert older.status_code == 200, older.text
    assert older.json()["signups"]["applied"] == 1
    assert older.json()["signups"]["unlinked"] == 1

    # A stale (older ``at``) re-send must not override the newer site/game state.
    stale = await member_client.post(
        "/api/epgp/imports",
        json={
            "payload": _export_string(
                _base_payload(
                    signups=[
                        {
                            "id": "su-1b",
                            "event_id": str(event_id),
                            "character": "Linked-Whitemane",
                            "status": "tentative",
                            "at": stale_at,
                        }
                    ]
                )
            )
        },
    )
    assert stale.status_code == 200, stale.text
    assert stale.json()["signups"]["skipped_older"] == 1

    async with db_sessionmaker() as session:
        from sidequest_common.models import EventSignup

        signup = (
            await session.execute(
                select(EventSignup).where(EventSignup.event_id == event_id, EventSignup.member_id == member_id)
            )
        ).scalar_one()
        assert signup.status == "signed"  # the stale update never applied


# --- bank: insert-only, deduped by id ------------------------------------------------------------------------------


async def test_bank_import_is_insert_only_deduped_by_id(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    await _login_officer(member_client, discord_state, discord_id=7201)
    row = {
        "id": "bank-1",
        "at": EXPORTED_AT,
        "character": "Banker-Whitemane",
        "kind": "deposit",
        "item_id": 2589,
        "item_name": "Linen Cloth",
        "count": 20,
        "money": 0,
        "tab": 1,
    }
    first = await member_client.post("/api/epgp/imports", json={"payload": _export_string(_base_payload(bank=[row]))})
    assert first.status_code == 200, first.text
    assert first.json()["bank"]["new"] == 1

    second = await member_client.post("/api/epgp/imports", json={"payload": _export_string(_base_payload(bank=[row]))})
    assert second.status_code == 200, second.text
    assert second.json()["bank"]["new"] == 0  # re-import is a no-op

    bank_page = await member_client.get("/api/guild/bank")
    assert bank_page.status_code == 200, bank_page.text
    assert len(bank_page.json()["rows"]) == 1


def _bank_row(row_id: str, at: int, **fields: object) -> dict:
    row: dict[str, object] = {
        "id": row_id,
        "at": at,
        "character": "Banker-Whitemane",
        "kind": "deposit",
        "item_id": 2589,
        "item_name": "|cffffffff|Hitem:2589::::::::60:::::|h[Linen Cloth]|h|r",
        "count": 20,
        "money": 0,
        "tab": 1,
    }
    row.update(fields)
    return row


async def _import_bank(client: AsyncTestClient, rows: list[dict], *, recorder: str = RECORDER) -> dict:
    response = await client.post(
        "/api/epgp/imports", json={"payload": _export_string(_base_payload(bank=rows, recorder=recorder))}
    )
    assert response.status_code == 200, response.text
    return response.json()["bank"]


async def test_bank_import_merges_the_same_game_row_sent_by_another_officer(
    member_client: AsyncTestClient, discord_state: dict
) -> None:
    await _login_officer(member_client, discord_state, discord_id=7211)
    # Officer A read two identical deposits made in the same hour; officer B read both 40 minutes later, so B's
    # addon estimated each row's time 40 minutes later and gave them different ids.
    a_rows = [_bank_row("bank-a1", EXPORTED_AT), _bank_row("bank-a2", EXPORTED_AT)]
    b_rows = [_bank_row("bank-b1", EXPORTED_AT + 2400), _bank_row("bank-b2", EXPORTED_AT + 2400)]
    assert await _import_bank(member_client, a_rows, recorder="Officera-Whitemane") == {"new": 2, "merged": 0}
    assert await _import_bank(member_client, b_rows, recorder="Officerb-Whitemane") == {"new": 0, "merged": 2}

    # B's third read: one more identical row three hours later is a new deposit, outside the two-hour match.
    later = [_bank_row("bank-b3", EXPORTED_AT + 3 * 3600)]
    assert await _import_bank(member_client, later, recorder="Officerb-Whitemane") == {"new": 1, "merged": 0}

    rows = (await member_client.get("/api/guild/bank")).json()["rows"]
    assert len(rows) == 3


async def test_bank_import_never_merges_one_officers_own_identical_rows(
    member_client: AsyncTestClient, discord_state: dict
) -> None:
    await _login_officer(member_client, discord_state, discord_id=7212)
    # The addon dedupes its own repeat captures, so a second identical deposit an hour later from the same officer
    # (a new id, sent in a later sync) is a real second deposit.
    assert await _import_bank(member_client, [_bank_row("bank-1", EXPORTED_AT)]) == {"new": 1, "merged": 0}
    assert await _import_bank(member_client, [_bank_row("bank-2", EXPORTED_AT + 3600)]) == {"new": 1, "merged": 0}


async def test_bank_contributors_add_up_each_players_characters_and_rank_by_value(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    async with db_sessionmaker() as session:
        member = Member(discord_id=7221, username="Hoarder", is_guild_member=True)
        session.add(member)
        await session.flush()
        session.add_all(
            [
                WowCharacter(
                    name="Mainy", realm="Whitemane", key="mainy-whitemane", member_id=member.id, source="claim"
                ),
                WowCharacter(name="Alty", realm="Whitemane", key="alty-whitemane", member_id=member.id, source="claim"),
                AuctionHousePriceRow(
                    house_id=110,
                    item_id=14047,
                    house_name="Alliance Auction House",
                    unit_price=1000,
                    quantity=50,
                    listings=1,
                    updated_at=datetime.now(UTC),
                ),
            ]
        )
        await session.commit()
        member_name = member.display_name

    await _login_officer(member_client, discord_state, discord_id=7222)
    runecloth = "|cffffffff|Hitem:14047::::::::60:::::|h[Runecloth]|h|r"
    await _import_bank(
        member_client,
        [
            # Hoarder, across two characters: 30 Runecloth (3g at AH) and 1g, minus a withdrawal and a repair.
            _bank_row("c1", EXPORTED_AT, character="Mainy-Whitemane", item_id=14047, item_name=runecloth, count=20),
            _bank_row(
                "c2", EXPORTED_AT - 86400, character="Alty-Whitemane", item_id=14047, item_name=runecloth, count=10
            ),
            _bank_row(
                "c3",
                EXPORTED_AT,
                character="Alty-Whitemane",
                kind="deposit_money",
                item_id=None,
                item_name=None,
                count=0,
                money=10000,
                tab=None,
            ),
            _bank_row(
                "c4",
                EXPORTED_AT,
                character="Mainy-Whitemane",
                kind="withdraw",
                item_id=14047,
                item_name=runecloth,
                count=4,
            ),
            _bank_row(
                "c5",
                EXPORTED_AT,
                character="Mainy-Whitemane",
                kind="repair",
                item_id=None,
                item_name=None,
                count=0,
                money=700,
                tab=None,
            ),
            # Unclaimed character: 3g of gold, no items. Ranks below Hoarder's 1g + 3g of cloth.
            _bank_row(
                "c6",
                EXPORTED_AT,
                character="Goldy-Whitemane",
                kind="deposit_money",
                item_id=None,
                item_name=None,
                count=0,
                money=30000,
                tab=None,
            ),
            # Lots of unpriced Linen: ranks last.
            _bank_row("c7", EXPORTED_AT, character="Linen-Whitemane", count=200),
            # Neither a tab move nor a tab purchase counts for anyone.
            _bank_row("c8", EXPORTED_AT, character="Mover-Whitemane", kind="move"),
            _bank_row(
                "c9",
                EXPORTED_AT,
                character="Buyer-Whitemane",
                kind="buy_tab",
                item_id=None,
                item_name=None,
                count=0,
                money=100000,
                tab=None,
            ),
        ],
    )

    response = await member_client.get("/api/guild/bank/contributors")
    assert response.status_code == 200, response.text
    body = response.json()
    assert [row["characters"] for row in body["rows"]] == [
        ["alty-whitemane", "mainy-whitemane"],
        ["goldy-whitemane"],
        ["linen-whitemane"],
    ]
    hoarder = body["rows"][0]
    assert hoarder["member_name"] == member_name
    assert (hoarder["gold_in"], hoarder["gold_out"], hoarder["repairs"]) == (10000, 0, 700)
    assert (hoarder["items_in"], hoarder["items_out"], hoarder["item_value"]) == (30, 4, 30000)
    assert hoarder["items"] == [{"item_id": 14047, "item_name": "Runecloth", "given": 30, "taken": 4}]
    assert body["rows"][1]["member_name"] is None
    assert body["since"] == datetime.fromtimestamp(EXPORTED_AT - 86400, tz=UTC).isoformat().replace("+00:00", "Z")


async def test_bank_contributors_is_members_only(client: AsyncTestClient) -> None:
    response = await client.get("/api/guild/bank/contributors")
    assert response.status_code == 401


# --- announcements: queue -> pending -> posted ----------------------------------------------------------------------


async def test_announcement_import_queues_for_bot_then_bot_marks_it_posted(
    member_client: AsyncTestClient, client: AsyncTestClient, discord_state: dict
) -> None:
    await _login_officer(member_client, discord_state, discord_id=7301)
    response = await member_client.post(
        "/api/epgp/imports",
        json={
            "payload": _export_string(
                _base_payload(
                    announcements=[
                        {
                            "id": "ann-1",
                            "text": "Flasks for Friday please",
                            "officer": RECORDER,
                            "at": EXPORTED_AT,
                            "discord": True,
                        }
                    ]
                )
            )
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["announcements"]["new"] == 1

    announcements_page = await member_client.get("/api/guild/announcements")
    assert announcements_page.status_code == 200, announcements_page.text
    items = announcements_page.json()["items"]
    assert len(items) == 1
    assert items[0]["posted_at"] is None
    announcement_id = items[0]["id"]

    from tests.conftest import GUILD_ID

    pending = await client.get(f"/api/guilds/{GUILD_ID}/announcements/pending")
    assert pending.status_code == 200, pending.text
    assert len(pending.json()["items"]) == 1
    assert pending.json()["items"][0]["id"] == announcement_id

    posted = await client.post(
        f"/api/guilds/{GUILD_ID}/announcements/{announcement_id}/posted", json={"message_id": 999}
    )
    assert posted.status_code == 200, posted.text

    pending_after = await client.get(f"/api/guilds/{GUILD_ID}/announcements/pending")
    assert pending_after.json()["items"] == []

    announcements_after = await member_client.get("/api/guild/announcements")
    assert announcements_after.json()["items"][0]["posted_at"] is not None


async def test_site_officer_announcement_appears_in_news(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    await _login_officer(member_client, discord_state, discord_id=7302)
    response = await member_client.post(
        "/api/guild/announcements", json={"text": "Raid moved to 8pm", "discord": False}
    )
    assert response.status_code == 201, response.text
    assert response.json()["source"] == "site"

    async with db_sessionmaker() as session:
        rows = (
            (await session.execute(select(GuildAnnouncement).where(GuildAnnouncement.source == "site"))).scalars().all()
        )
        assert len(rows) == 1
        news = (
            (await session.execute(select(GuildNewsEvent).where(GuildNewsEvent.kind == "announcement"))).scalars().all()
        )
        assert len(news) == 1


# --- recruits: upsert by id, votes upsert per officer -----------------------------------------------------------


async def test_recruits_import_upserts_and_votes_upsert_per_officer(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    await _login_officer(member_client, discord_state, discord_id=7401)
    base_recruit = {
        "id": "rec-1",
        "character": "Hopeful-Whitemane",
        "class": "mage",
        "status": "applicant",
        "note": "Found in LFG",
        "checklist": {"talked": True, "gear_check": False, "first_raid": False, "vouched": False},
        "votes": [{"officer": "Officer1-Whitemane", "vote": "yes", "at": EXPORTED_AT}],
        "at": EXPORTED_AT,
    }
    first = await member_client.post(
        "/api/epgp/imports", json={"payload": _export_string(_base_payload(recruits=[base_recruit]))}
    )
    assert first.status_code == 200, first.text
    assert first.json()["recruits"]["new"] == 1

    updated_recruit = dict(base_recruit)
    updated_recruit["status"] = "trial"
    updated_recruit["votes"] = [{"officer": "Officer1-Whitemane", "vote": "no", "at": EXPORTED_AT + 10}]
    second = await member_client.post(
        "/api/epgp/imports", json={"payload": _export_string(_base_payload(recruits=[updated_recruit]))}
    )
    assert second.status_code == 200, second.text
    assert second.json()["recruits"]["updated"] == 1

    async with db_sessionmaker() as session:
        recruit = (await session.execute(select(GuildRecruit).where(GuildRecruit.external_id == "rec-1"))).scalar_one()
        assert recruit.status == "trial"
        votes = (await session.execute(select(RecruitVote).where(RecruitVote.recruit_id == recruit.id))).scalars().all()
        assert len(votes) == 1  # upserted, not duplicated
        assert votes[0].vote == "no"

    recruits_list = await member_client.get("/api/epgp/recruits/")
    assert recruits_list.status_code == 200, recruits_list.text
    assert recruits_list.json()["recruits"][0]["status"] == "trial"


async def test_recruit_trial_sets_linked_members_raid_status(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    async with db_sessionmaker() as session:
        member = Member(discord_id=7501, username="futuretrial", is_guild_member=True)
        session.add(member)
        await session.flush()
        character = WowCharacter(
            name="Trialer", realm="Whitemane", key="trialer-whitemane", member_id=member.id, source="claim"
        )
        session.add(character)
        await session.commit()
        member_id = member.id

    await _login_officer(member_client, discord_state, discord_id=7502)
    response = await member_client.post(
        "/api/epgp/imports",
        json={
            "payload": _export_string(
                _base_payload(
                    recruits=[
                        {
                            "id": "rec-trial",
                            "character": "Trialer-Whitemane",
                            "status": "trial",
                            "at": EXPORTED_AT,
                        }
                    ]
                )
            )
        },
    )
    assert response.status_code == 200, response.text

    async with db_sessionmaker() as session:
        refreshed = await session.get(Member, member_id)
        assert refreshed is not None
        assert refreshed.raid_status == "trial"
        assert refreshed.trial_started_at is not None


# --- member notes: upsert, voiding is one-way ------------------------------------------------------------------


async def test_member_notes_import_voids_and_cannot_be_unvoided(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    await _login_officer(member_client, discord_state, discord_id=7601)
    note_row = {
        "id": "note-1",
        "character": "Healer-Whitemane",
        "note": "Prefers healing",
        "officer": RECORDER,
        "at": EXPORTED_AT,
        "voided": False,
    }
    first = await member_client.post(
        "/api/epgp/imports", json={"payload": _export_string(_base_payload(member_notes=[note_row]))}
    )
    assert first.status_code == 200, first.text
    assert first.json()["member_notes"]["new"] == 1

    voided_row = dict(note_row)
    voided_row["voided"] = True
    second = await member_client.post(
        "/api/epgp/imports", json={"payload": _export_string(_base_payload(member_notes=[voided_row]))}
    )
    assert second.status_code == 200, second.text
    assert second.json()["member_notes"]["voided"] == 1

    # A re-import after voiding must never un-void it.
    unvoid_attempt = dict(note_row)
    unvoid_attempt["voided"] = False
    third = await member_client.post(
        "/api/epgp/imports", json={"payload": _export_string(_base_payload(member_notes=[unvoid_attempt]))}
    )
    assert third.status_code == 200, third.text
    assert third.json()["member_notes"]["new"] == 0
    assert third.json()["member_notes"]["updated"] == 0
    assert third.json()["member_notes"]["voided"] == 0

    async with db_sessionmaker() as session:
        row = (await session.execute(select(MemberNote).where(MemberNote.external_id == "note-1"))).scalar_one()
        assert row.voided_at is not None

    notes_list = await member_client.get("/api/epgp/member-notes/")
    assert notes_list.status_code == 200, notes_list.text
    assert notes_list.json()["notes"][0]["voided"] is True


# --- game-import v2 shape -------------------------------------------------------------------------------------------


async def test_game_import_v2_shape_decodes_and_officer_part_present(
    member_client: AsyncTestClient, discord_state: dict
) -> None:
    await _login_officer(member_client, discord_state, discord_id=7701)
    response = await member_client.get("/api/epgp/game-import")
    assert response.status_code == 200, response.text
    payload_string = response.json()["payload"]
    decoded = json.loads(base64.b64decode(payload_string.removeprefix("SQI1:")))
    assert decoded["v"] == 2
    for key in ("members", "news", "sheets", "crafters", "recipe_names", "officer"):
        assert key in decoded
    assert set(decoded["officer"]) == {"recruits", "member_notes", "inactive", "unseen", "recruit_payouts"}


async def test_game_import_inactive_list_uses_battlenet_last_login(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    now = datetime.now(UTC)
    async with db_sessionmaker() as session:
        for discord_id, slug, last_login, item_level in (
            (7711, "recent-player", now - timedelta(days=1), 450),
            (7712, "gone-player", now - timedelta(days=40), None),
        ):
            member = Member(discord_id=discord_id, username=slug, is_guild_member=True)
            session.add(member)
            await session.flush()
            name, surname = slug.split("-")
            session.add(
                WowCharacter(
                    name=name.title(), realm="Whitemane", key=f"{name}-whitemane", member_id=member.id, slug=slug
                )
            )
            session.add(
                BattlenetCharacter(
                    slug=slug,
                    blizzard_id=discord_id,
                    name=name.title(),
                    surname=surname.title(),
                    level=60,
                    last_login_at=last_login,
                    item_level=item_level,
                )
            )
        await session.commit()
    await _login_officer(member_client, discord_state, discord_id=7710)

    response = await member_client.get("/api/epgp/game-import")
    assert response.status_code == 200, response.text
    decoded = json.loads(base64.b64decode(response.json()["payload"].removeprefix("SQI1:")))
    inactive = {row["name"]: row for row in decoded["officer"]["inactive"]}
    assert "recent-player" not in inactive
    assert inactive["gone-player"]["last_seen_at"] == int((now - timedelta(days=40)).timestamp())
    assert inactive["gone-player"]["level"] == 60
    characters_by_name = {
        character["name"]: character for member in decoded["members"] for character in member["characters"]
    }
    assert characters_by_name["recent-whitemane"]["item_level"] == 450
    assert characters_by_name["gone-whitemane"]["item_level"] is None


async def test_game_import_characters_carry_stored_battlenet_spec_professions_and_reputations(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    """A character with no addon data falls back to its stored Battle.net spec, professions and reputations;
    a character with no stored profile at all gets the defaults."""
    async with db_sessionmaker() as session:
        member = Member(discord_id=7721, username="profiled-player", is_guild_member=True)
        session.add(member)
        await session.flush()
        session.add(
            WowCharacter(
                name="Profiled", realm="Whitemane", key="profiled-whitemane", member_id=member.id, slug="profiled"
            )
        )
        session.add(
            WowCharacter(
                name="Unprofiled",
                realm="Whitemane",
                key="unprofiled-whitemane",
                member_id=member.id,
                slug="unprofiled",
            )
        )
        session.add(
            BattlenetCharacter(
                slug="profiled",
                blizzard_id=7721,
                name="Profiled",
                surname="Whitemane",
                level=60,
                spec="Fire",
                sheet={
                    "gear": [],
                    "stats": [],
                    "talents": [],
                    "professions": [
                        {"name": "Tailoring", "skill": 300, "max_skill": 300, "recipes": 0},
                        {"name": "Cooking", "skill": 150, "max_skill": 300, "recipes": 0},
                    ],
                    "reputations": [
                        {
                            "faction": "Argent Dawn",
                            "standing": "Neutral",
                            "value": 686,
                            "max": 3000,
                            "faction_id": 529,
                            "tier": 3,
                        }
                    ],
                    "recent_achievements": [],
                    "hunter_pets": [],
                    "mounts": 0,
                    "pets": 0,
                    "toys": 0,
                    "quests_completed": None,
                },
            )
        )
        await session.commit()
    await _login_officer(member_client, discord_state, discord_id=7720)

    response = await member_client.get("/api/epgp/game-import")
    assert response.status_code == 200, response.text
    decoded = json.loads(base64.b64decode(response.json()["payload"].removeprefix("SQI1:")))
    characters_by_name = {
        character["name"]: character for member in decoded["members"] for character in member["characters"]
    }
    profiled = characters_by_name["profiled-whitemane"]
    assert profiled["spec"] == "Fire"
    assert profiled["professions"] == [
        {"name": "Tailoring", "skill": 300, "max_skill": 300},
        {"name": "Cooking", "skill": 150, "max_skill": 300},
    ]
    assert profiled["reputations"] == [{"faction_id": 529, "standing": 4, "value": 686, "max": 3000}]
    unprofiled = characters_by_name["unprofiled-whitemane"]
    assert unprofiled["spec"] is None
    assert unprofiled["professions"] == []
    assert unprofiled["reputations"] == []


async def test_game_import_skips_reputation_lines_missing_faction_id(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    """A reputation line stored before ``faction_id``/``tier`` were added (older sheet) is left out of the import,
    rather than sent with a wrong standing."""
    async with db_sessionmaker() as session:
        member = Member(discord_id=7731, username="stale-sheet-player", is_guild_member=True)
        session.add(member)
        await session.flush()
        session.add(
            WowCharacter(
                name="Stalesheet", realm="Whitemane", key="stalesheet-whitemane", member_id=member.id, slug="stale"
            )
        )
        session.add(
            BattlenetCharacter(
                slug="stale",
                blizzard_id=7731,
                name="Stalesheet",
                surname="Whitemane",
                level=60,
                sheet={
                    "gear": [],
                    "stats": [],
                    "talents": [],
                    "professions": [],
                    "reputations": [{"faction": "Argent Dawn", "standing": "Neutral", "value": 686, "max": 3000}],
                    "recent_achievements": [],
                    "hunter_pets": [],
                    "mounts": 0,
                    "pets": 0,
                    "toys": 0,
                    "quests_completed": None,
                },
            )
        )
        await session.commit()
    await _login_officer(member_client, discord_state, discord_id=7730)

    response = await member_client.get("/api/epgp/game-import")
    assert response.status_code == 200, response.text
    decoded = json.loads(base64.b64decode(response.json()["payload"].removeprefix("SQI1:")))
    characters_by_name = {
        character["name"]: character for member in decoded["members"] for character in member["characters"]
    }
    assert characters_by_name["stalesheet-whitemane"]["reputations"] == []


async def test_game_import_unseen_member_is_not_listed_inactive(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    """A member with no roster sweep, Battle.net login, or raid presence at all is "unseen", not "inactive":
    inactivity shouldn't hinge on data that was never collected."""
    async with db_sessionmaker() as session:
        member = Member(discord_id=7713, username="never-recorded", is_guild_member=True)
        session.add(member)
        await session.flush()
        session.add(
            WowCharacter(
                name="Neverrecorded",
                realm="Whitemane",
                key="neverrecorded-whitemane",
                member_id=member.id,
                slug="never-recorded",
            )
        )
        await session.commit()
    await _login_officer(member_client, discord_state, discord_id=7710)

    response = await member_client.get("/api/epgp/game-import")
    assert response.status_code == 200, response.text
    decoded = json.loads(base64.b64decode(response.json()["payload"].removeprefix("SQI1:")))
    inactive_names = {row["name"] for row in decoded["officer"]["inactive"]}
    unseen_names = {row["name"] for row in decoded["officer"]["unseen"]}
    assert "never-recorded" not in inactive_names
    assert "never-recorded" in unseen_names


async def test_game_import_no_raids_held_does_not_flag_inactive(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    """A member recently swept by the roster addon isn't flagged inactive just because the guild hasn't raided."""
    now = datetime.now(UTC)
    async with db_sessionmaker() as session:
        member = Member(discord_id=7714, username="fresh-sweep", is_guild_member=True)
        session.add(member)
        await session.flush()
        character = WowCharacter(
            name="Freshsweep",
            realm="Whitemane",
            key="freshsweep-whitemane",
            member_id=member.id,
            slug="fresh-sweep",
        )
        session.add(character)
        await session.flush()
        session.add(
            GuildRosterSnapshot(
                character_id=character.id,
                rank="Member",
                rank_index=3,
                level=45,
                zone="",
                last_seen_at=now - timedelta(days=1),
            )
        )
        await session.commit()
    await _login_officer(member_client, discord_state, discord_id=7710)

    response = await member_client.get("/api/epgp/game-import")
    assert response.status_code == 200, response.text
    decoded = json.loads(base64.b64decode(response.json()["payload"].removeprefix("SQI1:")))
    inactive_names = {row["name"] for row in decoded["officer"]["inactive"]}
    unseen_names = {row["name"] for row in decoded["officer"]["unseen"]}
    assert "fresh-sweep" not in inactive_names
    assert "fresh-sweep" not in unseen_names


async def test_game_import_recent_raid_presence_counts_as_seen(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    """A member with no roster sweep or Battle.net login, but a recent raid presence, is counted as seen."""
    now = datetime.now(UTC)
    async with db_sessionmaker() as session:
        member = Member(discord_id=7715, username="raider-only", is_guild_member=True)
        session.add(member)
        await session.flush()
        character = WowCharacter(
            name="Raideronly",
            realm="Whitemane",
            key="raideronly-whitemane",
            member_id=member.id,
            slug="raider-only",
        )
        session.add(character)
        session_row = RaidSession(
            external_id="session-1",
            instance_name="Blackwing Lair",
            instance_id=469,
            difficulty_id=1,
            size=40,
            recorder=RECORDER,
            started_at=now - timedelta(days=2, hours=3),
            ended_at=now - timedelta(days=2),
        )
        session.add(session_row)
        await session.flush()
        session.add(
            SessionCharacterPresence(
                session_id=session_row.id,
                character_id=character.id,
                first_seen=now - timedelta(days=2, hours=3),
                last_seen=now - timedelta(days=2),
                standby=False,
            )
        )
        await session.commit()
    await _login_officer(member_client, discord_state, discord_id=7710)

    response = await member_client.get("/api/epgp/game-import")
    assert response.status_code == 200, response.text
    decoded = json.loads(base64.b64decode(response.json()["payload"].removeprefix("SQI1:")))
    inactive_names = {row["name"] for row in decoded["officer"]["inactive"]}
    unseen_names = {row["name"] for row in decoded["officer"]["unseen"]}
    assert "raider-only" not in inactive_names
    assert "raider-only" not in unseen_names


async def test_game_import_requires_officer(member_client: AsyncTestClient, discord_state: dict) -> None:
    await login_as(member_client, discord_state, discord_id=7702, roles=[])
    response = await member_client.get("/api/epgp/game-import")
    assert response.status_code == 403


# --- roster endpoint: alts grouped under their main ----------------------------------------------------------------


async def test_guild_roster_endpoint_groups_alts_under_their_linked_member(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    async with db_sessionmaker() as session:
        member = Member(discord_id=7801, username="mainandalt", is_guild_member=True)
        session.add(member)
        await session.flush()
        main_char = WowCharacter(
            name="Main",
            realm="Whitemane",
            key="main-whitemane",
            member_id=member.id,
            is_main=True,
            source="claim",
            surname="Steelheart",
            slug="main-steelheart",
        )
        alt_char = WowCharacter(
            name="Alt",
            realm="Whitemane",
            key="alt-whitemane",
            member_id=member.id,
            is_main=False,
            source="claim",
            surname="Steelheart",
            slug="alt-steelheart",
        )
        session.add_all([main_char, alt_char])
        await session.flush()
        now = datetime.now(UTC)
        session.add_all(
            [
                GuildRosterSnapshot(
                    character_id=main_char.id,
                    rank="Officer",
                    rank_index=1,
                    level=60,
                    zone="Orgrimmar",
                    last_seen_at=now,
                ),
                GuildRosterSnapshot(
                    character_id=alt_char.id, rank="Officer", rank_index=1, level=40, zone="Orgrimmar", last_seen_at=now
                ),
            ]
        )
        await session.commit()

    await login_as(member_client, discord_state, discord_id=7802, roles=[])
    response = await member_client.get("/api/guild/roster")
    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body["members"]) == 1
    row = body["members"][0]
    assert row["main"] == "Main Steelheart"
    assert {c["name"] for c in row["characters"]} == {"Main Steelheart", "Alt Steelheart"}
    assert body["unlinked"] == []


# --- roster/crafters/market: a guild member's sync token works the same as their session --------------------------


async def test_roster_crafters_market_accept_a_member_sync_token(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    token = await _create_member_sync_token(member_client, discord_state, discord_id=7810)
    async with db_sessionmaker() as session:
        member = (await session.execute(select(Member).where(Member.discord_id == 7810))).scalar_one()
        session.add(WowCharacter(name="Tokroster", realm="Whitemane", key="tokroster-whitemane", member_id=member.id))
        await session.commit()

    headers = {"Authorization": f"Bearer {token}"}
    roster = await member_client.get("/api/guild/roster", headers=headers)
    assert roster.status_code == 200, roster.text
    crafters = await member_client.get("/api/guild/crafters", headers=headers)
    assert crafters.status_code == 200, crafters.text
    market = await member_client.get("/api/guild/market", headers=headers)
    assert market.status_code == 200, market.text


async def test_roster_crafters_market_reject_a_non_member_sync_token(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    token = await _create_member_sync_token(member_client, discord_state, discord_id=7811)
    async with db_sessionmaker() as session:
        member = (await session.execute(select(Member).where(Member.discord_id == 7811))).scalar_one()
        member.is_guild_member = False
        await session.commit()

    headers = {"Authorization": f"Bearer {token}"}
    assert (await member_client.get("/api/guild/roster", headers=headers)).status_code == 403
    assert (await member_client.get("/api/guild/crafters", headers=headers)).status_code == 403
    assert (await member_client.get("/api/guild/market", headers=headers)).status_code == 403


async def test_roster_crafters_market_reject_an_unknown_sync_token(member_client: AsyncTestClient) -> None:
    headers = {"Authorization": "Bearer sqs_not-a-real-token"}
    assert (await member_client.get("/api/guild/roster", headers=headers)).status_code == 401
    assert (await member_client.get("/api/guild/crafters", headers=headers)).status_code == 401
    assert (await member_client.get("/api/guild/market", headers=headers)).status_code == 401


# --- enum validation: bad recruit status/vote/bank kind are rejected -----------------------------------------------


async def test_import_rejects_unknown_recruit_status(member_client: AsyncTestClient, discord_state: dict) -> None:
    await _login_officer(member_client, discord_state, discord_id=7901)
    bad_recruit = {
        "id": "rec-bad",
        "character": "Hopeful-Whitemane",
        "status": "banned",
        "at": EXPORTED_AT,
    }
    response = await member_client.post(
        "/api/epgp/imports", json={"payload": _export_string(_base_payload(recruits=[bad_recruit]))}
    )
    assert response.status_code == 400, response.text


async def test_import_rejects_unknown_recruit_vote(member_client: AsyncTestClient, discord_state: dict) -> None:
    await _login_officer(member_client, discord_state, discord_id=7902)
    bad_recruit = {
        "id": "rec-bad-vote",
        "character": "Hopeful-Whitemane",
        "status": "applicant",
        "votes": [{"officer": "Officer1-Whitemane", "vote": "maybe", "at": EXPORTED_AT}],
        "at": EXPORTED_AT,
    }
    response = await member_client.post(
        "/api/epgp/imports", json={"payload": _export_string(_base_payload(recruits=[bad_recruit]))}
    )
    assert response.status_code == 400, response.text


async def test_import_rejects_unknown_bank_kind(member_client: AsyncTestClient, discord_state: dict) -> None:
    await _login_officer(member_client, discord_state, discord_id=7903)
    bad_row = {
        "id": "bank-bad",
        "at": EXPORTED_AT,
        "character": "Banker-Whitemane",
        "kind": "teleport",
        "count": 1,
    }
    response = await member_client.post(
        "/api/epgp/imports", json={"payload": _export_string(_base_payload(bank=[bad_row]))}
    )
    assert response.status_code == 400, response.text


async def test_update_recruit_rejects_unknown_status(member_client: AsyncTestClient, discord_state: dict) -> None:
    await _login_officer(member_client, discord_state, discord_id=7904)
    import_response = await member_client.post(
        "/api/epgp/imports",
        json={
            "payload": _export_string(
                _base_payload(
                    recruits=[
                        {
                            "id": "rec-http",
                            "character": "Hopeful-Whitemane",
                            "status": "applicant",
                            "at": EXPORTED_AT,
                        }
                    ]
                )
            )
        },
    )
    assert import_response.status_code == 200, import_response.text
    recruits_list = await member_client.get("/api/epgp/recruits/")
    recruit_id = recruits_list.json()["recruits"][0]["id"]

    response = await member_client.put(f"/api/epgp/recruits/{recruit_id}", json={"status": "banned"})
    assert response.status_code == 400, response.text


async def test_add_recruit_vote_rejects_unknown_vote(member_client: AsyncTestClient, discord_state: dict) -> None:
    await _login_officer(member_client, discord_state, discord_id=7905)
    import_response = await member_client.post(
        "/api/epgp/imports",
        json={
            "payload": _export_string(
                _base_payload(
                    recruits=[
                        {
                            "id": "rec-http-vote",
                            "character": "Hopeful-Whitemane",
                            "status": "applicant",
                            "at": EXPORTED_AT,
                        }
                    ]
                )
            )
        },
    )
    assert import_response.status_code == 200, import_response.text
    recruits_list = await member_client.get("/api/epgp/recruits/")
    recruit_id = recruits_list.json()["recruits"][0]["id"]

    response = await member_client.post(f"/api/epgp/recruits/{recruit_id}/votes", json={"vote": "maybe"})
    assert response.status_code == 400, response.text


# --- real addon fixture: the game's uppercase class tokens and Lua's absent (not null) keys ---------------------


async def test_real_addon_v2_fixture_imports_every_section_and_is_idempotent(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    raw_text = (FIXTURES_DIR / "export_v2.txt").read_text()
    payload = json.loads(base64.b64decode(raw_text.strip().removeprefix("SQX1:")))
    roster_members = (payload.get("roster") or {}).get("members", [])
    assert roster_members, "the fixture must carry a roster"
    await _login_officer(member_client, discord_state, discord_id=6801)

    first = await member_client.post("/api/epgp/imports", json={"payload": raw_text})
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["roster"]["updated"] == len(roster_members)
    assert body["professions"]["updated"] == len(payload.get("professions", []))
    assert body["announcements"]["new"] == len(payload.get("announcements", []))
    assert body["bank"]["new"] == len(payload.get("bank", []))

    async with db_sessionmaker() as session:
        first_member = roster_members[0]
        character = (
            await session.execute(select(WowCharacter).where(WowCharacter.key == first_member["character"].lower()))
        ).scalar_one()
    assert character.wow_class == first_member["class"].lower()

    second = await member_client.post("/api/epgp/imports", json={"payload": raw_text})
    assert second.status_code == 200, second.text
    assert second.json()["announcements"]["new"] == 0
    assert second.json()["bank"]["new"] == 0
