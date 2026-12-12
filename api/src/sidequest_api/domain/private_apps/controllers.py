"""Private apps: members-only distribution of apps shared with an allowlisted Discord role, under ``/api/private-apps``.

Mirrors the private-apps contract (local://private-apps-contract.md): names, repos and keys live only in
``WebSettings.PRIVATE_APPS``/the database, never in this public repo's code, tests or docs.
"""

from datetime import datetime
from typing import Annotated

import httpx
from litestar import Controller, Request, Response, get, put
from litestar.datastructures import ResponseHeader
from litestar.di import NamedDependency, Provide
from litestar.exceptions import HTTPException
from litestar.openapi.datastructures import ResponseSpec
from litestar.params import Parameter, RawBody
from litestar.response import Redirect
from litestar.status_codes import HTTP_304_NOT_MODIFIED, HTTP_422_UNPROCESSABLE_ENTITY

from sidequest_api.domain.private_apps.dependencies import (
    provide_github_client,
    provide_private_apps_service,
    require_app_config,
    require_member_access,
    require_publisher_key,
    require_shared_access,
)
from sidequest_api.domain.private_apps.services import (
    CONTRIBUTION_MAX_BYTES,
    SHARED_MAX_BYTES,
    PrivateAppsService,
    accessible_apps,
    fetch_asset_redirect_url,
    fetch_release,
)
from sidequest_api.lib.member_auth import provide_optional_member_or_sync_token
from sidequest_api.lib.openapi import (
    BAD_PUBLISHER_KEY,
    BAD_SYNC_OR_SESSION,
    NO_SUCH_PRIVATE_APP,
    SECURITY_PRIVATE_APPS_MEMBER_OR_PUBLISHER,
    SECURITY_PRIVATE_APPS_PUBLISHER,
    SECURITY_SESSION_OR_SYNC_TOKEN,
)
from sidequest_common.models import Member
from sidequest_common.schemas import (
    PrivateAppContributionInfo,
    PrivateAppFileInfo,
    PrivateAppRelease,
    PrivateAppSummary,
)
from sidequest_common.settings import WebSettings

TAG = "Private apps"
NO_STORE = ResponseHeader(name="Cache-Control", value="no-store")
_BAD_NAME = ResponseSpec(None, description="`name` does not match `^[a-z0-9][a-z0-9._-]{0,63}$`.")
_NO_FILE = ResponseSpec(None, description="No file has this name.")
_NO_APP_OR_RELEASE = ResponseSpec(None, description="No such app (or you lack access to it), or it has no release yet.")
_NO_APP_OR_FILE = ResponseSpec(None, description="No such app (or you lack access to it), or no file has this name.")
_SLUG = Annotated[str, Parameter(description="The private app's slug.")]
_NAME = Annotated[str, Parameter(description="The file's name.")]
_MEMBER_ID = Annotated[int, Parameter(description="The contributing member's id.")]


def _etag(sha256: str) -> str:
    return f'"{sha256}"'


def _if_none_match_hit(header_value: str | None, sha256: str) -> bool:
    if header_value is None:
        return False
    wanted = _etag(sha256)
    return any(candidate.strip() in {wanted, "*"} for candidate in header_value.split(","))


def _parse_since(value: str | None) -> datetime | None:
    if value is None:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError as exc:
        raise HTTPException(status_code=HTTP_422_UNPROCESSABLE_ENTITY, detail="`since` must be ISO 8601") from exc


class PrivateAppsController(Controller):
    """``/api/private-apps``: the apps the caller can access."""

    path = "/api/private-apps"
    tags = [TAG]
    security = SECURITY_SESSION_OR_SYNC_TOKEN

    @get(
        "/",
        operation_id="ListPrivateApps",
        response_headers=[NO_STORE],
        summary="List private apps",
        description=(
            "Every private app whose Discord role the caller's synced roles intersect. Empty if none, or if the "
            "site has no private apps configured."
        ),
        response_description="Apps the caller can access.",
        responses={401: BAD_SYNC_OR_SESSION},
    )
    async def list_apps(
        self, web_settings: NamedDependency[WebSettings], member_or_sync_token: NamedDependency[Member]
    ) -> list[PrivateAppSummary]:
        return accessible_apps(member_or_sync_token, web_settings.PRIVATE_APPS)


class PrivateAppReleaseController(Controller):
    """``/api/private-apps/{slug}/release``: the app's latest GitHub release and asset downloads."""

    path = "/api/private-apps/{slug:str}/release"
    tags = [TAG]
    security = SECURITY_SESSION_OR_SYNC_TOKEN
    dependencies = {"github": Provide(provide_github_client)}

    @get(
        "/",
        operation_id="GetPrivateAppRelease",
        response_headers=[NO_STORE],
        summary="Get a private app's latest release",
        description=(
            "Returns the app's latest GitHub release: tag, version (the tag without a leading `v`), publish "
            "time, notes, and every asset with a matching entry in the release's `SHA256SUMS.txt` (which is "
            "itself omitted). Cached in-process for about 5 minutes."
        ),
        response_description="The latest release.",
        responses={401: BAD_SYNC_OR_SESSION, 404: _NO_APP_OR_RELEASE},
    )
    async def get_release(
        self,
        slug: _SLUG,
        web_settings: NamedDependency[WebSettings],
        member_or_sync_token: NamedDependency[Member],
        github: NamedDependency[httpx.AsyncClient],
    ) -> PrivateAppRelease:
        app = require_app_config(slug, web_settings)
        require_member_access(member_or_sync_token, app)
        return await fetch_release(app, github)

    @get(
        "/assets/{name:str}",
        operation_id="GetPrivateAppReleaseAsset",
        response_headers=[NO_STORE],
        summary="Download a private app release asset",
        description=(
            "Redirects (302) to GitHub's short-lived signed URL for one release asset, fetched server-side with "
            "the configured GitHub token; the token never reaches the client."
        ),
        response_description="A redirect to the asset's signed download URL.",
        responses={401: BAD_SYNC_OR_SESSION, 404: NO_SUCH_PRIVATE_APP},
    )
    async def get_asset(
        self,
        slug: _SLUG,
        name: _NAME,
        web_settings: NamedDependency[WebSettings],
        member_or_sync_token: NamedDependency[Member],
        github: NamedDependency[httpx.AsyncClient],
    ) -> Redirect:
        app = require_app_config(slug, web_settings)
        require_member_access(member_or_sync_token, app)
        url = await fetch_asset_redirect_url(app, name, github)
        return Redirect(url)


class PrivateAppSharedController(Controller):
    """``/api/private-apps/{slug}/shared``: the app owner's published shared file, read by access or the publisher."""

    path = "/api/private-apps/{slug:str}/shared"
    tags = [TAG]
    dependencies = {"private_apps_service": Provide(provide_private_apps_service)}

    @get(
        "/",
        operation_id="ListPrivateAppSharedFiles",
        security=SECURITY_PRIVATE_APPS_MEMBER_OR_PUBLISHER,
        response_headers=[NO_STORE],
        dependencies={"optional_member": Provide(provide_optional_member_or_sync_token)},
        summary="List a private app's shared files",
        description="Lists every shared file for the app, sorted by name. Needs access, or the app's publisher key.",
        response_description="Every shared file's name, size, sha256 and update time.",
        responses={404: NO_SUCH_PRIVATE_APP},
    )
    async def list_shared(
        self,
        request: Request,
        slug: _SLUG,
        web_settings: NamedDependency[WebSettings],
        optional_member: NamedDependency[Member | None],
        private_apps_service: NamedDependency[PrivateAppsService],
    ) -> list[PrivateAppFileInfo]:
        app = require_app_config(slug, web_settings)
        require_shared_access(request, app, optional_member)
        return await private_apps_service.list_shared(slug)

    @put(
        "/{name:str}",
        operation_id="PutPrivateAppSharedFile",
        security=SECURITY_PRIVATE_APPS_PUBLISHER,
        request_max_body_size=SHARED_MAX_BYTES,
        response_headers=[NO_STORE],
        summary="Store a private app's shared file",
        description=(
            "Replaces (or creates) one named shared file with opaque bytes (`application/octet-stream`), up to "
            "32 MiB. Needs the app's `X-Publisher-Key`. `name` must match `^[a-z0-9][a-z0-9._-]{0,63}$`."
        ),
        response_description="The stored file's name, size, sha256 and update time.",
        responses={
            401: BAD_PUBLISHER_KEY,
            404: NO_SUCH_PRIVATE_APP,
            413: ResponseSpec(None, description="The body is over 32 MiB."),
            422: _BAD_NAME,
        },
    )
    async def put_shared(  # noqa: PLR0917 - every segment is a distinct path id/dependency the route needs
        self,
        request: Request,
        slug: _SLUG,
        name: _NAME,
        body: RawBody,
        web_settings: NamedDependency[WebSettings],
        private_apps_service: NamedDependency[PrivateAppsService],
    ) -> PrivateAppFileInfo:
        app = require_app_config(slug, web_settings)
        require_publisher_key(request, app)
        return await private_apps_service.put_shared(slug, name, bytes(body))

    @get(
        "/{name:str}",
        operation_id="GetPrivateAppSharedFile",
        security=SECURITY_PRIVATE_APPS_MEMBER_OR_PUBLISHER,
        dependencies={"optional_member": Provide(provide_optional_member_or_sync_token)},
        summary="Get a private app's shared file",
        description=(
            "Returns one shared file's raw bytes (`application/octet-stream`), with an `ETag` of its sha256. "
            "Send `If-None-Match` with a previous `ETag` to get 304 when the file is unchanged. Needs access, "
            "or the app's publisher key."
        ),
        response_description="The file's raw bytes, or 304 if unchanged since `If-None-Match`.",
        responses={
            304: ResponseSpec(None, description="The file is unchanged since `If-None-Match`."),
            404: _NO_APP_OR_FILE,
            422: _BAD_NAME,
        },
    )
    async def get_shared(  # noqa: PLR0917 - every segment is a distinct path id/dependency the route needs
        self,
        request: Request,
        slug: _SLUG,
        name: _NAME,
        web_settings: NamedDependency[WebSettings],
        optional_member: NamedDependency[Member | None],
        private_apps_service: NamedDependency[PrivateAppsService],
    ) -> Response[bytes]:
        app = require_app_config(slug, web_settings)
        require_shared_access(request, app, optional_member)
        row = await private_apps_service.get_shared(slug, name)
        if row is None:
            raise HTTPException(status_code=404, detail=_NO_FILE.description)
        headers = {"ETag": _etag(row.sha256)}
        if _if_none_match_hit(request.headers.get("If-None-Match"), row.sha256):
            return Response(content=b"", status_code=HTTP_304_NOT_MODIFIED, headers=headers)
        return Response(content=row.data, media_type="application/octet-stream", headers=headers)


class PrivateAppContributionsController(Controller):
    """``/api/private-apps/{slug}/contributions``: members' uploaded contributions, read by the publisher only."""

    path = "/api/private-apps/{slug:str}/contributions"
    tags = [TAG]
    dependencies = {"private_apps_service": Provide(provide_private_apps_service)}

    @put(
        "/{name:str}",
        operation_id="PutPrivateAppContribution",
        security=SECURITY_SESSION_OR_SYNC_TOKEN,
        request_max_body_size=CONTRIBUTION_MAX_BYTES,
        response_headers=[NO_STORE],
        summary="Store a private app contribution",
        description=(
            "Replaces (or creates) the caller's own contribution, stored per (app, member, name), with opaque "
            "bytes (`application/octet-stream`), up to 1 MiB. Needs access. `name` must match "
            "`^[a-z0-9][a-z0-9._-]{0,63}$`."
        ),
        response_description="The stored contribution's name, size, sha256 and update time.",
        responses={
            401: BAD_SYNC_OR_SESSION,
            404: NO_SUCH_PRIVATE_APP,
            413: ResponseSpec(None, description="The body is over 1 MiB."),
            422: _BAD_NAME,
        },
    )
    async def put_contribution(  # noqa: PLR0917 - every segment is a distinct path id/dependency the route needs
        self,
        slug: _SLUG,
        name: _NAME,
        body: RawBody,
        web_settings: NamedDependency[WebSettings],
        member_or_sync_token: NamedDependency[Member],
        private_apps_service: NamedDependency[PrivateAppsService],
    ) -> PrivateAppFileInfo:
        app = require_app_config(slug, web_settings)
        require_member_access(member_or_sync_token, app)
        return await private_apps_service.put_contribution(slug, member_or_sync_token.id, name, bytes(body))

    @get(
        "/",
        operation_id="ListPrivateAppContributions",
        security=SECURITY_PRIVATE_APPS_PUBLISHER,
        response_headers=[NO_STORE],
        summary="List a private app's contributions",
        description=(
            "Lists every current contribution from a member who still has access, sorted by member then name. "
            "Needs the app's `X-Publisher-Key`. `since` (ISO 8601) limits to contributions stored at or after it."
        ),
        response_description="Every accessible member's latest contributions.",
        responses={
            401: BAD_PUBLISHER_KEY,
            404: NO_SUCH_PRIVATE_APP,
            422: ResponseSpec(None, description="`since` is not ISO 8601."),
        },
    )
    async def list_contributions(
        self,
        request: Request,
        slug: _SLUG,
        web_settings: NamedDependency[WebSettings],
        private_apps_service: NamedDependency[PrivateAppsService],
        since: Annotated[
            str | None, Parameter(description="Only contributions stored at or after this ISO 8601 time.")
        ] = None,
    ) -> list[PrivateAppContributionInfo]:
        app = require_app_config(slug, web_settings)
        require_publisher_key(request, app)
        return await private_apps_service.list_contributions(app, since=_parse_since(since))

    @get(
        "/{member_id:int}/{name:str}",
        operation_id="GetPrivateAppContribution",
        security=SECURITY_PRIVATE_APPS_PUBLISHER,
        response_headers=[NO_STORE],
        summary="Get a private app contribution",
        description="Returns one member's stored contribution's raw bytes. Needs the app's `X-Publisher-Key`.",
        response_description="The contribution's raw bytes.",
        responses={401: BAD_PUBLISHER_KEY, 404: _NO_APP_OR_FILE, 422: _BAD_NAME},
    )
    async def get_contribution(  # noqa: PLR0917 - every segment is a distinct path id/dependency the route needs
        self,
        request: Request,
        slug: _SLUG,
        member_id: _MEMBER_ID,
        name: _NAME,
        web_settings: NamedDependency[WebSettings],
        private_apps_service: NamedDependency[PrivateAppsService],
    ) -> Response[bytes]:
        app = require_app_config(slug, web_settings)
        require_publisher_key(request, app)
        row = await private_apps_service.get_contribution(slug, member_id, name)
        if row is None:
            raise HTTPException(status_code=404, detail=_NO_FILE.description)
        return Response(content=row.data, media_type="application/octet-stream")
