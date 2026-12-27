"""Battleground import (``SQX1:`` ``battlegrounds`` section) and the members-only ``/api/pvp/*`` routes.

See ``local://phase6-contract.md``.
"""

import base64
import json
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING
from uuid import uuid4

from sqlalchemy import select

from sidequest_common.models import BattlegroundMatch, BattlegroundScore, WowCharacter
from tests.unit.api.conftest import OFFICER_ROLE_ID, login_as

if TYPE_CHECKING:
    from litestar.testing import AsyncTestClient
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

RECORDER = "Officername-Whitemane"
EXPORTED_AT = 1793912345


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
        "battlegrounds": [],
    }
    payload.update(overrides)
    return payload


def _match(
    *,
    match_id: str = "Zach-1793912345",
    ended_at: int = 1793912345,
    instance_id: int = 489,
    players: list[dict] | None = None,
    winner: str | None = "alliance",
    my_faction: str = "alliance",
    duration: int = 900,
    map_name: str = "Warsong Gulch",
) -> dict:
    return {
        "id": match_id,
        "map": map_name,
        "instance_id": instance_id,
        "ended_at": ended_at,
        "duration": duration,
        "winner": winner,
        "my_faction": my_faction,
        "players": players or [],
    }


def _player(
    name: str = "Zach", faction: str = "alliance", wow_class: str | None = "WARRIOR", **overrides: object
) -> dict:
    data: dict[str, object] = {
        "name": name,
        "faction": faction,
        "race": "Dwarf",
        "class": wow_class,
        "killing_blows": 3,
        "honorable_kills": 12,
        "deaths": 2,
        "honor_gained": 140,
        "damage_done": 45000,
        "healing_done": 1200,
    }
    data.update(overrides)
    return data


async def _login_officer(client: AsyncTestClient, discord_state: dict, *, discord_id: int = 100) -> None:
    response = await login_as(client, discord_state, discord_id=discord_id, roles=[OFFICER_ROLE_ID])
    assert response.status_code == 302, response.text


async def _seed_match(
    session: AsyncSession,
    *,
    external_id: str,
    ended_at: datetime,
    instance_id: int = 489,
    winner: str | None = "alliance",
    guild_faction: str = "alliance",
    recorder: str = RECORDER,
    map_name: str = "Warsong Gulch",
    duration: int = 900,
) -> BattlegroundMatch:
    match = BattlegroundMatch(
        external_id=external_id,
        map=map_name,
        instance_id=instance_id,
        ended_at=ended_at,
        duration=duration,
        winner=winner,
        guild_faction=guild_faction,
        recorder=recorder,
    )
    session.add(match)
    await session.flush()
    return match


def _score(
    match: BattlegroundMatch,
    *,
    name: str,
    faction: str = "alliance",
    character_id: object = None,
    wow_class: str | None = "warrior",
    killing_blows: int = 0,
    honorable_kills: int = 0,
    deaths: int = 0,
    honor_gained: int = 0,
    damage_done: int = 0,
    healing_done: int = 0,
) -> BattlegroundScore:
    return BattlegroundScore(
        match_id=match.id,
        character_id=character_id,
        name=name,
        faction=faction,
        race="Dwarf",
        wow_class=wow_class,
        killing_blows=killing_blows,
        honorable_kills=honorable_kills,
        deaths=deaths,
        honor_gained=honor_gained,
        damage_done=damage_done,
        healing_done=healing_done,
    )


# --- import: new, duplicate, merge --------------------------------------------------------------------------------


async def test_import_battleground_creates_match_and_scores(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    await _login_officer(member_client, discord_state, discord_id=8001)
    payload = _base_payload(battlegrounds=[_match(players=[_player()])])
    response = await member_client.post("/api/epgp/imports", json={"payload": _export_string(payload)})
    assert response.status_code == 200, response.text
    assert response.json()["battlegrounds"] == {"new": 1, "merged": 0}
    async with db_sessionmaker() as session:
        match = (await session.execute(select(BattlegroundMatch))).scalar_one()
        assert match.external_id == "Zach-1793912345"
        assert match.map == "Warsong Gulch"
        assert match.recorder == RECORDER
        scores = (await session.execute(select(BattlegroundScore))).scalars().all()
        assert len(scores) == 1
        assert scores[0].name == "Zach"


async def test_import_battleground_is_idempotent_by_external_id(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    await _login_officer(member_client, discord_state, discord_id=8002)
    payload = _base_payload(battlegrounds=[_match(players=[_player()])])
    first = await member_client.post("/api/epgp/imports", json={"payload": _export_string(payload)})
    assert first.json()["battlegrounds"] == {"new": 1, "merged": 0}
    second = await member_client.post("/api/epgp/imports", json={"payload": _export_string(payload)})
    assert second.json()["battlegrounds"] == {"new": 0, "merged": 0}
    async with db_sessionmaker() as session:
        count = len((await session.execute(select(BattlegroundMatch))).scalars().all())
        assert count == 1


async def test_import_battleground_merges_another_members_recording_within_window(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    await _login_officer(member_client, discord_state, discord_id=8003)
    first_payload = _base_payload(
        battlegrounds=[_match(match_id="Zach-1793912345", ended_at=1793912345, players=[_player()])]
    )
    first = await member_client.post("/api/epgp/imports", json={"payload": _export_string(first_payload)})
    assert first.json()["battlegrounds"] == {"new": 1, "merged": 0}
    second_payload = _base_payload(
        battlegrounds=[_match(match_id="Other-1793912400", ended_at=1793912345 + 119, players=[_player(name="Other")])]
    )
    second = await member_client.post("/api/epgp/imports", json={"payload": _export_string(second_payload)})
    assert second.json()["battlegrounds"] == {"new": 0, "merged": 1}
    async with db_sessionmaker() as session:
        matches = (await session.execute(select(BattlegroundMatch))).scalars().all()
        assert len(matches) == 1
        scores = (await session.execute(select(BattlegroundScore))).scalars().all()
        assert len(scores) == 1  # the merged recording's scoreboard is not stored


async def test_import_battleground_is_new_outside_the_merge_window_or_different_instance(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    await _login_officer(member_client, discord_state, discord_id=8004)
    first_payload = _base_payload(
        battlegrounds=[_match(match_id="A-1", ended_at=1793912345, instance_id=489, players=[_player()])]
    )
    await member_client.post("/api/epgp/imports", json={"payload": _export_string(first_payload)})
    far_payload = _base_payload(
        battlegrounds=[
            _match(match_id="B-1", ended_at=1793912345 + 121, instance_id=489, players=[_player(name="Other")])
        ]
    )
    far = await member_client.post("/api/epgp/imports", json={"payload": _export_string(far_payload)})
    assert far.json()["battlegrounds"] == {"new": 1, "merged": 0}
    different_instance_payload = _base_payload(
        battlegrounds=[_match(match_id="C-1", ended_at=1793912345, instance_id=490, players=[_player(name="Third")])]
    )
    different = await member_client.post(
        "/api/epgp/imports", json={"payload": _export_string(different_instance_payload)}
    )
    assert different.json()["battlegrounds"] == {"new": 1, "merged": 0}
    async with db_sessionmaker() as session:
        count = len((await session.execute(select(BattlegroundMatch))).scalars().all())
        assert count == 3


# --- import: class mapping, character linking ---------------------------------------------------------------------


async def test_import_battleground_lowercases_valid_class_and_nulls_invalid(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    await _login_officer(member_client, discord_state, discord_id=8005)
    payload = _base_payload(
        battlegrounds=[
            _match(
                players=[
                    _player(name="Valid", wow_class="WARRIOR"),
                    _player(name="Invalid", wow_class="NOTACLASS"),
                    _player(name="Missing", wow_class=None),
                ]
            )
        ]
    )
    response = await member_client.post("/api/epgp/imports", json={"payload": _export_string(payload)})
    assert response.status_code == 200, response.text
    async with db_sessionmaker() as session:
        scores = {s.name: s for s in (await session.execute(select(BattlegroundScore))).scalars().all()}
        assert scores["Valid"].wow_class == "warrior"
        assert scores["Invalid"].wow_class is None
        assert scores["Missing"].wow_class is None


async def test_single_name_import_links_only_an_unambiguous_character(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    await _login_officer(member_client, discord_state)
    async with db_sessionmaker() as session:
        unique = WowCharacter(name="Zach", realm="Whitemane", key="zach-whitemane")
        session.add_all(
            [
                unique,
                WowCharacter(name="Dup", realm="Whitemane", key="dup-whitemane"),
                WowCharacter(name="Dup", realm="Other", key="dup-other"),
            ]
        )
        await session.commit()
    payload = _base_payload(battlegrounds=[_match(players=[_player(name="zach"), _player(name="Dup")])])
    response = await member_client.post("/api/epgp/imports", json={"payload": _export_string(payload)})
    assert response.status_code == 200, response.text
    async with db_sessionmaker() as session:
        rows = await session.execute(select(BattlegroundScore.name, BattlegroundScore.character_id))
        assert {row.name: row.character_id for row in rows} == {"zach": unique.id, "Dup": None}


async def test_historical_score_resolves_full_name_without_a_new_upload(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    async with db_sessionmaker() as session:
        match = await _seed_match(
            session, external_id="Legs-123", ended_at=datetime.now(UTC), recorder="Legs-Behindhead"
        )
        session.add_all(
            [
                _score(match, name="Legs Behindhead", honorable_kills=22),
                _score(match, name="Legs Elsewhere", honorable_kills=33),
                _score(match, name="Other Nick", honorable_kills=11),
                _score(match, name="Same Slug", honorable_kills=44),
                WowCharacter(name="Legs", realm="", key="legs-behindhead", slug="legs-behindhead"),
                WowCharacter(name="Other", realm="Forever", key="other-forever", slug="other-nick"),
                WowCharacter(name="Same", realm="One", key="same-one", slug="same-slug"),
                WowCharacter(name="Same", realm="Two", key="same-two", slug="same-slug"),
            ]
        )
        await session.commit()
    await login_as(member_client, discord_state, discord_id=8121)
    history = (await member_client.get("/api/pvp/matches")).json()
    assert history["matches"][0]["guild_players"] == ["Legs", "Other"]
    detail = (await member_client.get(f"/api/pvp/matches/{match.id}")).json()
    assert detail["guild_players"] == ["Legs", "Other"]
    assert [p["character_slug"] for p in detail["players"] if p["guild_member"]] == ["legs-behindhead", "other-nick"]
    boards = (await member_client.get("/api/pvp/boards")).json()
    assert [(e["name"], e["value"]) for e in boards["honorable_kills"]] == [("Legs", 22), ("Other", 11)]
    runs = (await member_client.get("/api/characters/legs-behindhead/history")).json()
    assert [r["match_id"] for r in runs] == [str(match.id)]


async def test_import_battleground_links_to_guild_character_by_space_joined_name(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    """Forever's live scoreboard sends ``First Surname`` (a space, not a dash); the key resolver must match it."""
    await _login_officer(member_client, discord_state, discord_id=8006)
    async with db_sessionmaker() as session:
        character = WowCharacter(name="Legs", surname="Behindhead", realm="", key="legs-behindhead", source="import")
        session.add(character)
        await session.commit()
        character_id = character.id
    payload = _base_payload(battlegrounds=[_match(players=[_player(name="Legs Behindhead")])])
    response = await member_client.post("/api/epgp/imports", json={"payload": _export_string(payload)})
    assert response.status_code == 200, response.text
    async with db_sessionmaker() as session:
        score = (await session.execute(select(BattlegroundScore))).scalar_one()
        assert score.character_id == character_id


async def test_import_battleground_links_to_guild_character_by_dash_joined_casefolded_name(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    await _login_officer(member_client, discord_state, discord_id=8008)
    async with db_sessionmaker() as session:
        character = WowCharacter(name="Zach", surname="Vex", realm="", key="zach-vex", source="import")
        session.add(character)
        await session.commit()
        character_id = character.id
    payload = _base_payload(battlegrounds=[_match(players=[_player(name="zach-VEX")])])
    response = await member_client.post("/api/epgp/imports", json={"payload": _export_string(payload)})
    assert response.status_code == 200, response.text
    async with db_sessionmaker() as session:
        score = (await session.execute(select(BattlegroundScore))).scalar_one()
        assert score.character_id == character_id


async def test_import_battleground_does_not_link_a_non_guild_name(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    await _login_officer(member_client, discord_state, discord_id=8007)
    async with db_sessionmaker() as session:
        session.add(WowCharacter(name="Dup", surname="One", realm="", key="dup-one", source="import"))
        await session.commit()
    payload = _base_payload(battlegrounds=[_match(players=[_player(name="Dup Two")])])
    response = await member_client.post("/api/epgp/imports", json={"payload": _export_string(payload)})
    assert response.status_code == 200, response.text
    async with db_sessionmaker() as session:
        score = (await session.execute(select(BattlegroundScore))).scalar_one()
        assert score.character_id is None


async def test_import_battleground_does_not_credit_recorder_absent_from_scoreboard(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    """The recorder may be exporting an alt's match; no synthetic row is ever added for the recorder's name."""
    await _login_officer(member_client, discord_state, discord_id=8009)
    async with db_sessionmaker() as session:
        session.add(WowCharacter(name="Legs", surname="Behindhead", realm="", key="legs-behindhead", source="import"))
        await session.commit()
    payload = _base_payload(recorder="Legs-Behindhead", battlegrounds=[_match(players=[_player(name="Someone Else")])])
    response = await member_client.post("/api/epgp/imports", json={"payload": _export_string(payload)})
    assert response.status_code == 200, response.text
    async with db_sessionmaker() as session:
        scores = (await session.execute(select(BattlegroundScore))).scalars().all()
        assert [s.name for s in scores] == ["Someone Else"]


async def test_import_battleground_relinks_past_unmatched_rows_on_reimport(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    """A row a previous (buggy) import left unlinked gets linked the next time the same match is re-exported."""
    await _login_officer(member_client, discord_state, discord_id=8010)
    async with db_sessionmaker() as session:
        match = await _seed_match(session, external_id="Legs-1793912345", ended_at=datetime(2026, 1, 1, tzinfo=UTC))
        session.add(_score(match, name="Legs Behindhead", character_id=None))
        character = WowCharacter(name="Legs", surname="Behindhead", realm="", key="legs-behindhead", source="import")
        session.add(character)
        await session.commit()
        character_id = character.id
    payload = _base_payload(
        battlegrounds=[_match(match_id="Legs-1793912345", players=[_player(name="Legs Behindhead")])]
    )
    response = await member_client.post("/api/epgp/imports", json={"payload": _export_string(payload)})
    assert response.status_code == 200, response.text
    assert response.json()["battlegrounds"] == {"new": 0, "merged": 0}
    async with db_sessionmaker() as session:
        score = (await session.execute(select(BattlegroundScore))).scalar_one()
        assert score.character_id == character_id


async def test_import_battleground_relinks_past_unmatched_rows_on_merge(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    """The merge path (another member's recording of the same match) also relinks the stored row."""
    await _login_officer(member_client, discord_state, discord_id=8011)
    async with db_sessionmaker() as session:
        match = await _seed_match(
            session, external_id="Legs-1793912345", ended_at=datetime.fromtimestamp(1793912345, tz=UTC)
        )
        session.add(_score(match, name="Legs Behindhead", character_id=None))
        character = WowCharacter(name="Legs", surname="Behindhead", realm="", key="legs-behindhead", source="import")
        session.add(character)
        await session.commit()
        character_id = character.id
    payload = _base_payload(
        battlegrounds=[
            _match(match_id="Other-1793912400", ended_at=1793912345 + 60, players=[_player(name="Legs Behindhead")])
        ]
    )
    response = await member_client.post("/api/epgp/imports", json={"payload": _export_string(payload)})
    assert response.status_code == 200, response.text
    assert response.json()["battlegrounds"] == {"new": 0, "merged": 1}
    async with db_sessionmaker() as session:
        score = (await session.execute(select(BattlegroundScore))).scalar_one()
        assert score.character_id == character_id


async def test_import_battleground_does_not_relink_an_already_linked_row(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    """A row already linked (e.g. by an officer) keeps its ``character_id``; relinking never overwrites it."""
    await _login_officer(member_client, discord_state, discord_id=8012)
    async with db_sessionmaker() as session:
        other = WowCharacter(name="Other", surname="One", realm="", key="other-one", source="import")
        session.add(other)
        await session.flush()
        match = await _seed_match(session, external_id="Legs-1793912345", ended_at=datetime(2026, 1, 1, tzinfo=UTC))
        session.add(_score(match, name="Legs Behindhead", character_id=other.id))
        session.add(WowCharacter(name="Legs", surname="Behindhead", realm="", key="legs-behindhead", source="import"))
        await session.commit()
        other_id = other.id
    payload = _base_payload(
        battlegrounds=[_match(match_id="Legs-1793912345", players=[_player(name="Legs Behindhead")])]
    )
    response = await member_client.post("/api/epgp/imports", json={"payload": _export_string(payload)})
    assert response.status_code == 200, response.text
    async with db_sessionmaker() as session:
        score = (await session.execute(select(BattlegroundScore))).scalar_one()
        assert score.character_id == other_id


# --- routes: auth ---------------------------------------------------------------------------------------------


async def test_pvp_matches_requires_sign_in(member_client: AsyncTestClient) -> None:
    assert (await member_client.get("/api/pvp/matches")).status_code == 401


async def test_pvp_matches_requires_membership(member_client: AsyncTestClient, discord_state: dict) -> None:
    await login_as(member_client, discord_state, discord_id=8101, is_guild_member=False)
    assert (await member_client.get("/api/pvp/matches")).status_code == 403


async def test_pvp_boards_requires_sign_in(member_client: AsyncTestClient) -> None:
    assert (await member_client.get("/api/pvp/boards")).status_code == 401


async def test_pvp_match_detail_requires_sign_in(member_client: AsyncTestClient) -> None:
    assert (await member_client.get(f"/api/pvp/matches/{uuid4()}")).status_code == 401


# --- routes: paging, 404, match detail shape -----------------------------------------------------------------------


async def test_pvp_matches_pages_newest_first(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    base = datetime(2026, 1, 1, tzinfo=UTC)
    async with db_sessionmaker() as session:
        for i in range(30):
            await _seed_match(session, external_id=f"m-{i}", ended_at=base + timedelta(minutes=i))
        await session.commit()
    await login_as(member_client, discord_state, discord_id=8102)
    first_page = await member_client.get("/api/pvp/matches", params={"page": 1})
    assert first_page.status_code == 200, first_page.text
    first_body = first_page.json()
    assert first_body["page"] == 1
    assert first_body["page_count"] == 2
    assert len(first_body["matches"]) == 25
    assert first_body["matches"][0]["ended_at"].startswith("2026-01-01T00:29")  # newest (i=29) first
    second_page = await member_client.get("/api/pvp/matches", params={"page": 2})
    second_body = second_page.json()
    assert len(second_body["matches"]) == 5


async def test_pvp_match_detail_404_for_unknown_id(member_client: AsyncTestClient, discord_state: dict) -> None:
    await login_as(member_client, discord_state, discord_id=8103)
    response = await member_client.get(f"/api/pvp/matches/{uuid4()}")
    assert response.status_code == 404


async def test_pvp_match_detail_includes_full_scoreboard_and_guild_players(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    async with db_sessionmaker() as session:
        character = WowCharacter(
            name="Zach", realm="Whitemane", key="zach-whitemane", source="import", slug="zach-whitemane"
        )
        session.add(character)
        await session.flush()
        match = await _seed_match(
            session,
            external_id="detail-1",
            ended_at=datetime(2026, 1, 1, tzinfo=UTC),
            winner="alliance",
            guild_faction="alliance",
        )
        session.add_all(
            [
                _score(match, name="Zach", faction="alliance", character_id=character.id, honorable_kills=20),
                _score(match, name="Enemy", faction="horde", honorable_kills=5),
            ]
        )
        await session.commit()
        match_id = match.id
    await login_as(member_client, discord_state, discord_id=8104)
    response = await member_client.get(f"/api/pvp/matches/{match_id}")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["guild_players"] == ["Zach"]
    assert body["won"] is True
    assert [p["name"] for p in body["players"]] == ["Zach", "Enemy"]  # highest honorable kills first
    assert body["players"][0]["guild_member"] is True
    assert body["players"][0]["character_slug"] == "zach-whitemane"
    assert body["players"][1]["guild_member"] is False
    assert body["players"][1]["character_slug"] is None


# --- routes: boards math ---------------------------------------------------------------------------------------


async def test_pvp_boards_totals_guild_linked_rows_across_matches(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    async with db_sessionmaker() as session:
        char_a = WowCharacter(
            name="CharA", realm="Whitemane", key="chara-whitemane", source="import", wow_class="warrior"
        )
        char_b = WowCharacter(name="CharB", realm="Whitemane", key="charb-whitemane", source="import", wow_class="mage")
        session.add_all([char_a, char_b])
        await session.flush()

        match1 = await _seed_match(
            session,
            external_id="board-1",
            ended_at=datetime(2026, 1, 1, tzinfo=UTC),
            instance_id=489,
            winner="alliance",
            guild_faction="alliance",
        )
        session.add_all(
            [
                _score(
                    match1,
                    name="CharA",
                    faction="alliance",
                    character_id=char_a.id,
                    honorable_kills=50,
                    killing_blows=5,
                    honor_gained=100,
                    damage_done=1000,
                ),
                _score(
                    match1,
                    name="CharB",
                    faction="horde",
                    character_id=char_b.id,
                    honorable_kills=10,
                    killing_blows=2,
                    honor_gained=20,
                    damage_done=500,
                ),
            ]
        )

        match2 = await _seed_match(
            session,
            external_id="board-2",
            ended_at=datetime(2026, 1, 2, tzinfo=UTC),
            instance_id=490,
            winner="horde",
            guild_faction="horde",
        )
        session.add_all(
            [
                _score(
                    match2,
                    name="CharA",
                    faction="alliance",
                    character_id=char_a.id,
                    honorable_kills=5,
                    killing_blows=1,
                    honor_gained=10,
                    damage_done=100,
                ),
                _score(
                    match2,
                    name="CharB",
                    faction="horde",
                    character_id=char_b.id,
                    honorable_kills=20,
                    killing_blows=3,
                    honor_gained=30,
                    damage_done=200,
                ),
            ]
        )
        await session.commit()

    await login_as(member_client, discord_state, discord_id=8105)
    response = await member_client.get("/api/pvp/boards")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["matches"] == 2
    assert body["guild_wins"] == 2
    assert body["guild_losses"] == 0
    assert [entry["name"] for entry in body["honorable_kills"]] == ["CharA", "CharB"]
    assert body["honorable_kills"][0]["value"] == 55
    assert body["honorable_kills"][1]["value"] == 30
    wins_by_name = {entry["name"]: entry["value"] for entry in body["wins"]}
    assert wins_by_name == {"CharA": 1, "CharB": 1}
    assert [entry["name"] for entry in body["damage_done"]] == ["CharA", "CharB"]
    assert body["damage_done"][0]["value"] == 1100
    assert body["damage_done"][1]["value"] == 700


async def test_pvp_boards_guild_wins_and_losses_exclude_draws_and_unknown_outcomes(
    member_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    async with db_sessionmaker() as session:
        await _seed_match(
            session,
            external_id="w-1",
            ended_at=datetime(2026, 1, 1, tzinfo=UTC),
            winner="alliance",
            guild_faction="alliance",
            instance_id=1,
        )
        await _seed_match(
            session,
            external_id="l-1",
            ended_at=datetime(2026, 1, 2, tzinfo=UTC),
            winner="horde",
            guild_faction="alliance",
            instance_id=2,
        )
        await _seed_match(
            session,
            external_id="d-1",
            ended_at=datetime(2026, 1, 3, tzinfo=UTC),
            winner="draw",
            guild_faction="alliance",
            instance_id=3,
        )
        await _seed_match(
            session,
            external_id="u-1",
            ended_at=datetime(2026, 1, 4, tzinfo=UTC),
            winner=None,
            guild_faction="alliance",
            instance_id=4,
        )
        await session.commit()
    await login_as(member_client, discord_state, discord_id=8106)
    response = await member_client.get("/api/pvp/boards")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["matches"] == 4
    assert body["guild_wins"] == 1
    assert body["guild_losses"] == 1
