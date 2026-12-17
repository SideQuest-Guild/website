"""Private apps: opaque shared/contribution byte storage, member access checks, and the GitHub-backed release lookup.

The server never parses stored bytes, and never returns the GitHub token. Release lookups are cached
in-process for `RELEASE_CACHE_TTL` so the apps list, Companion downloads and a member's own app don't all hit
GitHub's API on every page load.
"""

from __future__ import annotations

import hashlib
import re
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, cast

import httpx
from litestar.exceptions import HTTPException, NotFoundException
from litestar.status_codes import HTTP_422_UNPROCESSABLE_ENTITY, HTTP_502_BAD_GATEWAY
from sqlalchemy import select
from sqlalchemy.orm import load_only

from sidequest_common.models import Member, PrivateAppFile
from sidequest_common.schemas import (
    PrivateAppContributionInfo,
    PrivateAppFileInfo,
    PrivateAppRelease,
    PrivateAppReleaseAsset,
    PrivateAppSummary,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from sidequest_common.settings import PrivateAppConfig

NAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
INVALID_NAME = "`name` must match `^[a-z0-9][a-z0-9._-]{0,63}$`"
RESERVED_SHARD_NAME_PATTERN = re.compile(r"^terminal(-(0|[1-9][0-9]*))?\.json\.gz$")
"""``terminal.json.gz`` or ``terminal-<non-negative integer>.json.gz``: the trading terminal's reserved shared-file
names. The publisher's `PUT` still writes them normally, but the generic shared-file `GET` below always 404s for
these names (even with the publisher key or a sync token): they are read only through `GET /api/terminal/{name}`,
which is signed-in-session only."""
SHARED_MAX_BYTES = 32 * 1024 * 1024
CONTRIBUTION_MAX_BYTES = 1 * 1024 * 1024
RELEASE_CACHE_TTL = timedelta(minutes=5)
NO_RELEASE = "This app has no release yet"
NO_SUCH_ASSET = "No such release asset"
GITHUB_UNREACHABLE = "GitHub didn't answer"
SHA256SUMS_NAME = "SHA256SUMS.txt"

_SHARED_KIND = "shared"
_CONTRIBUTION_KIND = "contribution"


def _validate_name(name: str) -> None:
    if NAME_PATTERN.fullmatch(name) is None:
        raise HTTPException(status_code=HTTP_422_UNPROCESSABLE_ENTITY, detail=INVALID_NAME)


def etag_for(sha256: str) -> str:
    """The ``ETag`` header value for a stored file's sha256, shared by the private-apps and terminal controllers."""
    return f'"{sha256}"'


def if_none_match_hit(header_value: str | None, sha256: str) -> bool:
    """Whether an ``If-None-Match`` header value matches ``sha256``'s ``ETag`` (or is ``*``)."""
    if header_value is None:
        return False
    wanted = etag_for(sha256)
    return any(candidate.strip() in {wanted, "*"} for candidate in header_value.split(","))


def has_access(member: Member, app: PrivateAppConfig) -> bool:
    """Whether ``member``'s synced Discord roles intersect ``app.role_ids``."""
    return bool({str(role_id) for role_id in member.roles} & set(app.role_ids))


def accessible_apps(member: Member, apps: list[PrivateAppConfig]) -> list[PrivateAppSummary]:
    """Every app ``member`` can access, in configured order."""
    return [
        PrivateAppSummary(slug=app.slug, name=app.name, summary=app.summary) for app in apps if has_access(member, app)
    ]


def _file_info(row: PrivateAppFile) -> PrivateAppFileInfo:
    return PrivateAppFileInfo(name=row.name, size=row.size, sha256=row.sha256, updated_at=row.updated_at)


class PrivateAppsService:
    """Shared/contribution file storage, scoped to one request's database session."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def _row(self, slug: str, kind: str, member_id: int | None, name: str) -> PrivateAppFile | None:
        statement = select(PrivateAppFile).where(
            PrivateAppFile.slug == slug,
            PrivateAppFile.kind == kind,
            PrivateAppFile.member_id == member_id,
            PrivateAppFile.name == name,
        )
        return (await self._session.execute(statement)).scalar_one_or_none()

    async def _put(self, slug: str, kind: str, member_id: int | None, name: str, data: bytes) -> PrivateAppFileInfo:
        _validate_name(name)
        row = await self._row(slug, kind, member_id, name)
        if row is None:
            row = PrivateAppFile(slug=slug, kind=kind, member_id=member_id, name=name)
            self._session.add(row)
        row.data = data
        row.size = len(data)
        row.sha256 = hashlib.sha256(data).hexdigest()
        await self._session.commit()
        return _file_info(row)

    async def put_shared(self, slug: str, name: str, data: bytes) -> PrivateAppFileInfo:
        """Replace (or create) one app's shared file ``name``."""
        return await self._put(slug, _SHARED_KIND, None, name, data)

    async def get_shared(self, slug: str, name: str) -> PrivateAppFile | None:
        """The stored shared file, or ``None``. 422 for an invalid name."""
        _validate_name(name)
        return await self._row(slug, _SHARED_KIND, None, name)

    async def list_shared(self, slug: str) -> list[PrivateAppFileInfo]:
        """Every shared file for ``slug``, sorted by name.

        Excludes the terminal's reserved shard names (they're never listed or downloaded through this generic
        route, see ``RESERVED_SHARD_NAME_PATTERN``), and never loads a row's (possibly large) ``data`` column,
        only the metadata columns ``PrivateAppFileInfo`` needs.
        """
        statement = (
            select(PrivateAppFile)
            .options(
                load_only(PrivateAppFile.name, PrivateAppFile.size, PrivateAppFile.sha256, PrivateAppFile.updated_at)
            )
            .where(
                PrivateAppFile.slug == slug,
                PrivateAppFile.kind == _SHARED_KIND,
                PrivateAppFile.name != "terminal.json.gz",
                PrivateAppFile.name.not_like("terminal-%.json.gz"),
            )
            .order_by(PrivateAppFile.name)
        )
        rows = (await self._session.execute(statement)).scalars().all()
        return [_file_info(row) for row in rows]

    async def put_contribution(self, slug: str, member_id: int, name: str, data: bytes) -> PrivateAppFileInfo:
        """Replace (or create) ``member_id``'s contribution ``name``."""
        return await self._put(slug, _CONTRIBUTION_KIND, member_id, name, data)

    async def get_contribution(self, slug: str, member_id: int, name: str) -> PrivateAppFile | None:
        """One member's stored contribution, or ``None``. 422 for an invalid name."""
        _validate_name(name)
        return await self._row(slug, _CONTRIBUTION_KIND, member_id, name)

    async def _members_with_access(self, role_ids: list[str]) -> set[int]:
        statement = select(Member.id, Member.roles).where(Member.is_guild_member.is_(True))
        rows = (await self._session.execute(statement)).all()
        wanted = set(role_ids)
        return {member_id for member_id, roles in rows if wanted & {str(role_id) for role_id in roles}}

    async def list_contributions(
        self, app: PrivateAppConfig, *, since: datetime | None = None
    ) -> list[PrivateAppContributionInfo]:
        """Every contribution from a member who currently has access, sorted by member then name."""
        access_ids = await self._members_with_access(app.role_ids)
        if not access_ids:
            return []
        statement = (
            select(PrivateAppFile)
            .where(
                PrivateAppFile.slug == app.slug,
                PrivateAppFile.kind == _CONTRIBUTION_KIND,
                PrivateAppFile.member_id.in_(access_ids),
            )
            .order_by(PrivateAppFile.member_id, PrivateAppFile.name)
        )
        if since is not None:
            statement = statement.where(PrivateAppFile.updated_at >= since)
        rows = (await self._session.execute(statement)).scalars().all()
        return [
            PrivateAppContributionInfo(
                member_id=cast("int", row.member_id),
                name=row.name,
                size=row.size,
                sha256=row.sha256,
                updated_at=row.updated_at,
            )
            for row in rows
        ]


# ---------------------------------------------------------------------------------------------------------------
# GitHub releases: latest release + SHA256SUMS parsing, cached in-process; asset download via a short-lived
# signed redirect URL fetched server-side, never forwarding the GitHub token to the client.
# ---------------------------------------------------------------------------------------------------------------

_release_cache: dict[str, tuple[datetime, PrivateAppRelease, dict[str, int]]] = {}


_SHA256SUM_LINE_PARTS = 2


def _parse_sha256sums(text: str) -> dict[str, str]:
    """Parses a `sha256sum`-format listing (``<hex digest>  <name>``, an optional leading `*` for binary mode)."""
    sums: dict[str, str] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        parts = stripped.split(maxsplit=1)
        if len(parts) != _SHA256SUM_LINE_PARTS:
            continue
        digest, name = parts
        sums[name.lstrip("*")] = digest.lower()
    return sums


async def _get_json(github: httpx.AsyncClient, path: str) -> dict:
    try:
        response = await github.get(path)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=HTTP_502_BAD_GATEWAY, detail=GITHUB_UNREACHABLE) from exc
    if response.status_code == httpx.codes.NOT_FOUND:
        raise NotFoundException(NO_RELEASE)
    if response.status_code != httpx.codes.OK:
        raise HTTPException(status_code=HTTP_502_BAD_GATEWAY, detail=GITHUB_UNREACHABLE)
    return response.json()


async def _cached_release(app: PrivateAppConfig, github: httpx.AsyncClient) -> tuple[PrivateAppRelease, dict[str, int]]:
    """``(release, {asset_name: github_asset_id})``, refetched from GitHub once every `RELEASE_CACHE_TTL`."""
    now = datetime.now(UTC)
    cached = _release_cache.get(app.slug)
    if cached is not None and now - cached[0] < RELEASE_CACHE_TTL:
        return cached[1], cached[2]
    raw = await _get_json(github, f"/repos/{app.repo}/releases/latest")
    assets = raw.get("assets", [])
    sums_asset = next((asset for asset in assets if asset["name"] == SHA256SUMS_NAME), None)
    if sums_asset is None:
        raise NotFoundException(NO_RELEASE)
    try:
        sums_response = await github.get(
            sums_asset["url"], headers={"Accept": "application/octet-stream"}, follow_redirects=True
        )
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=HTTP_502_BAD_GATEWAY, detail=GITHUB_UNREACHABLE) from exc
    if sums_response.status_code != httpx.codes.OK:
        raise HTTPException(status_code=HTTP_502_BAD_GATEWAY, detail=GITHUB_UNREACHABLE)
    sums = _parse_sha256sums(sums_response.text)
    kept = [asset for asset in assets if asset["name"] != SHA256SUMS_NAME and asset["name"] in sums]
    tag = raw["tag_name"]
    release = PrivateAppRelease(
        tag=tag,
        version=tag.removeprefix("v"),
        published_at=raw["published_at"],
        notes=raw.get("body") or "",
        assets=[
            PrivateAppReleaseAsset(name=asset["name"], size=asset["size"], sha256=sums[asset["name"]]) for asset in kept
        ],
    )
    asset_ids = {asset["name"]: asset["id"] for asset in kept}
    _release_cache[app.slug] = (now, release, asset_ids)
    return release, asset_ids


async def fetch_release(app: PrivateAppConfig, github: httpx.AsyncClient) -> PrivateAppRelease:
    """The app's latest GitHub release, cached in-process. 404 if there's no release (or no `SHA256SUMS.txt`)."""
    release, _asset_ids = await _cached_release(app, github)
    return release


async def fetch_asset_redirect_url(app: PrivateAppConfig, name: str, github: httpx.AsyncClient) -> str:
    """GitHub's short-lived signed URL for one release asset. 404 for an unknown or unsummed asset name."""
    _release, asset_ids = await _cached_release(app, github)
    asset_id = asset_ids.get(name)
    if asset_id is None:
        raise NotFoundException(NO_SUCH_ASSET)
    try:
        response = await github.get(
            f"/repos/{app.repo}/releases/assets/{asset_id}",
            headers={"Accept": "application/octet-stream"},
            follow_redirects=False,
        )
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=HTTP_502_BAD_GATEWAY, detail=GITHUB_UNREACHABLE) from exc
    location = response.headers.get("location")
    if response.status_code != httpx.codes.FOUND or location is None:
        raise HTTPException(status_code=HTTP_502_BAD_GATEWAY, detail=GITHUB_UNREACHABLE)
    return location
