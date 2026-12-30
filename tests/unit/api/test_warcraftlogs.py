"""Warcraft Logs percentiles: asked for once, kept half a day, and never in the way when it doesn't answer."""

import json
import re
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import httpx
import pytest
from litestar.testing import AsyncTestClient
from pydantic import SecretStr
from sqlalchemy import update

from sidequest_api.app import create_app
from sidequest_api.domain.characters.warcraftlogs import KEEP, NEW_KILL
from sidequest_common.models import BattlenetCharacter, WclRanking
from sidequest_common.settings import APISettings, DatabaseSettings, WebSettings
from tests.conftest import TEST_API_KEY
from tests.unit.api.conftest import _discord_transport, login_as
from tests.unit.api.test_pulls import PULLS_PATH, _pull_payload, _upload

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from litestar import Litestar
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

NYTHUS, WILD_KING = 3348, 3349
OPHIDIA = ("ophidia lock", "encounterRankings", NYTHUS, "dps")
SECRET = "wcl-client-secret"


def _zone(spec: str, percentile: float, encounter: int = NYTHUS) -> dict:
    return {
        "bestPerformanceAverage": percentile,
        "rankings": [
            {
                "encounter": {"id": encounter, "name": "Nythus the Dreambound"},
                "rankPercent": percentile,
                "medianPercent": percentile - 10,
                "totalKills": 2,
                "bestAmount": 858.7,
                "spec": spec,
            },
            {
                "encounter": {"id": WILD_KING, "name": "The Wild King"},
                "rankPercent": None,
                "medianPercent": None,
                "totalKills": 0,
                "bestAmount": 0,
                "spec": None,
            },
        ],
    }


@pytest.fixture
def wcl() -> dict:
    """Rankings by (name, field, id, metric), what was asked, whether it's down, and names it refuses."""
    return {"rankings": {}, "asked": [], "down": False, "refused": set(), "tokens": 0}


@pytest.fixture
async def client(
    database_url: str, member_web_settings: WebSettings, discord_state: dict, wcl: dict
) -> AsyncIterator[AsyncTestClient[Litestar]]:
    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oauth/token":
            wcl["tokens"] += 1
            return httpx.Response(200, json={"access_token": "bearer", "expires_in": 3600})
        assert request.headers["Authorization"] == "Bearer bearer"
        if wcl["down"]:
            return httpx.Response(429)
        body = json.loads(request.content)
        data, errors = {}, []
        pattern = r"a(\d+): .*?(zoneRankings|encounterRankings)\(\w+: (\d+), metric: (\w+)\)"
        for number, field, scope, metric in re.findall(pattern, body["query"]):
            ask = (body["variables"][f"n{number}"], field, int(scope), metric)
            wcl["asked"].append(ask)
            if ask[0] in wcl["refused"]:
                errors.append(
                    {"message": "no database points remaining", "path": [f"a{number}", "character", "rankings"]}
                )
                data[f"a{number}"] = {"character": {"id": 7, "rankings": None}}
                continue
            found = wcl["rankings"].get(ask)
            data[f"a{number}"] = {"character": {"id": 7, "rankings": found} if found else None}
        return httpx.Response(200, json={"data": data, "errors": errors})

    settings = member_web_settings.model_copy(update={"WCL_CLIENT_ID": "id", "WCL_CLIENT_SECRET": SecretStr(SECRET)})
    app = create_app(
        DatabaseSettings(URL=database_url),
        APISettings(KEY=TEST_API_KEY),
        settings,
        discord_transport=_discord_transport(discord_state),
        warcraftlogs_transport=httpx.MockTransport(answer),
    )
    async with AsyncTestClient(app=app) as test_client:
        yield test_client


async def _pull(
    client: AsyncTestClient,
    discord_state: dict,
    *,
    success: bool = True,
    encounter: int = NYTHUS,
    started: datetime | None = None,
) -> str:
    await login_as(client, discord_state, discord_id=7020, roles=[])
    payload = _pull_payload(encounter_id=encounter)
    payload["encounter"]["success"] = success
    if started:
        payload["started_at"] = started.isoformat()
        payload["ended_at"] = (started + timedelta(minutes=5)).isoformat()
    payload["units"][0].update(guid="Player-1-000000AA", name="Ophidia", surname="Lock")
    for row in payload["totals"]:
        row.update(damage_done=1000, healing_done=0)
    return f"{PULLS_PATH}/{(await _upload(client, payload)).json()['id']}/warcraftlogs"


def _boss(*ranks: dict) -> dict:
    return {"totalKills": len(ranks), "ranks": list(ranks)}


def _ranks(payload_ms: int, started: datetime, percentile: float) -> dict:
    return {"duration": payload_ms, "startTime": int(started.timestamp() * 1000), "rankPercent": percentile}


async def test_a_kill_gets_its_own_percentile_and_is_asked_about_once(
    client: AsyncTestClient, discord_state: dict, wcl: dict
) -> None:
    payload = _pull_payload()
    started = datetime.fromisoformat(payload["started_at"])
    length = payload["encounter"]["fight_ms"]
    wcl["rankings"][OPHIDIA] = _boss(
        _ranks(length, started - timedelta(days=7), 99),  # last week's kill took exactly as long
        _ranks(length + 5000, started, 50),
        _ranks(length - 1, started + timedelta(minutes=2), 86.6),
    )
    url = await _pull(client, discord_state)

    first = await client.get(url)

    assert first.status_code == 200, first.text
    assert first.json() == [
        {
            "unit": 0,
            "slug": "ophidia-lock",
            "metric": "dps",
            "url": "https://forever.warcraftlogs.com/character/id/7",
            "this_kill": 86.6,
            "best": 99,
            "kills": 3,
        }
    ]
    assert first.headers["Cache-Control"] == "private, max-age=3600"
    assert (await client.get(url)).json() == first.json()
    assert (wcl["asked"], wcl["tokens"]) == ([OPHIDIA], 1)


async def test_a_new_kill_is_looked_for_again_and_an_old_one_is_not(
    client: AsyncTestClient, discord_state: dict, wcl: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    async def last_asked(ago: timedelta) -> None:
        async with db_sessionmaker() as session:
            await session.execute(update(WclRanking).values(asked_at=datetime.now(UTC) - ago))
            await session.commit()

    old = await _pull(client, discord_state, started=datetime.now(UTC) - 2 * NEW_KILL)
    await client.get(old)
    await last_asked(timedelta(hours=2, minutes=10))
    await client.get(old)
    assert len(wcl["asked"]) == 1

    # Hours after the kill, it's worth another look every hour or two.
    new = await _pull(client, discord_state, started=datetime.now(UTC) - timedelta(hours=9))
    await client.get(new)
    assert len(wcl["asked"]) == 2
    await last_asked(timedelta(minutes=30))
    await client.get(new)
    assert len(wcl["asked"]) == 2


async def test_a_kill_just_made_is_looked_for_again_within_minutes(
    client: AsyncTestClient, discord_state: dict, wcl: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    started = datetime.now(UTC) - timedelta(minutes=30)
    url = await _pull(client, discord_state, started=started)
    wcl["rankings"][OPHIDIA] = _boss()  # known there, but this kill isn't ranked yet

    early = await client.get(url)
    assert (early.json()[0]["this_kill"], early.headers["Cache-Control"]) == (None, "no-store")
    await client.get(url)
    assert len(wcl["asked"]) == 1

    wcl["rankings"][OPHIDIA] = _boss(_ranks(_pull_payload()["encounter"]["fight_ms"], started, 95.2))
    async with db_sessionmaker() as session:
        await session.execute(update(WclRanking).values(asked_at=datetime.now(UTC) - timedelta(minutes=16)))
        await session.commit()
    ranked = await client.get(url)
    assert (ranked.json()[0]["this_kill"], ranked.headers["Cache-Control"]) == (95.2, "private, max-age=3600")


async def test_a_wipe_shows_earlier_kills_only(client: AsyncTestClient, discord_state: dict, wcl: dict) -> None:
    payload = _pull_payload()
    kill = _ranks(payload["encounter"]["fight_ms"], datetime.fromisoformat(payload["started_at"]), 40)
    wcl["rankings"][OPHIDIA] = _boss(kill)
    [row] = (await client.get(await _pull(client, discord_state, success=False))).json()
    assert (row["this_kill"], row["best"], row["kills"]) == (None, 40, 1)


async def test_an_old_answer_beats_none_when_it_will_not_answer(
    client: AsyncTestClient, discord_state: dict, wcl: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    url = await _pull(client, discord_state, success=False)
    wcl["refused"] = {"ophidia lock"}
    nothing = await client.get(url)
    assert (nothing.status_code, nothing.json(), nothing.headers["Cache-Control"]) == (200, [], "no-store")

    # Out of points isn't "no such character": the next visit asks again.
    wcl["refused"] = set()
    wcl["rankings"][OPHIDIA] = _boss(_ranks(1, datetime.now(UTC), 90))
    assert (await client.get(url)).json()[0]["best"] == 90

    async with db_sessionmaker() as session:
        await session.execute(update(WclRanking).values(asked_at=datetime.now(UTC) - 2 * KEEP))
        await session.commit()
    wcl["down"] = True
    old = await client.get(url)
    assert (old.json()[0]["best"], old.headers["Cache-Control"]) == (90, "no-store")


async def test_a_boss_it_does_not_rank_and_a_site_without_a_key(
    client: AsyncTestClient, member_client: AsyncTestClient, discord_state: dict, wcl: dict
) -> None:
    assert (await client.get(await _pull(client, discord_state, encounter=3201))).json() == []
    assert wcl["asked"] == []
    assert (await member_client.get(await _pull(member_client, discord_state))).json() == []


async def test_a_healer_is_ranked_by_healing(
    client: AsyncTestClient, wcl: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    async with db_sessionmaker() as session:
        session.add(
            BattlenetCharacter(
                slug="vaxh-chainheals", blizzard_id=9, name="Vaxh", surname="Chainheals", level=60, spec="Restoration"
            )
        )
        await session.commit()
    wcl["rankings"][("vaxh chainheals", "zoneRankings", 3002, "hps")] = _zone("Restoration", 37)

    page = (await client.get("/api/characters/Vaxh-Chainheals/warcraftlogs")).json()

    [raid] = page["raids"]
    assert (raid["name"], raid["metric"], raid["average"]) == ("Hyjal Summit", "hps", 37)
    assert {metric for *_, metric in wcl["asked"]} == {"hps"}
    assert [(boss["best"], boss["median"], boss["kills"]) for boss in raid["bosses"]] == [(37, 27, 2)]


async def test_an_unknown_character_costs_nothing(client: AsyncTestClient, wcl: dict) -> None:
    assert (await client.get("/api/characters/no-body/warcraftlogs")).status_code == 404
    assert wcl["asked"] == []
