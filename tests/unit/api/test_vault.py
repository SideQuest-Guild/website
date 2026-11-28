"""The vault: the key guard, raw-byte storage, optimistic concurrency, and caching."""

from typing import TYPE_CHECKING

import pytest
from litestar.testing import AsyncTestClient
from pydantic import SecretStr

from sidequest_api.app import create_app
from sidequest_common.settings import APISettings, DatabaseSettings, WebSettings
from tests.conftest import TEST_API_KEY

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from litestar import Litestar

VAULT_KEY = "vault-test-key"
KEYED = {"X-Vault-Key": VAULT_KEY}
VAULT = "/api/vault"


def _app(database_url: str, web_settings: WebSettings) -> Litestar:
    return create_app(DatabaseSettings(URL=database_url), APISettings(KEY=TEST_API_KEY), web_settings)


@pytest.fixture
def vault_web_settings() -> WebSettings:
    """``WebSettings`` with a vault key set, ignoring the developer's ``.env``."""
    return WebSettings(_env_file=None, VAULT_KEY=SecretStr(VAULT_KEY))


@pytest.fixture
async def vault_client(database_url: str, vault_web_settings: WebSettings) -> AsyncIterator[AsyncTestClient[Litestar]]:
    """A client for the app with a vault key set."""
    async with AsyncTestClient(app=_app(database_url, vault_web_settings)) as client:
        yield client


async def test_vault_is_off_without_a_key(database_url: str) -> None:
    unset_settings = WebSettings(_env_file=None)
    async with AsyncTestClient(app=_app(database_url, unset_settings)) as unset:
        assert (await unset.put(f"{VAULT}/a.txt", content=b"hi", headers=KEYED)).status_code == 503
        assert (await unset.get(f"{VAULT}/a.txt", headers=KEYED)).status_code == 503
        assert (await unset.get(VAULT, headers=KEYED)).status_code == 503
        assert (await unset.delete(f"{VAULT}/a.txt", headers=KEYED)).status_code == 503


async def test_wrong_or_missing_key_is_401(vault_client: AsyncTestClient) -> None:
    assert (await vault_client.put(f"{VAULT}/a.txt", content=b"hi")).status_code == 401
    assert (
        await vault_client.put(f"{VAULT}/a.txt", content=b"hi", headers={"X-Vault-Key": "wrong"})
    ).status_code == 401
    assert (await vault_client.get(f"{VAULT}/a.txt")).status_code == 401
    assert (await vault_client.get(VAULT)).status_code == 401
    assert (await vault_client.delete(f"{VAULT}/a.txt")).status_code == 401


async def test_put_get_round_trip_is_exact_bytes(vault_client: AsyncTestClient) -> None:
    body = bytes(range(256)) * 4
    put_response = await vault_client.put(f"{VAULT}/sv-pc.lua.gz.enc", content=body, headers=KEYED)
    assert put_response.status_code == 200
    info = put_response.json()
    assert info["name"] == "sv-pc.lua.gz.enc"
    assert info["size"] == len(body)
    assert len(info["sha256"]) == 64

    get_response = await vault_client.get(f"{VAULT}/sv-pc.lua.gz.enc", headers=KEYED)
    assert get_response.status_code == 200
    assert get_response.content == body
    assert get_response.headers["content-type"] == "application/octet-stream"
    assert get_response.headers["etag"] == f'"{info["sha256"]}"'
    assert "last-modified" in get_response.headers


async def test_etag_matches_and_304s(vault_client: AsyncTestClient) -> None:
    body = b"first version"
    put_response = await vault_client.put(f"{VAULT}/meta-pc.json.enc", content=body, headers=KEYED)
    etag = put_response.json()["sha256"]

    hit = await vault_client.get(f"{VAULT}/meta-pc.json.enc", headers={**KEYED, "If-None-Match": f'"{etag}"'})
    assert hit.status_code == 304
    assert hit.content == b""

    miss = await vault_client.get(f"{VAULT}/meta-pc.json.enc", headers={**KEYED, "If-None-Match": '"stale"'})
    assert miss.status_code == 200
    assert miss.content == body


async def test_if_match_fails_on_mismatch_and_succeeds_on_match(vault_client: AsyncTestClient) -> None:
    first = await vault_client.put(f"{VAULT}/sv-mac.lua.gz.enc", content=b"v1", headers=KEYED)
    sha_v1 = first.json()["sha256"]

    stale_write = await vault_client.put(
        f"{VAULT}/sv-mac.lua.gz.enc", content=b"v2", headers={**KEYED, "If-Match": "0" * 64}
    )
    assert stale_write.status_code == 412

    fresh_write = await vault_client.put(
        f"{VAULT}/sv-mac.lua.gz.enc", content=b"v2", headers={**KEYED, "If-Match": sha_v1}
    )
    assert fresh_write.status_code == 200
    assert fresh_write.json()["sha256"] != sha_v1

    get_response = await vault_client.get(f"{VAULT}/sv-mac.lua.gz.enc", headers=KEYED)
    assert get_response.content == b"v2"


async def test_if_match_412s_when_nothing_is_stored_yet(vault_client: AsyncTestClient) -> None:
    response = await vault_client.put(f"{VAULT}/new.enc", content=b"v1", headers={**KEYED, "If-Match": "0" * 64})
    assert response.status_code == 412


async def test_put_over_16_mib_is_413(vault_client: AsyncTestClient) -> None:
    too_big = b"x" * (16 * 1024 * 1024 + 1)
    response = await vault_client.put(f"{VAULT}/big.enc", content=too_big, headers=KEYED)
    assert response.status_code == 413


async def test_bad_name_is_422(vault_client: AsyncTestClient) -> None:
    assert (await vault_client.put(f"{VAULT}/Bad Name!.enc", content=b"x", headers=KEYED)).status_code == 422
    assert (await vault_client.put(f"{VAULT}/.enc", content=b"x", headers=KEYED)).status_code == 422
    assert (await vault_client.get(f"{VAULT}/Bad Name!.enc", headers=KEYED)).status_code == 422
    assert (await vault_client.delete(f"{VAULT}/Bad Name!.enc", headers=KEYED)).status_code == 422


async def test_list_is_sorted_by_name(vault_client: AsyncTestClient) -> None:
    await vault_client.put(f"{VAULT}/meta-pc.json.enc", content=b"m", headers=KEYED)
    await vault_client.put(f"{VAULT}/sv-mac.lua.gz.enc", content=b"s", headers=KEYED)

    response = await vault_client.get(VAULT, headers=KEYED)
    assert response.status_code == 200
    names = [f["name"] for f in response.json()["files"]]
    assert names == sorted(names)
    assert set(names) == {"meta-pc.json.enc", "sv-mac.lua.gz.enc"}


async def test_delete_is_204_then_404(vault_client: AsyncTestClient) -> None:
    await vault_client.put(f"{VAULT}/gone.enc", content=b"x", headers=KEYED)
    first = await vault_client.delete(f"{VAULT}/gone.enc", headers=KEYED)
    assert first.status_code == 204
    second = await vault_client.delete(f"{VAULT}/gone.enc", headers=KEYED)
    assert second.status_code == 404


async def test_get_unknown_name_is_404(vault_client: AsyncTestClient) -> None:
    response = await vault_client.get(f"{VAULT}/nope.enc", headers=KEYED)
    assert response.status_code == 404
