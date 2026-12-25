"""``/api/terminal``: the trading terminal's identity, default market gathering overview, and gzip history shards.

Session-only (no sync token, no publisher key): the terminal is a signed-in member-hub feature, gated on the one
``WEB_PRIVATE_APPS`` entry marked ``terminal: true`` and the caller's synced Discord roles, the same
role-intersection rule as every other private app (``sidequest_api.domain.private_apps``). Its reserved shard
names (``terminal.json.gz``, ``terminal-<n>.json.gz``) are published through the existing private-apps
shared-file ``PUT``, but read only here: the generic ``GET /api/private-apps/{slug}/shared/{name}`` always 404s
for these names, even with a sync token or the publisher key (see
``private_apps.services.RESERVED_SHARD_NAME_PATTERN``). Only the explicit share action decodes chart data.
"""

from typing import Annotated, Literal

import httpx
from litestar import Controller, Request, Response, get, post
from litestar.di import NamedDependency, Provide
from litestar.exceptions import HTTPException
from litestar.openapi.datastructures import ResponseSpec
from litestar.params import JSONBody, Parameter
from litestar.status_codes import HTTP_304_NOT_MODIFIED, HTTP_422_UNPROCESSABLE_ENTITY
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from sidequest_api.domain.market.gathering import GATHERED
from sidequest_api.domain.private_apps.dependencies import provide_private_apps_service
from sidequest_api.domain.private_apps.services import (
    RESERVED_SHARD_NAME_PATTERN,
    PrivateAppsService,
    etag_for,
    if_none_match_hit,
)
from sidequest_api.domain.terminal.dependencies import require_terminal_access
from sidequest_api.domain.terminal.sharing import share_chart
from sidequest_api.lib.discord import provide_discord_client
from sidequest_api.lib.openapi import NOT_A_MEMBER, NOT_SIGNED_IN, SECURITY_SESSION
from sidequest_common.models import MarketFeedState, Member
from sidequest_common.schemas import TerminalGatherPick, TerminalIdentity
from sidequest_common.schemas.terminal import TerminalPost, TerminalShare
from sidequest_common.settings import WebSettings

TAG = "Terminal"
_NO_SUCH_TERMINAL = ResponseSpec(None, description="No terminal app is configured, or you do not have access to it.")
_BAD_NAME = ResponseSpec(
    None, description="`name` must be `terminal.json.gz` or `terminal-<non-negative integer>.json.gz`."
)
_NO_FILE = ResponseSpec(None, description="No shard has this name.")
_NAME = Annotated[str, Parameter(description="`terminal.json.gz`, or a `terminal-<n>.json.gz` history shard.")]


class _ScanHome(BaseModel, strict=True):
    """Only the terminal member's own house hint, never the scan contents."""

    version: Literal[1]
    house: int | None = Field(alias="detectedHome", gt=0)


async def _detected_house(service: PrivateAppsService, slug: str, member_id: int) -> int | None:
    scan = await service.get_contribution(slug, member_id, "scan.json")
    if scan is None:
        return None
    try:
        return _ScanHome.model_validate_json(scan.data).house
    except ValidationError:
        # Contributions are opaque uploads. An invalid or older scan must not lock out its owner.
        return None


def _gathering() -> list[TerminalGatherPick]:
    return [
        TerminalGatherPick(
            item_id=item_id, profession=gathered.profession, skill=gathered.skill, zones=list(gathered.zones)
        )
        for item_id, gathered in GATHERED.items()
    ]


class TerminalController(Controller):
    """``/api/terminal``: the trading terminal's identity, gathering overview, and history shards."""

    path = "/api/terminal"
    tags = [TAG]
    security = SECURITY_SESSION
    dependencies = {"private_apps_service": Provide(provide_private_apps_service)}

    @get(
        "/",
        operation_id="GetTerminal",
        summary="Get the trading terminal's identity",
        description=(
            "Returns the signed-in member's terminal identity and the default market gathering overview, for an "
            "entitled session: signed in, a guild member, and holding the terminal app's configured Discord "
            "role. 404 if no app is configured as the terminal, or the member lacks the role (the same response "
            "either way, so there's no existence oracle)."
        ),
        response_description="The terminal's identity and gathering overview.",
        responses={401: NOT_SIGNED_IN, 403: NOT_A_MEMBER, 404: _NO_SUCH_TERMINAL},
    )
    async def get_terminal(
        self,
        current_member: NamedDependency[Member],
        web_settings: NamedDependency[WebSettings],
        private_apps_service: NamedDependency[PrivateAppsService],
        db_session: NamedDependency[AsyncSession],
    ) -> TerminalIdentity:
        app = require_terminal_access(current_member, web_settings)
        return TerminalIdentity(
            name=app.name,
            member_id=current_member.id,
            detected_house=await _detected_house(private_apps_service, app.slug, current_member.id),
            report_house=await db_session.scalar(
                select(MarketFeedState.house_id).order_by(MarketFeedState.received_at.desc()).limit(1)
            ),
            gathering=_gathering(),
        )

    @post(
        "/share",
        operation_id="ShareTerminalChart",
        dependencies={"discord_client": Provide(provide_discord_client)},
        summary="Post a terminal chart to Discord",
        description=(
            "Post the selected chart as a PNG with market data and member attribution in the configured "
            "market report channel. Requires the terminal role. Limited to two requests per second per guild."
        ),
        response_description="A link to the posted Discord message.",
        responses={
            401: NOT_SIGNED_IN,
            403: NOT_A_MEMBER,
            404: _NO_SUCH_TERMINAL,
            409: ResponseSpec(None, description="The selected snapshot is no longer available."),
            422: ResponseSpec(None, description="The chart has no matching observations."),
            429: ResponseSpec(None, description="The guild or Discord posting limit was reached."),
            502: ResponseSpec(None, description="Invalid published data or Discord delivery failure."),
            503: ResponseSpec(None, description="No bot or market channel is configured."),
        },
    )
    async def share(
        self,
        *,
        data: JSONBody[TerminalShare],
        current_member: NamedDependency[Member],
        web_settings: NamedDependency[WebSettings],
        private_apps_service: NamedDependency[PrivateAppsService],
        db_session: NamedDependency[AsyncSession],
        discord_client: NamedDependency[httpx.AsyncClient],
        discord_bot_token: NamedDependency[str | None],
    ) -> TerminalPost:
        app = require_terminal_access(current_member, web_settings)
        author = current_member.guild_nick or current_member.global_name or current_member.username
        url = await share_chart(
            db_session,
            private_apps_service,
            discord_client,
            web_settings,
            token=discord_bot_token,
            slug=app.slug,
            author=author,
            data=data,
        )
        return TerminalPost(url=url)

    @get(
        "/{name:str}",
        operation_id="GetTerminalShard",
        summary="Get a terminal data shard",
        description=(
            "Returns one gzip-compressed JSON shard's raw bytes, with `Content-Encoding: gzip` and an `ETag` of "
            "its sha256. Send `If-None-Match` with a previous `ETag` to get 304 when the shard is unchanged. "
            "`name` must be `terminal.json.gz` or `terminal-<n>.json.gz`; every other name is 422, even one "
            "otherwise valid for `/api/private-apps/*/shared/{name}`."
        ),
        response_description="The shard's raw gzip bytes, or 304 if unchanged since `If-None-Match`.",
        responses={
            304: ResponseSpec(None, description="The shard is unchanged since `If-None-Match`."),
            401: NOT_SIGNED_IN,
            403: NOT_A_MEMBER,
            404: _NO_FILE,
            422: _BAD_NAME,
        },
    )
    async def get_shard(
        self,
        request: Request,
        name: _NAME,
        current_member: NamedDependency[Member],
        web_settings: NamedDependency[WebSettings],
        private_apps_service: NamedDependency[PrivateAppsService],
    ) -> Response[bytes]:
        app = require_terminal_access(current_member, web_settings)
        if RESERVED_SHARD_NAME_PATTERN.fullmatch(name) is None:
            raise HTTPException(status_code=HTTP_422_UNPROCESSABLE_ENTITY, detail=_BAD_NAME.description)
        row = await private_apps_service.get_shared(app.slug, name)
        if row is None:
            raise HTTPException(status_code=404, detail=_NO_FILE.description)
        headers = {"ETag": etag_for(row.sha256), "Content-Encoding": "gzip"}
        if if_none_match_hit(request.headers.get("If-None-Match"), row.sha256):
            return Response(content=b"", status_code=HTTP_304_NOT_MODIFIED, headers=headers)
        return Response(content=row.data, media_type="application/json", headers=headers)
