"""DI providers for the private apps domain: per-app config lookup, member access, and the publisher key guard.

Access to one app is session-or-sync-token membership (the shared ``member_or_sync_token``/``optional_member``
guards) AND a role match against that app's ``role_ids``; an unknown slug and a known slug the caller can't
access raise the identical 404, so a member can never learn whether an app they lack access to even exists.
"""

from __future__ import annotations

import hashlib
import hmac
from typing import TYPE_CHECKING

import httpx
from litestar.datastructures import State  # noqa: TC002 - a Litestar DI target, needs a real type
from litestar.di import NamedDependency  # noqa: TC002 - a Litestar DI target, needs a real type
from litestar.exceptions import NotAuthorizedException, NotFoundException
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: TC002 - a Litestar DI target, needs a real type

from sidequest_api.domain.private_apps.services import PrivateAppsService, has_access
from sidequest_common.settings import WebSettings  # noqa: TC001 - a Litestar DI target, needs a real type

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from litestar import Request

    from sidequest_common.models import Member
    from sidequest_common.settings import PrivateAppConfig

PUBLISHER_KEY_HEADER = "X-Publisher-Key"
GITHUB_API_BASE = "https://api.github.com"
GITHUB_TRANSPORT_STATE_KEY = "private_apps_github_transport"
NO_SUCH_APP = "No such private app"
BAD_PUBLISHER_KEY = "Missing or invalid publisher key"


async def provide_private_apps_service(db_session: NamedDependency[AsyncSession]) -> PrivateAppsService:
    """A ``PrivateAppsService`` bound to the request's session."""
    return PrivateAppsService(db_session)


async def provide_github_client(
    state: State, web_settings: NamedDependency[WebSettings]
) -> AsyncIterator[httpx.AsyncClient]:
    """Per-request GitHub REST client, authenticated with ``PRIVATE_APPS_GITHUB_TOKEN`` if set.

    Tests set ``state[GITHUB_TRANSPORT_STATE_KEY]`` to a mock transport.
    """
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    token = web_settings.PRIVATE_APPS_GITHUB_TOKEN
    if token is not None:
        headers["Authorization"] = f"Bearer {token.get_secret_value()}"
    transport = state.get(GITHUB_TRANSPORT_STATE_KEY)
    async with httpx.AsyncClient(base_url=GITHUB_API_BASE, headers=headers, transport=transport) as client:
        yield client


def require_app_config(slug: str, web_settings: WebSettings) -> PrivateAppConfig:
    """The matching ``PrivateAppConfig`` for ``slug``.

    404 with the same message as "caller lacks access" whenever the feature is off or ``slug`` isn't configured,
    so unconfigured and inaccessible apps look identical.
    """
    for app in web_settings.PRIVATE_APPS:
        if app.slug == slug:
            return app
    raise NotFoundException(NO_SUCH_APP)


def require_member_access(member: Member, app: PrivateAppConfig) -> None:
    """404 (not 403: no existence oracle) unless ``member``'s synced Discord roles intersect ``app.role_ids``."""
    if not has_access(member, app):
        raise NotFoundException(NO_SUCH_APP)


def require_publisher_key(request: Request, app: PrivateAppConfig) -> None:
    """401 unless ``X-Publisher-Key`` hashes (sha256) to ``app.publisher_key_sha256``, compared constant-time."""
    supplied = request.headers.get(PUBLISHER_KEY_HEADER, "")
    digest = hashlib.sha256(supplied.encode()).hexdigest()
    if not hmac.compare_digest(digest, app.publisher_key_sha256):
        raise NotAuthorizedException(BAD_PUBLISHER_KEY)


def require_shared_access(request: Request, app: PrivateAppConfig, optional_member: Member | None) -> None:
    """Shared-file read access: the publisher key if sent (401 if wrong), else member access (404 if none)."""
    if PUBLISHER_KEY_HEADER in request.headers:
        require_publisher_key(request, app)
        return
    if optional_member is None or not optional_member.is_guild_member or not has_access(optional_member, app):
        raise NotFoundException(NO_SUCH_APP)
