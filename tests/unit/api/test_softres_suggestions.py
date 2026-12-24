"""Suggested reserves by class, spec and worn gear, and finding a character from a mistyped name."""

import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from litestar.testing import AsyncTestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from sidequest_api.app import create_app
from sidequest_common.models import BattlenetCharacter
from sidequest_common.settings import APISettings, DatabaseSettings, WebSettings, WowSimsSettings
from tests.conftest import TEST_API_KEY
from tests.unit.api.fake_battlenet import battlenet, forget_battlenet_state, transport

__all__ = ("battlenet", "forget_battlenet_state")  # fixtures, used by name

HYJAL = "/api/softres/raids/hyjal-summit/suggestions"
NAMES = "/api/softres/characters"

# Real Hyjal Summit drops, with made-up stats.
DREAMPIERCER, SEED, BELT = 278202, 278208, 278296
SENTINEL_TOKEN = "Corrupted Pauldrons of the Sentinel"


def _drop(name: str) -> int:
    path = Path(__file__).parents[3] / "api/src/sidequest_api/domain/softres/raid_loot.json"
    raid = next(raid for raid in json.loads(path.read_text())["raids"] if raid["slug"] == "hyjal-summit")
    return next(item["id"] for boss in raid["bosses"] for item in boss["loot"] if item["name"] == name)


def _item(item_id: int, name: str, kind: int, stats: dict[int, int], *, dps: float = 0, **extra: object) -> dict:
    values = {"stats": {str(stat): value for stat, value in stats.items()}, "unroundedDps": dps}
    return {
        "id": item_id, "name": name, "type": kind, "phase": 1, "quality": 4, "scalingOptions": {"0": values}, **extra,
    }  # fmt: skip


HEAL, SPELL, STRENGTH = 4, 5, 0
GRIPS, RING, CLOTH, NECK = "Starbreaker Gauntlets", "Votive Ring", "Moonwoven Leggings", "Seed of Unreason"


@pytest.fixture
def items() -> list[dict]:
    return [
        _item(_drop(RING), RING, 11, {HEAL: 40}),
        _item(_drop("Ironoak Breastplate"), "Ironoak Breastplate", 5, {HEAL: 70}, armorType=4),
        _item(_drop(GRIPS), GRIPS, 7, {HEAL: 90}, armorType=3),
        _item(_drop(CLOTH), CLOTH, 9, {HEAL: 50, SPELL: 50}, armorType=1),
        _item(_drop(NECK), NECK, 2, {HEAL: 20}),
        _item(DREAMPIERCER, "Dreampiercer", 13, {STRENGTH: 22}, dps=67, weaponType=6, handType=4),
        _item(SEED, "Seed of Eternity", 12, {22: 10}),
        # What each slot's drops are measured against.
        _item(1, "Rare Plate", 5, {HEAL: 30}, quality=3, armorType=4),
        _item(2, "Rare Ring", 11, {HEAL: 30}, quality=3),
        _item(3, "Second Rare Ring", 11, {HEAL: 10}, quality=3),
        _item(4, "Rare Mace", 13, {HEAL: 60}, quality=3, dps=30, weaponType=4, handType=1),
        _item(5, "Marble Necklace", 2, {}, quality=2, randomSuffixOptions=[1]),
        # The healing and tanking sets' shoulders, and an unreleased raid's.
        _item(280_935, "Justice Epaulets", 3, {HEAL: 50}, armorType=4, classAllowlist=[2], setName="Justice Armor"),
        _item(280_942, "Justice Pauldrons", 3, {22: 20}, armorType=4, classAllowlist=[2], setName="Justice Plate"),
        _item(21_391, "Avenger's Pauldrons", 3, {HEAL: 99}, armorType=4, classAllowlist=[2], setName="Avenger"),
    ]


@pytest.fixture
async def client(
    database_url: str, tmp_path: Path, battlenet: dict, items: list[dict]
) -> AsyncIterator[AsyncTestClient]:
    (tmp_path / "assets/database").mkdir(parents=True)
    (tmp_path / "assets/database/db.json").write_text(json.dumps({"items": items}))
    app = create_app(
        DatabaseSettings(URL=database_url),
        APISettings(KEY=TEST_API_KEY),
        WebSettings(_env_file=None, BATTLENET_CLIENT_ID="bnet-client-id", BATTLENET_CLIENT_SECRET="bnet-client-secret"),
        WowSimsSettings(DIR=str(tmp_path), RUNNER=False),
        game_data_transport=transport(battlenet),
    )
    async with AsyncTestClient(app=app) as test_client:
        yield test_client


async def _store(
    sessions: async_sessionmaker[AsyncSession],
    full_name: str,
    gear: dict[str, tuple[int, str]] | None = None,
    **values: object,
) -> None:
    name, surname = full_name.split()
    sheet = {
        "gear": [
            {"slot": slot, "slot_name": slot, "item_id": item_id, "name": worn, "quality": "RARE", "item_level": 60,
             "enchantments": []}
            for slot, (item_id, worn) in (gear or {}).items()
        ],
        "stats": [], "talents": [], "professions": [], "reputations": [], "recent_achievements": [], "mounts": 0,
        "pets": 0, "toys": 0, "quests_completed": None,
    }  # fmt: skip
    row = {
        "slug": f"{name}-{surname}".casefold(), "blizzard_id": 1, "name": name, "surname": surname, "level": 60,
        "wow_class": "paladin", "profile_found": True, "sheet": sheet, "fetched_at": datetime.now(UTC),
    }  # fmt: skip
    async with sessions() as session:
        session.add(BattlenetCharacter(**{**row, **values}))
        await session.commit()


async def _suggest(client: AsyncTestClient, **params: str) -> dict:
    response = await client.get(HYJAL, params=params)
    assert response.status_code == 200, response.text
    return response.json()


async def test_drops_are_ranked_by_their_lead_over_the_best_rare(client: AsyncTestClient) -> None:
    body = await _suggest(client, wow_class="paladin", spec="holy")
    assert [spec["key"] for spec in body["specs"]] == ["holy", "protection", "retribution"]
    assert (body["spec"], body["character"]) == ("holy", None)
    assert body["items"] == [
        # The healing set's piece, not the tanking set's or an unreleased raid's.
        {"id": _drop(SENTINEL_TOKEN), "score": 50, "gain": None, "replaces": None, "becomes": "Justice Epaulets"},
        {"id": _drop("Ironoak Breastplate"), "score": 40, "gain": None, "replaces": None, "becomes": None},
        # Rings are worn in pairs, so a ring has to beat the second best rare.
        {"id": _drop(RING), "score": 30, "gain": None, "replaces": None, "becomes": None},
        {"id": _drop(NECK), "score": 20, "gain": None, "replaces": None, "becomes": None},
    ]
    # Mail, cloth and a polearm are usable but not suggested to a healer in plate.
    assert {_drop(GRIPS), _drop(CLOTH), DREAMPIERCER} <= set(body["usable"])


async def test_each_spec_and_class_gets_its_own_drops(client: AsyncTestClient) -> None:
    retribution = await _suggest(client, wow_class="paladin", spec="retribution")
    assert retribution["items"][0]["id"] == DREAMPIERCER
    mage = await _suggest(client, wow_class="mage")
    assert [item["id"] for item in mage["items"]] == [_drop(CLOTH)]
    usable = set(mage["usable"])
    assert _drop("Corrupted Pauldrons of the Warden") in usable
    assert not usable & {_drop(SENTINEL_TOKEN), _drop("Ironoak Breastplate"), DREAMPIERCER}


async def test_worn_gear_leaves_only_upgrades(
    client: AsyncTestClient, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    gear = {
        "CHEST": (_drop("Ironoak Breastplate"), "Ironoak Breastplate"),
        "FINGER_1": (2, "Rare Ring"),
        "FINGER_2": (3, "Second Rare Ring"),
        "SHOULDER": (280_942, "Justice Pauldrons"),
        "MAIN_HAND": (4, "Rare Mace"),
        "NECK": (5, "Marble Necklace of Healing"),
    }
    await _store(db_sessionmaker, "Legs Behindhead", spec="Holy", gear=gear)
    body = await _suggest(client, wow_class="paladin", character="Legs-Behindhead")
    assert (body["spec"], body["character"]) == ("holy", "Legs Behindhead")
    assert [(item["id"], item["gain"], item["replaces"]) for item in body["items"]] == [
        (_drop(SENTINEL_TOKEN), 50, "Justice Pauldrons"),
        (_drop(RING), 30, "Second Rare Ring"),
        (_drop(NECK), None, None),
    ]
    # A two-hander can't be weighed against a one-hander and shield, so it keeps its score alone.
    body = await _suggest(client, wow_class="paladin", spec="retribution", character="legs-behindhead")
    polearm = next(item for item in body["items"] if item["id"] == DREAMPIERCER)
    assert (polearm["gain"], polearm["replaces"]) == (None, None)


async def test_random_suffix_gear_is_not_compared(
    client: AsyncTestClient, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    # The database can't score "of Healing", so the drop must not claim to beat it.
    await _store(db_sessionmaker, "Nox Zul", spec="Holy", gear={"NECK": (5, "Marble Necklace of Healing")})
    body = await _suggest(client, wow_class="paladin", character="nox-zul")
    drop = next(item for item in body["items"] if item["id"] == _drop(NECK))
    assert (drop["score"], drop["gain"], drop["replaces"]) == (20, None, None)


async def test_another_class_or_an_unknown_character_still_gets_class_suggestions(
    client: AsyncTestClient, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    await _store(db_sessionmaker, "Legs Behindhead", spec="Protection", gear={"FINGER_1": (2, "Rare Ring")})
    mage = await _suggest(client, wow_class="mage", character="legs-behindhead")
    unknown = await _suggest(client, wow_class="mage", character="no-body")
    assert mage == unknown == await _suggest(client, wow_class="mage")


async def test_unknown_raid_is_404_and_bad_class_400(client: AsyncTestClient) -> None:
    missing = await client.get("/api/softres/raids/molten-core/suggestions", params={"wow_class": "mage"})
    assert missing.status_code == 404
    assert (await client.get(HYJAL, params={"wow_class": "bard"})).status_code == 400


async def test_without_item_data_there_are_no_suggestions(client: AsyncTestClient, tmp_path: Path) -> None:
    (tmp_path / "assets/database/db.json").unlink()
    body = await _suggest(client, wow_class="mage")
    assert (body["items"], body["usable"], len(body["specs"])) == ([], [], 3)


@pytest.mark.parametrize(
    "typed", ["Legz Behindhead", "legs behindhed", "Lesg Behindhead", "LEGS  BEHINDHEAD", "Legss", "Leg", "Legs B"]
)
async def test_a_mistyped_name_finds_the_character(
    client: AsyncTestClient, db_sessionmaker: async_sessionmaker[AsyncSession], typed: str
) -> None:
    await _store(db_sessionmaker, "Legs Behindhead")
    await _store(db_sessionmaker, "Zoe Dawnfeather", wow_class="priest")
    assert (await client.get(NAMES, params={"q": typed})).json() == [
        {"name": "Legs", "surname": "Behindhead", "class": "paladin", "level": 60}
    ]


async def test_closest_names_come_first_and_unpublished_ones_never(
    client: AsyncTestClient, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    for name in ("Nox Zuul", "Nox Zul", "Nix Zul"):
        await _store(db_sessionmaker, name)
    await _store(db_sessionmaker, "Nox Zulu", profile_found=False)
    found = (await client.get(NAMES, params={"q": "nox zul"})).json()
    assert [f"{row['name']} {row['surname']}" for row in found] == ["Nox Zul", "Nox Zuul", "Nix Zul"]
    assert (await client.get(NAMES, params={"q": "Somebody Else"})).json() == []
