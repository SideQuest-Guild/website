"""Private apps: role-gated access, the identical-404 no-existence-oracle, the publisher key guard, shared and
contribution storage, and the GitHub release/asset lookup (GitHub mocked at the HTTP boundary).
"""

import hashlib
from typing import TYPE_CHECKING

import httpx
import pytest
from litestar.testing import AsyncTestClient

from sidequest_api.app import create_app
from sidequest_api.domain.private_apps import services as private_apps_services
from sidequest_common.models import Member
from sidequest_common.settings import APISettings, DatabaseSettings, PrivateAppConfig, WebSettings
from tests.conftest import GUILD_ID, TEST_API_KEY
from tests.unit.api.conftest import MEMBER_SESSION_SECRET, _discord_transport, login_as

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from litestar import Litestar
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

ROLE_ID = 555_111
OTHER_ROLE_ID = 555_222
PUBLISHER_KEY = "test-publisher-key"
PUBLISHER_KEY_SHA256 = hashlib.sha256(PUBLISHER_KEY.encode()).hexdigest()
PUBLISHER_HEADERS = {"X-Publisher-Key": PUBLISHER_KEY}
APP_SLUG = "example-app"
APP_REPO = "example-org/example-app"
APPS = "/api/private-apps"

SAMPLE_APP = PrivateAppConfig(
    slug=APP_SLUG,
    name="Example App",
    summary="A private app for testing.",
    repo=APP_REPO,
    role_ids=[str(ROLE_ID)],
    publisher_key_sha256=PUBLISHER_KEY_SHA256,
)


@pytest.fixture(autouse=True)
def _clear_release_cache() -> None:
    """The GitHub release cache is process-wide; tests must not leak it across apps/tests."""
    private_apps_services._release_cache.clear()


@pytest.fixture
def github_state() -> dict:
    """Mutable holder the test updates before calling a release/asset route; read by the mocked transport."""
    return {"release": None, "requests": []}


def _asset(asset_id: int, name: str, size: int) -> dict:
    return {
        "id": asset_id,
        "name": name,
        "size": size,
        "url": f"https://api.github.com/repos/{APP_REPO}/releases/assets/{asset_id}",
    }


def _github_transport(github_state: dict) -> httpx.MockTransport:
    """Fakes GitHub's release/asset endpoints: the latest release, each asset's signed-redirect endpoint, and the
    signed URL itself (so following a redirect to fetch `SHA256SUMS.txt`'s real bytes works)."""

    def handler(request: httpx.Request) -> httpx.Response:
        github_state["requests"].append((request.method, str(request.url), dict(request.headers)))
        path = request.url.path
        if path == f"/repos/{APP_REPO}/releases/latest":
            release = github_state.get("release")
            if release is None:
                return httpx.Response(404, json={"message": "Not Found"})
            return httpx.Response(200, json=release)
        if path.startswith(f"/repos/{APP_REPO}/releases/assets/"):
            asset_id = path.rsplit("/", 1)[-1]
            return httpx.Response(302, headers={"location": f"https://signed.example.invalid/signed/{asset_id}"})
        if path.startswith("/signed/"):
            asset_id = int(path.rsplit("/", 1)[-1])
            body = github_state.get("asset_bodies", {}).get(asset_id)
            if body is None:
                return httpx.Response(404)
            return httpx.Response(200, content=body)
        return httpx.Response(404, json={"message": "Not Found"})

    return httpx.MockTransport(handler)


def _private_apps_web_settings(apps: list[PrivateAppConfig]) -> WebSettings:
    return WebSettings(
        _env_file=None,
        DISCORD_CLIENT_ID="test-client-id",
        DISCORD_CLIENT_SECRET="test-client-secret",
        SESSION_SECRET=MEMBER_SESSION_SECRET,
        GUILD_ID=GUILD_ID,
        PRIVATE_APPS=apps,
        PRIVATE_APPS_GITHUB_TOKEN="gh-test-token",
    )


@pytest.fixture
def private_apps_web_settings() -> WebSettings:
    return _private_apps_web_settings([SAMPLE_APP])


@pytest.fixture
async def private_apps_client(
    database_url: str, private_apps_web_settings: WebSettings, discord_state: dict, github_state: dict
) -> AsyncIterator[AsyncTestClient[Litestar]]:
    app = create_app(
        DatabaseSettings(URL=database_url),
        APISettings(KEY=TEST_API_KEY),
        private_apps_web_settings,
        discord_transport=_discord_transport(discord_state),
        private_apps_github_transport=_github_transport(github_state),
    )
    async with AsyncTestClient(app=app) as client:
        yield client


async def _login(client: AsyncTestClient, discord_state: dict, *, discord_id: int, roles: list[int]) -> int:
    await login_as(client, discord_state, discord_id=discord_id, roles=roles)
    me = (await client.get("/api/me")).json()
    return me["id"]


# ——— List: role access, no sign-in, feature off ———


async def test_list_requires_sign_in(private_apps_client: AsyncTestClient) -> None:
    assert (await private_apps_client.get(APPS)).status_code == 401


async def test_list_is_empty_without_access(private_apps_client: AsyncTestClient, discord_state: dict) -> None:
    await _login(private_apps_client, discord_state, discord_id=1, roles=[OTHER_ROLE_ID])
    response = await private_apps_client.get(APPS)
    assert response.status_code == 200
    assert response.json() == []


async def test_list_shows_apps_the_member_can_access(private_apps_client: AsyncTestClient, discord_state: dict) -> None:
    await _login(private_apps_client, discord_state, discord_id=2, roles=[ROLE_ID])
    response = await private_apps_client.get(APPS)
    assert response.status_code == 200
    assert response.json() == [{"slug": APP_SLUG, "name": "Example App", "summary": "A private app for testing."}]


async def test_list_is_empty_when_no_apps_are_configured(database_url: str, discord_state: dict) -> None:
    app = create_app(
        DatabaseSettings(URL=database_url),
        APISettings(KEY=TEST_API_KEY),
        _private_apps_web_settings([]),
        discord_transport=_discord_transport(discord_state),
    )
    async with AsyncTestClient(app=app) as client:
        await _login(client, discord_state, discord_id=3, roles=[ROLE_ID])
        assert (await client.get(APPS)).json() == []


# ——— Unknown slug and no-access are the identical 404 ———


async def test_unknown_slug_and_no_access_are_identical_404(
    private_apps_client: AsyncTestClient, discord_state: dict
) -> None:
    await _login(private_apps_client, discord_state, discord_id=4, roles=[OTHER_ROLE_ID])
    no_access = await private_apps_client.get(f"{APPS}/{APP_SLUG}/release")
    unknown = await private_apps_client.get(f"{APPS}/does-not-exist/release")
    assert no_access.status_code == unknown.status_code == 404
    assert no_access.json() == unknown.json()


# ——— Publisher key ———


async def test_publisher_key_wrong_is_401(private_apps_client: AsyncTestClient) -> None:
    response = await private_apps_client.put(
        f"{APPS}/{APP_SLUG}/shared/data.bin", content=b"hi", headers={"X-Publisher-Key": "nope"}
    )
    assert response.status_code == 401


async def test_publisher_key_missing_is_401(private_apps_client: AsyncTestClient) -> None:
    response = await private_apps_client.put(f"{APPS}/{APP_SLUG}/shared/data.bin", content=b"hi")
    assert response.status_code == 401


async def test_publisher_key_right_succeeds(private_apps_client: AsyncTestClient) -> None:
    response = await private_apps_client.put(
        f"{APPS}/{APP_SLUG}/shared/data.bin", content=b"hi", headers=PUBLISHER_HEADERS
    )
    assert response.status_code == 200


async def test_publisher_key_unknown_slug_is_404(private_apps_client: AsyncTestClient) -> None:
    response = await private_apps_client.put(
        f"{APPS}/does-not-exist/shared/data.bin", content=b"hi", headers=PUBLISHER_HEADERS
    )
    assert response.status_code == 404


# ——— Shared files: put/get, ETag, access modes, name regex, size cap ———


async def test_shared_put_get_round_trip_and_etag_304(
    private_apps_client: AsyncTestClient, discord_state: dict
) -> None:
    body = bytes(range(256)) * 4
    put_response = await private_apps_client.put(
        f"{APPS}/{APP_SLUG}/shared/data.lua.gz", content=body, headers=PUBLISHER_HEADERS
    )
    assert put_response.status_code == 200
    info = put_response.json()
    assert info["size"] == len(body)
    assert info["sha256"] == hashlib.sha256(body).hexdigest()

    await _login(private_apps_client, discord_state, discord_id=5, roles=[ROLE_ID])
    get_response = await private_apps_client.get(f"{APPS}/{APP_SLUG}/shared/data.lua.gz")
    assert get_response.status_code == 200
    assert get_response.content == body
    etag = get_response.headers["ETag"]

    cached = await private_apps_client.get(f"{APPS}/{APP_SLUG}/shared/data.lua.gz", headers={"If-None-Match": etag})
    assert cached.status_code == 304
    for response in (get_response, cached):
        assert response.headers["Cache-Control"] == "private, no-store"
        assert response.headers["Cloudflare-CDN-Cache-Control"] == "no-store"


async def test_shared_get_by_publisher_key_also_works(private_apps_client: AsyncTestClient) -> None:
    await private_apps_client.put(f"{APPS}/{APP_SLUG}/shared/data.lua.gz", content=b"v1", headers=PUBLISHER_HEADERS)
    response = await private_apps_client.get(f"{APPS}/{APP_SLUG}/shared/data.lua.gz", headers=PUBLISHER_HEADERS)
    assert response.status_code == 200
    assert response.content == b"v1"
    assert response.headers["Cache-Control"] == "private, no-store"
    assert response.headers["Cloudflare-CDN-Cache-Control"] == "no-store"


async def test_shared_get_without_access_or_publisher_key_is_404(
    private_apps_client: AsyncTestClient, discord_state: dict
) -> None:
    await private_apps_client.put(f"{APPS}/{APP_SLUG}/shared/data.lua.gz", content=b"v1", headers=PUBLISHER_HEADERS)
    await _login(private_apps_client, discord_state, discord_id=6, roles=[OTHER_ROLE_ID])
    response = await private_apps_client.get(f"{APPS}/{APP_SLUG}/shared/data.lua.gz")
    assert response.status_code == 404
    assert response.headers["Cache-Control"] == "private, no-store"
    assert response.headers["Cloudflare-CDN-Cache-Control"] == "no-store"


async def test_shared_list(private_apps_client: AsyncTestClient, discord_state: dict) -> None:
    await private_apps_client.put(f"{APPS}/{APP_SLUG}/shared/b.bin", content=b"b", headers=PUBLISHER_HEADERS)
    await private_apps_client.put(f"{APPS}/{APP_SLUG}/shared/a.bin", content=b"a", headers=PUBLISHER_HEADERS)
    await _login(private_apps_client, discord_state, discord_id=7, roles=[ROLE_ID])
    response = await private_apps_client.get(f"{APPS}/{APP_SLUG}/shared")
    assert response.status_code == 200
    names = [entry["name"] for entry in response.json()]
    assert names == ["a.bin", "b.bin"]


async def test_shared_put_bad_name_is_422(private_apps_client: AsyncTestClient) -> None:
    response = await private_apps_client.put(
        f"{APPS}/{APP_SLUG}/shared/Bad Name!.bin", content=b"x", headers=PUBLISHER_HEADERS
    )
    assert response.status_code == 422


async def test_shared_put_over_size_cap_is_413(private_apps_client: AsyncTestClient) -> None:
    too_big = b"x" * (32 * 1024 * 1024 + 1)
    response = await private_apps_client.put(
        f"{APPS}/{APP_SLUG}/shared/big.bin", content=too_big, headers=PUBLISHER_HEADERS
    )
    assert response.status_code == 413


# ——— Contributions: put by member, list/get by publisher, access-based exclusion, size cap ———


async def test_contribution_put_requires_access(private_apps_client: AsyncTestClient, discord_state: dict) -> None:
    await _login(private_apps_client, discord_state, discord_id=8, roles=[OTHER_ROLE_ID])
    response = await private_apps_client.put(f"{APPS}/{APP_SLUG}/contributions/scan.json", content=b"{}")
    assert response.status_code == 404


async def test_contribution_put_then_publisher_list_and_get(
    private_apps_client: AsyncTestClient, discord_state: dict
) -> None:
    member_id = await _login(private_apps_client, discord_state, discord_id=9, roles=[ROLE_ID])
    body = b'{"version": 1}'
    put_response = await private_apps_client.put(f"{APPS}/{APP_SLUG}/contributions/scan.json", content=body)
    assert put_response.status_code == 200
    assert put_response.json()["sha256"] == hashlib.sha256(body).hexdigest()

    listing = await private_apps_client.get(f"{APPS}/{APP_SLUG}/contributions", headers=PUBLISHER_HEADERS)
    assert listing.status_code == 200
    contributions = listing.json()
    assert len(contributions) == 1
    assert contributions[0]["member_id"] == member_id
    assert contributions[0]["name"] == "scan.json"

    get_response = await private_apps_client.get(
        f"{APPS}/{APP_SLUG}/contributions/{member_id}/scan.json", headers=PUBLISHER_HEADERS
    )
    assert get_response.status_code == 200
    assert get_response.content == body


async def test_contribution_put_replaces_previous(private_apps_client: AsyncTestClient, discord_state: dict) -> None:
    member_id = await _login(private_apps_client, discord_state, discord_id=10, roles=[ROLE_ID])
    await private_apps_client.put(f"{APPS}/{APP_SLUG}/contributions/scan.json", content=b"v1")
    await private_apps_client.put(f"{APPS}/{APP_SLUG}/contributions/scan.json", content=b"v2")
    listing = await private_apps_client.get(f"{APPS}/{APP_SLUG}/contributions", headers=PUBLISHER_HEADERS)
    contributions = listing.json()
    assert len(contributions) == 1
    assert contributions[0]["member_id"] == member_id
    get_response = await private_apps_client.get(
        f"{APPS}/{APP_SLUG}/contributions/{member_id}/scan.json", headers=PUBLISHER_HEADERS
    )
    assert get_response.content == b"v2"


async def test_contribution_list_excludes_members_who_lost_the_role(
    private_apps_client: AsyncTestClient, discord_state: dict, db_sessionmaker: async_sessionmaker[AsyncSession]
) -> None:
    member_id = await _login(private_apps_client, discord_state, discord_id=11, roles=[ROLE_ID])
    await private_apps_client.put(f"{APPS}/{APP_SLUG}/contributions/scan.json", content=b"{}")

    async with db_sessionmaker() as session:
        member = await session.get(Member, member_id)
        assert member is not None
        member.roles = [OTHER_ROLE_ID]
        await session.commit()

    listing = await private_apps_client.get(f"{APPS}/{APP_SLUG}/contributions", headers=PUBLISHER_HEADERS)
    assert listing.json() == []


async def test_contribution_put_bad_name_is_422(private_apps_client: AsyncTestClient, discord_state: dict) -> None:
    await _login(private_apps_client, discord_state, discord_id=12, roles=[ROLE_ID])
    response = await private_apps_client.put(f"{APPS}/{APP_SLUG}/contributions/Bad Name!.json", content=b"{}")
    assert response.status_code == 422


async def test_contribution_put_over_size_cap_is_413(private_apps_client: AsyncTestClient, discord_state: dict) -> None:
    await _login(private_apps_client, discord_state, discord_id=13, roles=[ROLE_ID])
    too_big = b"x" * (1024 * 1024 + 1)
    response = await private_apps_client.put(f"{APPS}/{APP_SLUG}/contributions/big.json", content=too_big)
    assert response.status_code == 413


async def test_contribution_list_requires_publisher_key(private_apps_client: AsyncTestClient) -> None:
    assert (await private_apps_client.get(f"{APPS}/{APP_SLUG}/contributions")).status_code == 401


# ——— Release parsing: sums required, unsummed assets dropped ———


def _sha256sums_text(entries: dict[str, bytes]) -> str:
    return "\n".join(f"{hashlib.sha256(data).hexdigest()}  {name}" for name, data in entries.items())


async def test_release_requires_sha256sums(
    private_apps_client: AsyncTestClient, discord_state: dict, github_state: dict
) -> None:
    github_state["release"] = {
        "tag_name": "v1.0.0",
        "published_at": "2026-01-01T00:00:00Z",
        "body": "notes",
        "assets": [_asset(1, "app-1.0.0-linux-x86_64.tar.gz", 100)],
    }
    await _login(private_apps_client, discord_state, discord_id=14, roles=[ROLE_ID])
    response = await private_apps_client.get(f"{APPS}/{APP_SLUG}/release")
    assert response.status_code == 404


async def test_release_omits_sha256sums_and_drops_unsummed_assets(
    private_apps_client: AsyncTestClient, discord_state: dict, github_state: dict
) -> None:
    summed_bytes = b"summed-asset-bytes"
    unsummed_bytes = b"unsummed-asset-bytes"
    sums_text = _sha256sums_text({"app-1.0.0-linux-x86_64.tar.gz": summed_bytes})
    github_state["asset_bodies"] = {100: sums_text.encode()}
    github_state["release"] = {
        "tag_name": "v1.0.0",
        "published_at": "2026-01-01T00:00:00Z",
        "body": "notes",
        "assets": [
            _asset(1, "app-1.0.0-linux-x86_64.tar.gz", len(summed_bytes)),
            _asset(2, "app-1.0.0-unsummed.zip", len(unsummed_bytes)),
            _asset(100, "SHA256SUMS.txt", len(sums_text)),
        ],
    }
    await _login(private_apps_client, discord_state, discord_id=15, roles=[ROLE_ID])
    response = await private_apps_client.get(f"{APPS}/{APP_SLUG}/release")
    assert response.status_code == 200
    data = response.json()
    assert data["tag"] == "v1.0.0"
    assert data["version"] == "1.0.0"
    names = {asset["name"] for asset in data["assets"]}
    assert names == {"app-1.0.0-linux-x86_64.tar.gz"}
    asset = next(a for a in data["assets"] if a["name"] == "app-1.0.0-linux-x86_64.tar.gz")
    assert asset["sha256"] == hashlib.sha256(summed_bytes).hexdigest()


# ——— Asset download: 302 without leaking the token ———


async def test_release_asset_302s_without_leaking_token(
    private_apps_client: AsyncTestClient, discord_state: dict, github_state: dict
) -> None:
    summed_bytes = b"asset-bytes"
    sums_text = _sha256sums_text({"app-1.0.0-linux-x86_64.tar.gz": summed_bytes})
    github_state["asset_bodies"] = {100: sums_text.encode()}
    github_state["release"] = {
        "tag_name": "v1.0.0",
        "published_at": "2026-01-01T00:00:00Z",
        "body": "notes",
        "assets": [
            _asset(1, "app-1.0.0-linux-x86_64.tar.gz", len(summed_bytes)),
            _asset(100, "SHA256SUMS.txt", len(sums_text)),
        ],
    }
    await _login(private_apps_client, discord_state, discord_id=16, roles=[ROLE_ID])
    response = await private_apps_client.get(
        f"{APPS}/{APP_SLUG}/release/assets/app-1.0.0-linux-x86_64.tar.gz", follow_redirects=False
    )
    assert response.status_code == 302
    assert response.headers["location"] == "https://signed.example.invalid/signed/1"
    # The client (browser/companion) never receives GitHub's token, and the server never follows the redirect
    # (and so never sends its Authorization header to the signed URL host).
    assert "authorization" not in {key.lower() for key in response.headers}
    # The sums content (asset id 100) is legitimately fetched server-side to verify the release; the real asset
    # (id 1) must never be fetched server-side, only redirected to.
    asset_signed_url_requests = [
        req for req in github_state["requests"] if req[1] == "https://signed.example.invalid/signed/1"
    ]
    assert asset_signed_url_requests == []


async def test_release_unknown_asset_name_is_404(
    private_apps_client: AsyncTestClient, discord_state: dict, github_state: dict
) -> None:
    summed_bytes = b"asset-bytes"
    sums_text = _sha256sums_text({"app-1.0.0-linux-x86_64.tar.gz": summed_bytes})
    github_state["asset_bodies"] = {100: sums_text.encode()}
    github_state["release"] = {
        "tag_name": "v1.0.0",
        "published_at": "2026-01-01T00:00:00Z",
        "body": "notes",
        "assets": [
            _asset(1, "app-1.0.0-linux-x86_64.tar.gz", len(summed_bytes)),
            _asset(100, "SHA256SUMS.txt", len(sums_text)),
        ],
    }
    await _login(private_apps_client, discord_state, discord_id=17, roles=[ROLE_ID])
    response = await private_apps_client.get(f"{APPS}/{APP_SLUG}/release/assets/nope.zip")
    assert response.status_code == 404
