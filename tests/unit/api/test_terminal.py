"""The trading terminal: session-only role gating, the identical-404 no-existence-oracle, shard reads/ETags, bad
names, and that the generic private-apps shared ``GET`` can never serve a reserved shard name.
"""

import gzip
import hashlib
import json
from datetime import UTC, datetime
from email import policy
from email.parser import BytesParser
from io import BytesIO
from typing import TYPE_CHECKING

import httpx
import pytest
from litestar.testing import AsyncTestClient
from PIL import Image

from sidequest_api.domain.market.gathering import GATHER_PROFESSIONS, GATHERED
from sidequest_api.domain.terminal import sharing
from sidequest_api.lib.discord import DISCORD_TRANSPORT_STATE_KEY
from sidequest_common.models import GuildConfig, MarketFeedState, Member
from sidequest_common.settings import APISettings, DatabaseSettings, PrivateAppConfig, WebSettings
from tests.conftest import GUILD_ID, TEST_API_KEY
from tests.unit.api.conftest import MEMBER_SESSION_SECRET, _discord_transport, login_as

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from litestar import Litestar
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from sidequest_api.app import create_app

TERMINAL_ROLE_ID = 777_111
OTHER_ROLE_ID = 777_222
OFFICER_ROLE_ID = 777_333
PUBLISHER_KEY = "terminal-test-publisher-key"
PUBLISHER_KEY_SHA256 = hashlib.sha256(PUBLISHER_KEY.encode()).hexdigest()
PUBLISHER_HEADERS = {"X-Publisher-Key": PUBLISHER_KEY}
TERMINAL_SLUG = "the-terminal"
OTHER_SLUG = "other-app"
SHARD_JSON = b'{"listings": []}'
SHARD_BODY = gzip.compress(SHARD_JSON)

TERMINAL_APP = PrivateAppConfig(
    slug=TERMINAL_SLUG,
    name="The Terminal",
    summary="The guild's trading terminal.",
    repo="example-org/terminal",
    role_ids=[str(TERMINAL_ROLE_ID)],
    publisher_key_sha256=PUBLISHER_KEY_SHA256,
    terminal=True,
)
OTHER_APP = PrivateAppConfig(
    slug=OTHER_SLUG,
    name="Other App",
    summary="A different private app, not the terminal.",
    repo="example-org/other-app",
    role_ids=[str(OTHER_ROLE_ID)],
    publisher_key_sha256=PUBLISHER_KEY_SHA256,
)


def _web_settings(apps: list[PrivateAppConfig]) -> WebSettings:
    return WebSettings(
        _env_file=None,
        DISCORD_CLIENT_ID="test-client-id",
        DISCORD_CLIENT_SECRET="test-client-secret",
        SESSION_SECRET=MEMBER_SESSION_SECRET,
        GUILD_ID=GUILD_ID,
        OFFICER_ROLE_IDS=[OFFICER_ROLE_ID],
        PRIVATE_APPS=apps,
    )


async def _make_client(database_url: str, apps: list[PrivateAppConfig], discord_state: dict) -> AsyncTestClient:
    app = create_app(
        DatabaseSettings(URL=database_url),
        APISettings(KEY=TEST_API_KEY),
        _web_settings(apps),
        discord_transport=_discord_transport(discord_state),
    )
    return AsyncTestClient(app=app)


@pytest.fixture
async def terminal_client(database_url: str, discord_state: dict) -> AsyncIterator[AsyncTestClient[Litestar]]:
    async with await _make_client(database_url, [TERMINAL_APP, OTHER_APP], discord_state) as client:
        yield client


async def _login(client: AsyncTestClient, discord_state: dict, *, discord_id: int, roles: list[int]) -> int:
    await login_as(client, discord_state, discord_id=discord_id, roles=roles)
    me = (await client.get("/api/me")).json()
    return me["id"]


# ——— Sign-in / membership ———


@pytest.mark.parametrize("path", ["/api/terminal", "/api/terminal/terminal.json.gz"])
async def test_requires_sign_in(terminal_client: AsyncTestClient, path: str) -> None:
    response = await terminal_client.get(path)
    assert response.status_code == 401
    assert response.headers["Cache-Control"] == "private, no-store"
    assert response.headers["Cloudflare-CDN-Cache-Control"] == "no-store"


async def test_signed_in_non_guild_member_is_403(terminal_client: AsyncTestClient, discord_state: dict) -> None:
    await login_as(terminal_client, discord_state, discord_id=1, is_guild_member=False)
    assert (await terminal_client.get("/api/terminal")).status_code == 403


# ——— Unconfigured feature and no-role-match are the identical 404 ———


async def test_no_terminal_app_configured_is_404(database_url: str, discord_state: dict) -> None:
    async with await _make_client(database_url, [OTHER_APP], discord_state) as client:
        await _login(client, discord_state, discord_id=2, roles=[TERMINAL_ROLE_ID])
        assert (await client.get("/api/terminal")).status_code == 404


async def test_no_matching_role_is_404(terminal_client: AsyncTestClient, discord_state: dict) -> None:
    await _login(terminal_client, discord_state, discord_id=3, roles=[OTHER_ROLE_ID])
    assert (await terminal_client.get("/api/terminal")).status_code == 404


async def test_officer_without_the_role_is_still_404(terminal_client: AsyncTestClient, discord_state: dict) -> None:
    """Fails closed: holding the officer role is not a bypass for the terminal's own configured role."""
    await _login(terminal_client, discord_state, discord_id=4, roles=[OFFICER_ROLE_ID])
    assert (await terminal_client.get("/api/terminal")).status_code == 404


async def test_unknown_and_no_access_404s_are_identical(terminal_client: AsyncTestClient, discord_state: dict) -> None:
    await _login(terminal_client, discord_state, discord_id=5, roles=[OTHER_ROLE_ID])
    no_role = await terminal_client.get("/api/terminal")
    no_shard = await terminal_client.get("/api/terminal/terminal.json.gz")
    assert no_role.status_code == no_shard.status_code == 404
    assert no_role.json() == no_shard.json()


# ——— Entitled session: identity + gathering ———


async def test_terminal_house_is_private_and_optional(terminal_client, discord_state, db_sessionmaker):
    async with db_sessionmaker() as session:
        now = datetime.now(UTC)
        session.add(MarketFeedState(house_id=11, house_name="Alliance", snapshot_at=now, received_at=now))
        await session.commit()

    await _login(terminal_client, discord_state, discord_id=80, roles=[TERMINAL_ROLE_ID])
    path = f"/api/private-apps/{TERMINAL_SLUG}/contributions/scan.json"
    scan = {"version": 1, "detectedHome": 22, "machine": "private-machine", "fingerprints": []}
    assert (await terminal_client.put(path, content=json.dumps(scan).encode())).status_code == 200
    response = await terminal_client.get("/api/terminal")
    assert response.json()["detected_house"] == 22
    assert response.json()["report_house"] == 11
    assert "private-machine" not in response.text

    await _login(terminal_client, discord_state, discord_id=81, roles=[TERMINAL_ROLE_ID])
    assert (await terminal_client.get("/api/terminal")).json()["detected_house"] is None
    for invalid in (b"not JSON", b'{"version":1,"detectedHome":true}', b'{"version":2,"detectedHome":22}'):
        assert (await terminal_client.put(path, content=invalid)).status_code == 200
        assert (await terminal_client.get("/api/terminal")).json()["detected_house"] is None


async def test_entitled_session_returns_identity_and_gathering(
    terminal_client: AsyncTestClient, discord_state: dict
) -> None:
    member_id = await _login(terminal_client, discord_state, discord_id=6, roles=[TERMINAL_ROLE_ID])
    response = await terminal_client.get("/api/terminal")
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "private, no-store"
    body = response.json()
    assert body["name"] == "The Terminal"
    assert body["member_id"] == member_id
    gathering = body["gathering"]
    assert len(gathering) == len(GATHERED)
    by_item = {pick["item_id"]: pick for pick in gathering}
    for item_id, gathered in GATHERED.items():
        pick = by_item[item_id]
        assert pick["profession"] == gathered.profession
        assert pick["skill"] == gathered.skill
        assert pick["zones"] == list(gathered.zones)
        assert pick["profession"] in GATHER_PROFESSIONS


SHARE = {"house": 110, "item": 11370, "at": 1797548400, "days": 7, "metric": 1, "average": True}


@pytest.fixture
async def poster(database_url, discord_state, db_sessionmaker, monkeypatch):
    monkeypatch.setenv("DISCORD_TOKEN", "terminal-test-token")
    async with await _make_client(database_url, [TERMINAL_APP], discord_state) as client:
        async with db_sessionmaker() as session:
            session.add(GuildConfig(guild_id=GUILD_ID, market_report_channel_id=456))
            await session.commit()
        at = SHARE["at"]
        catalog = {
            "version": 1,
            "shards": 16,
            "items": {"11370": ["Dark Iron Ore", "COMMON", 10]},
            "houses": [
                {
                    "id": 110,
                    "name": "Alliance Auction House",
                    "at": at,
                    "quotes": {"11370": [5009, 5145, 5434, 282, 8832, 4720, 4100]},
                    "history": [[at, 1050, 9200, 80, 277, 12000]],
                }
            ],
        }
        hourly = [[at - (10 - i) * 3600, 4145 + 100 * i, 4000, 30, 8, i] for i in range(11)]
        daily = [[at - 20 * 86400, 1000, 900, 20, 1, None], [at - 86400, 1500, 1200, 10, 2, None]]
        history = {"series": {"11370": {"110": {"hourly": hourly, "daily": daily}}}}
        for name, payload in [("terminal", catalog), ("terminal-10", history)]:
            response = await client.put(
                f"/api/private-apps/{TERMINAL_SLUG}/shared/{name}.json.gz",
                content=gzip.compress(json.dumps(payload).encode()),
                headers=PUBLISHER_HEADERS,
            )
            assert response.status_code == 200
        await login_as(client, discord_state, discord_id=98, username="Coffee", roles=[TERMINAL_ROLE_ID])
        posts = []

        def send(request):
            assert request.url.path == "/api/v10/channels/456/messages"
            assert request.headers["Authorization"] == "Bot terminal-test-token"
            body = b"Content-Type: " + request.headers["Content-Type"].encode() + b"\r\n\r\n" + request.content
            multipart = BytesParser(policy=policy.default).parsebytes(body)
            parts = {part.get_param("name", header="content-disposition"): part for part in multipart.iter_parts()}
            raw = parts["payload_json"].get_payload(decode=True)
            assert isinstance(raw, bytes)
            payload = json.loads(raw)
            assert payload["allowed_mentions"] == {"parse": []}
            png = parts["files[0]"]
            assert png.get_filename() == "chart.png"
            chart = png.get_payload(decode=True)
            assert isinstance(chart, bytes)
            with Image.open(BytesIO(chart)) as image:
                assert image.format == "PNG"
                assert image.width > image.height
                image.verify()
            posts.append(payload["embeds"][0])
            return httpx.Response(discord_state.get("post_status", 200), json={"id": "789"})

        client.app.state[DISCORD_TRANSPORT_STATE_KEY] = httpx.MockTransport(send)
        yield client, posts


async def test_chart_post_and_rolling_limit(poster, monkeypatch):
    client, posts = poster
    now = SHARE["at"] + 0.8
    monkeypatch.setattr(sharing, "time", lambda: now)
    first = await client.post("/api/terminal/share", json=SHARE)
    assert first.status_code == 201, first.text
    assert first.json()["url"] == f"https://discord.com/channels/{GUILD_ID}/456/789"
    embed = posts[0]
    assert embed["footer"]["text"] == "Posted by Coffee"
    assert embed["title"] == "Dark Iron Ore · Alliance #110"
    assert embed["image"]["url"] == "attachment://chart.png"
    assert "Low 41s 45c" in embed["description"]
    assert {"name": "Recent price", "value": "51s 45c", "inline": True} in embed["fields"]
    assert {"name": "Lowest ask", "value": "50s 9c", "inline": True} in embed["fields"]
    assert "ma7=1" in embed["url"]
    assert "item=11370" in embed["url"]
    now += 0.3
    second = await client.post("/api/terminal/share", json={**SHARE, "days": 30, "metric": 2})
    assert second.status_code == 201
    assert "Lowest ask · 30d" in posts[1]["description"]
    assert "Low 9s" in posts[1]["description"]
    overview = {**SHARE, "item": None}
    limited = await client.post("/api/terminal/share", json=overview)
    assert limited.status_code == 429
    assert limited.headers["Retry-After"] == "1"
    assert len(posts) == 2
    now += 0.71
    assert (await client.post("/api/terminal/share", json=overview)).status_code == 201
    assert "Market overview" in posts[-1]["title"]
    assert (await client.post("/api/terminal/share", json=overview)).status_code == 429


async def test_share_requires_entitlement(terminal_client, discord_state):
    assert (await terminal_client.post("/api/terminal/share", json=SHARE)).status_code == 401
    await _login(terminal_client, discord_state, discord_id=99, roles=[OTHER_ROLE_ID])
    assert (await terminal_client.post("/api/terminal/share", json=SHARE)).status_code == 404


async def test_share_rejects_spoofing_changed_snapshot_and_missing_values(poster):
    client, posts = poster
    spoofed = {**SHARE, "author": "Someone else", "channel": 111}
    assert (await client.post("/api/terminal/share", json=spoofed)).status_code == 400
    assert (await client.post("/api/terminal/share", json={**SHARE, "at": 1})).status_code == 409
    missing = {**SHARE, "metric": 5, "days": 30}
    assert (await client.post("/api/terminal/share", json=missing)).status_code == 422
    assert not posts


async def test_discord_refusal_is_not_reported_as_success(poster, discord_state):
    client, posts = poster
    discord_state["post_status"] = 403
    response = await client.post("/api/terminal/share", json=SHARE)
    assert response.status_code == 502
    assert "permissions" in response.json()["detail"]
    assert len(posts) == 1


# ——— Role grant / revocation ———


async def test_role_revocation_turns_access_off(
    terminal_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    member_id = await _login(terminal_client, discord_state, discord_id=7, roles=[TERMINAL_ROLE_ID])
    assert (await terminal_client.get("/api/terminal")).status_code == 200

    async with db_sessionmaker() as session:
        member = await session.get(Member, member_id)
        assert member is not None
        member.roles = [OTHER_ROLE_ID]
        await session.commit()

    assert (await terminal_client.get("/api/terminal")).status_code == 404


async def test_role_grant_on_relogin_turns_access_on(terminal_client: AsyncTestClient, discord_state: dict) -> None:
    await login_as(terminal_client, discord_state, discord_id=8, roles=[OTHER_ROLE_ID])
    assert (await terminal_client.get("/api/terminal")).status_code == 404

    await login_as(terminal_client, discord_state, discord_id=8, roles=[TERMINAL_ROLE_ID])
    assert (await terminal_client.get("/api/terminal")).status_code == 200


# ——— Shards: round trip, ETag/304, bad names ———


async def test_shard_round_trip_and_etag_304(terminal_client: AsyncTestClient, discord_state: dict) -> None:
    put_response = await terminal_client.put(
        f"/api/private-apps/{TERMINAL_SLUG}/shared/terminal.json.gz", content=SHARD_BODY, headers=PUBLISHER_HEADERS
    )
    assert put_response.status_code == 200

    await _login(terminal_client, discord_state, discord_id=9, roles=[TERMINAL_ROLE_ID])
    get_response = await terminal_client.get("/api/terminal/terminal.json.gz")
    assert get_response.status_code == 200
    # httpx decodes `Content-Encoding: gzip` transparently (like a browser would), so `.content` is the real
    # decoded JSON bytes over the actual ASGI transport: proof the shard round-trips as valid gzip, not just
    # stored opaque bytes echoed back.
    assert get_response.content == SHARD_JSON
    assert get_response.json() == {"listings": []}
    assert get_response.headers["Content-Encoding"] == "gzip"
    assert get_response.headers["Cache-Control"] == "private, no-store"
    etag = get_response.headers["ETag"]

    cached = await terminal_client.get("/api/terminal/terminal.json.gz", headers={"If-None-Match": etag})
    assert cached.status_code == 304
    for response in (get_response, cached):
        assert response.headers["Cloudflare-CDN-Cache-Control"] == "no-store"


async def test_history_shard_name_is_served(terminal_client: AsyncTestClient, discord_state: dict) -> None:
    await terminal_client.put(
        f"/api/private-apps/{TERMINAL_SLUG}/shared/terminal-3.json.gz", content=SHARD_BODY, headers=PUBLISHER_HEADERS
    )
    await _login(terminal_client, discord_state, discord_id=10, roles=[TERMINAL_ROLE_ID])
    response = await terminal_client.get("/api/terminal/terminal-3.json.gz")
    assert response.status_code == 200
    assert response.content == SHARD_JSON


async def test_missing_shard_is_404(terminal_client: AsyncTestClient, discord_state: dict) -> None:
    await _login(terminal_client, discord_state, discord_id=11, roles=[TERMINAL_ROLE_ID])
    response = await terminal_client.get("/api/terminal/terminal-99.json.gz")
    assert response.status_code == 404


@pytest.mark.parametrize(
    "bad_name",
    ["terminal-01.json.gz", "terminal.json", "terminal-.json.gz", "data.json.gz", "TERMINAL.json.gz", "terminal-1"],
)
async def test_bad_shard_names_are_422(terminal_client: AsyncTestClient, discord_state: dict, bad_name: str) -> None:
    await _login(terminal_client, discord_state, discord_id=12, roles=[TERMINAL_ROLE_ID])
    response = await terminal_client.get(f"/api/terminal/{bad_name}")
    assert response.status_code == 422


# ——— Unauthorized alternate reads ———


async def test_shard_requires_the_terminal_role_not_just_any_private_app_role(
    terminal_client: AsyncTestClient, discord_state: dict
) -> None:
    await terminal_client.put(
        f"/api/private-apps/{TERMINAL_SLUG}/shared/terminal.json.gz", content=SHARD_BODY, headers=PUBLISHER_HEADERS
    )
    await _login(terminal_client, discord_state, discord_id=13, roles=[OTHER_ROLE_ID])
    response = await terminal_client.get("/api/terminal/terminal.json.gz")
    assert response.status_code == 404


async def test_generic_shared_get_never_serves_a_reserved_name(
    terminal_client: AsyncTestClient, discord_state: dict
) -> None:
    """Even with the publisher key, the generic shared-file ``GET`` 404s for a reserved shard name."""
    await terminal_client.put(
        f"/api/private-apps/{TERMINAL_SLUG}/shared/terminal.json.gz", content=SHARD_BODY, headers=PUBLISHER_HEADERS
    )
    publisher_read = await terminal_client.get(
        f"/api/private-apps/{TERMINAL_SLUG}/shared/terminal.json.gz", headers=PUBLISHER_HEADERS
    )
    assert publisher_read.status_code == 404
    assert publisher_read.headers["Cache-Control"] == "private, no-store"
    assert publisher_read.headers["Cloudflare-CDN-Cache-Control"] == "no-store"

    await _login(terminal_client, discord_state, discord_id=14, roles=[TERMINAL_ROLE_ID])
    member_read = await terminal_client.get(f"/api/private-apps/{TERMINAL_SLUG}/shared/terminal.json.gz")
    assert member_read.status_code == 404


async def test_generic_shared_get_blocks_reserved_name_on_any_app_not_just_the_terminal(
    terminal_client: AsyncTestClient, discord_state: dict
) -> None:
    """The reservation is on the name, not the slug: even a non-terminal app can't serve it through this route."""
    await terminal_client.put(
        f"/api/private-apps/{OTHER_SLUG}/shared/terminal.json.gz", content=SHARD_BODY, headers=PUBLISHER_HEADERS
    )
    response = await terminal_client.get(
        f"/api/private-apps/{OTHER_SLUG}/shared/terminal.json.gz", headers=PUBLISHER_HEADERS
    )
    assert response.status_code == 404


async def test_generic_shared_get_still_serves_ordinary_names(
    terminal_client: AsyncTestClient, discord_state: dict
) -> None:
    """Regression guard: the reserved-name block doesn't break regular shared-file reads."""
    await terminal_client.put(
        f"/api/private-apps/{TERMINAL_SLUG}/shared/data.bin", content=b"hi", headers=PUBLISHER_HEADERS
    )
    response = await terminal_client.get(
        f"/api/private-apps/{TERMINAL_SLUG}/shared/data.bin", headers=PUBLISHER_HEADERS
    )
    assert response.status_code == 200
    assert response.content == b"hi"


# ——— Me.terminal_name ———


async def test_me_terminal_name_reflects_access(terminal_client: AsyncTestClient, discord_state: dict) -> None:
    await _login(terminal_client, discord_state, discord_id=15, roles=[OTHER_ROLE_ID])
    assert (await terminal_client.get("/api/me")).json()["terminal_name"] is None

    await login_as(terminal_client, discord_state, discord_id=15, roles=[TERMINAL_ROLE_ID])
    assert (await terminal_client.get("/api/me")).json()["terminal_name"] == "The Terminal"


async def test_me_terminal_name_is_null_when_unconfigured(database_url: str, discord_state: dict) -> None:
    async with await _make_client(database_url, [], discord_state) as client:
        await _login(client, discord_state, discord_id=16, roles=[TERMINAL_ROLE_ID])
        assert (await client.get("/api/me")).json()["terminal_name"] is None
