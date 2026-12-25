"""``/api/pulls/{id}/gear``: each worn item is looked up on Wowhead once, then served from the database."""

from datetime import UTC, datetime
from typing import TYPE_CHECKING

import httpx
import pytest
from litestar.testing import AsyncTestClient
from sqlalchemy import update

from sidequest_api.app import create_app
from sidequest_api.domain.items.worn import ASK_AGAIN_AFTER
from sidequest_common.models import WowheadItem
from sidequest_common.settings import APISettings, DatabaseSettings, WebSettings
from tests.conftest import TEST_API_KEY
from tests.unit.api.conftest import _discord_transport, login_as
from tests.unit.api.test_pulls import PULLS_PATH, _pull_payload, _upload

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from litestar import Litestar
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

HELM, RING, UNKNOWN = 278200, 273088, 999999


@pytest.fixture
def wowhead_state() -> dict:
    """Wowhead's tooltips by item, the items it's failing for, and every item it was asked about."""
    return {
        "items": {
            HELM: {"name": "Crown of Embers", "quality": 4, "icon": "INV_Helmet_08"},
            RING: {"name": "Band of Bossman", "quality": 3, "icon": "inv_jewelry_ring_33"},
        },
        "failing": set(),
        "asked": [],
    }


@pytest.fixture
async def gear_client(
    database_url: str, member_web_settings: WebSettings, discord_state: dict, wowhead_state: dict
) -> AsyncIterator[AsyncTestClient[Litestar]]:
    def wowhead(request: httpx.Request) -> httpx.Response:
        item_id = int(request.url.path.rsplit("/", 1)[-1])
        wowhead_state["asked"].append(item_id)
        if item_id in wowhead_state["failing"]:
            return httpx.Response(503)
        item = wowhead_state["items"].get(item_id)
        return httpx.Response(200, json=item) if item else httpx.Response(404, json={"error": "Entity not found"})

    app = create_app(
        DatabaseSettings(URL=database_url),
        APISettings(KEY=TEST_API_KEY),
        member_web_settings,
        discord_transport=_discord_transport(discord_state),
        wowhead_transport=httpx.MockTransport(wowhead),
    )
    async with AsyncTestClient(app=app) as client:
        yield client


@pytest.fixture
async def gear_url(gear_client: AsyncTestClient, discord_state: dict) -> str:
    """The gear address of a pull whose one player wore a helm, a ring and an item nobody has heard of."""
    await login_as(gear_client, discord_state, discord_id=7020, roles=[])
    payload = _pull_payload()
    payload["units"][0]["gear"] = [[1, HELM, 0], [11, RING, 0], [13, UNKNOWN, 0]]
    return f"{PULLS_PATH}/{(await _upload(gear_client, payload)).json()['id']}/gear"


def _names(response: httpx.Response) -> set[str]:
    assert response.status_code == 200, response.text
    return {item["name"] for item in response.json()}


async def test_gear_is_looked_up_once_and_then_kept(
    gear_client: AsyncTestClient, gear_url: str, wowhead_state: dict
) -> None:
    first = await gear_client.get(gear_url)

    assert {item["item_id"]: item for item in first.json()}[HELM] == {
        "item_id": HELM,
        "name": "Crown of Embers",
        "quality": "EPIC",
        "icon_url": "https://wow.zamimg.com/images/wow/icons/large/inv_helmet_08.jpg",
    }
    assert _names(first) == {"Crown of Embers", "Band of Bossman"}
    assert first.headers["Cache-Control"] == "private, max-age=3600"
    assert sorted(wowhead_state["asked"]) == sorted([HELM, RING, UNKNOWN])

    wowhead_state["asked"].clear()
    assert _names(await gear_client.get(gear_url)) == _names(first)
    assert wowhead_state["asked"] == []


async def test_an_item_wowhead_could_not_answer_for_is_asked_again(
    gear_client: AsyncTestClient, gear_url: str, wowhead_state: dict
) -> None:
    wowhead_state["failing"] = {RING}
    first = await gear_client.get(gear_url)
    assert _names(first) == {"Crown of Embers"}
    assert first.headers["Cache-Control"] == "no-store"

    wowhead_state["failing"] = set()
    wowhead_state["asked"].clear()
    second = await gear_client.get(gear_url)
    assert _names(second) == {"Crown of Embers", "Band of Bossman"}
    assert second.headers["Cache-Control"] == "private, max-age=3600"
    assert wowhead_state["asked"] == [RING]


async def test_an_item_wowhead_adds_later_shows_up(
    gear_client: AsyncTestClient,
    gear_url: str,
    wowhead_state: dict,
    db_sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    await gear_client.get(gear_url)
    wowhead_state["items"][UNKNOWN] = {"name": "Newly Found Charm", "quality": 2, "icon": ""}
    async with db_sessionmaker() as session:
        await session.execute(update(WowheadItem).values(asked_at=datetime.now(UTC) - 2 * ASK_AGAIN_AFTER))
        await session.commit()

    wowhead_state["asked"].clear()
    gear = (await gear_client.get(gear_url)).json()

    assert {item["name"]: item["icon_url"] for item in gear}["Newly Found Charm"] is None
    assert wowhead_state["asked"] == [UNKNOWN]
