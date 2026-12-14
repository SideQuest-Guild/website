"""Shared fixtures: the real API on a per-test SQLite file, authenticated with the API key clients send."""

import shutil
from typing import TYPE_CHECKING

import pytest
from advanced_alchemy.base import UUIDAuditBase
from litestar.testing import AsyncTestClient
from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import sidequest_common.models  # noqa: F401  # register tables on UUIDAuditBase.metadata
from sidequest_api.app import create_app
from sidequest_common.settings import APISettings, DatabaseSettings, WebSettings

if TYPE_CHECKING:
    from collections.abc import AsyncIterator
    from pathlib import Path

    from litestar import Litestar

TEST_API_KEY = "test-api-key"
GUILD_ID = 1564671275316543508


@pytest.fixture(scope="session")
def schema_template(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """An empty SQLite database with the full schema, built once per test process and copied for each test."""
    path = tmp_path_factory.mktemp("schema") / "template.db"
    engine = create_engine(f"sqlite:///{path}")
    UUIDAuditBase.metadata.create_all(engine)
    engine.dispose()
    return path


@pytest.fixture
def database_url(tmp_path: Path, schema_template: Path) -> str:
    """SQLite database file with the full schema, fresh per test (a copy of ``schema_template``)."""
    path = tmp_path / "test.db"
    shutil.copyfile(schema_template, path)
    return f"sqlite+aiosqlite:///{path}"


@pytest.fixture
async def db_sessionmaker(database_url: str) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    """Session factory on the test database, for exercising services directly (e.g. concurrent-insert races)."""
    engine = create_async_engine(database_url)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


@pytest.fixture
def api_app(database_url: str) -> Litestar:
    """Fresh app on the per-test database. Web settings ignore the developer's ``.env`` (Discord/Battle.net unset)."""
    return create_app(DatabaseSettings(URL=database_url), APISettings(KEY=TEST_API_KEY), WebSettings(_env_file=None))


@pytest.fixture
async def client(api_app: Litestar) -> AsyncIterator[AsyncTestClient[Litestar]]:
    """HTTP client for the API, already authenticated."""
    async with AsyncTestClient(app=api_app) as test_client:
        test_client.headers["X-API-Key"] = TEST_API_KEY
        yield test_client
