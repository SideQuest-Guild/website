"""After-pull review HTTP routes.

The public upload/read/list routes and the bot's pending/review/Discord/channel routes.
See ``local://pull-review-contract.md``.
"""

import hashlib
from datetime import datetime
from pathlib import Path
from typing import Annotated
from urllib.parse import quote

import httpx
from litestar import Controller, Request, get, post, put
from litestar.di import NamedDependency, Provide
from litestar.exceptions import HTTPException, NotFoundException
from litestar.openapi.datastructures import ResponseSpec
from litestar.params import JSONBody, Parameter, PathParameter, QueryParameter
from litestar.response import Response
from litestar.status_codes import HTTP_204_NO_CONTENT
from sqlalchemy.ext.asyncio import AsyncSession
from wow import AsyncClient

from sidequest_api.domain.characters.warcraftlogs import pull_parses
from sidequest_api.domain.items.worn import worn_items
from sidequest_api.domain.pulls.dependencies import provide_pulls_service
from sidequest_api.domain.pulls.parses import ParseBoard
from sidequest_api.domain.pulls.report import GearItem, ReportFight
from sidequest_api.domain.pulls.rotation_sim import RotationSimResult, run_rotation_sim
from sidequest_api.domain.pulls.services import PullsService
from sidequest_api.domain.talents.dependencies import provide_talent_builds_service
from sidequest_api.domain.talents.services import TalentBuildsService
from sidequest_api.lib.game_data import provide_game_data, provide_optional_game_data
from sidequest_api.lib.member_auth import is_officer
from sidequest_api.lib.officer_audit import record_officer_audit
from sidequest_api.lib.openapi import (
    BAD_SYNC_OR_SESSION,
    NOT_A_MEMBER,
    NOT_SIGNED_IN,
    SECURITY_SESSION,
    SECURITY_SESSION_OR_SYNC_TOKEN,
    GuildIdPath,
)
from sidequest_api.lib.warcraftlogs import WarcraftLogs, provide_warcraftlogs
from sidequest_api.lib.wowhead import ICON_URL, provide_wowhead
from sidequest_common.models import Member
from sidequest_common.schemas import (
    DEFAULT_PULL_LIST_LIMIT,
    MAX_DECODED_BYTES,
    MAX_PULL_LIST_LIMIT,
    PullChannel,
    PullChannelUpdate,
    PullDetail,
    PullDiscordUpdate,
    PullListItem,
    PullMove,
    PullMoved,
    PullPending,
    PullUploadResult,
    Review,
)
from sidequest_common.schemas.warcraftlogs import PullParse
from sidequest_common.settings import WebSettings

_AUTH_HEADER = "Authorization"
_BEARER_PREFIX = "Bearer "
_TOO_LARGE = ResponseSpec(None, description="The upload isn't valid gzip/JSON, or exceeds the size limit.")
_TOO_MANY = ResponseSpec(None, description="This token uploaded more than 240 pulls in the last hour.")
_PULL_NOT_FOUND = ResponseSpec(None, description="Unknown pull id.")
_ROTATION_RATE_LIMITED = ResponseSpec(
    None, description="Too many rotation sims from this member, or the sim backend is busy."
)
_PublicIdPath = Annotated[str, Parameter(description="The pull's public, url-safe id.", max_length=32)]


def _require_site_guild(guild_id: int, web_settings: WebSettings) -> None:
    if guild_id != web_settings.GUILD_ID:
        msg = f"No guild {guild_id}"
        raise NotFoundException(msg)


def _actor_key(request: Request, member: Member) -> str:
    """The per-token rate-limit key: a sync token's sha256 hash, or ``member:<id>`` for a session upload."""
    auth_header = request.headers.get(_AUTH_HEADER, "")
    if auth_header.startswith(_BEARER_PREFIX):
        token = auth_header[len(_BEARER_PREFIX) :].strip()
        return hashlib.sha256(token.encode()).hexdigest()
    return f"member:{member.id}"


class PullsController(Controller):
    """``/api/pulls``: upload a pull, read one publicly, and list a guild's recent pulls."""

    path = "/api/pulls"
    tags = ["After-pull review"]
    dependencies = {"pulls_service": Provide(provide_pulls_service)}

    @post(
        "/",
        operation_id="UploadPull",
        status_code=201,
        summary="Upload a pull",
        description=(
            "Body is a PullSummary v1 JSON document; `Content-Encoding: gzip` is accepted and recommended. "
            "Set pug=true for an unlisted pickup run (shareable link, no guild feed, Discord or AI); a raid with fewer "
            "than half its players in the guild becomes one by itself. "
            "Dedupes by guild or pickup uploader + encounter + started_at (±10s): the same attempt with more "
            "track samples replaces the stored payload and returns 200 `duplicate: true` instead of 201. Rate "
            "limited to 240 uploads/hour per sync token (or per member session)."
        ),
        response_description="The pull's public id and share URL.",
        responses={400: _TOO_LARGE, 401: BAD_SYNC_OR_SESSION, 429: _TOO_MANY},
        security=SECURITY_SESSION_OR_SYNC_TOKEN,
        request_max_body_size=MAX_DECODED_BYTES + 1_048_576,
    )
    async def upload_pull(
        self,
        request: Request,
        member_or_sync_token: NamedDependency[Member],
        pulls_service: NamedDependency[PullsService],
        web_settings: NamedDependency[WebSettings],
    ) -> Response[PullUploadResult]:
        raw = await request.body()
        result, status_code = await pulls_service.ingest(
            raw,
            content_encoding=request.headers.get("Content-Encoding"),
            guild_id=web_settings.GUILD_ID,
            uploader=member_or_sync_token,
            actor_key=_actor_key(request, member_or_sync_token),
            base_url=web_settings.BASE_URL,
        )
        return Response(result, status_code=status_code)

    @get(
        "/{public_id:str}",
        operation_id="GetPull",
        summary="Get a pull's review",
        description=(
            "Public: the id is an unguessable random string, shareable with PUGs. Includes the full PullSummary, "
            "the AI review once it's ready, and this attempt's place in its raid night."
        ),
        response_description="The pull's stats, timeline and review.",
        responses={404: _PULL_NOT_FOUND},
    )
    async def get_pull(
        self,
        public_id: _PublicIdPath,
        pulls_service: NamedDependency[PullsService],
        web_settings: NamedDependency[WebSettings],
    ) -> PullDetail:
        return await pulls_service.get_detail(public_id, base_url=web_settings.BASE_URL)

    @get(
        "/",
        operation_id="ListPulls",
        summary="List recent pulls",
        description="Lists guild pulls by default. Set pug=true to list only pickup runs you uploaded.",
        response_description="Recent pulls in the selected collection, newest first, without the full PullSummary.",
        responses={401: NOT_SIGNED_IN, 403: NOT_A_MEMBER},
        security=SECURITY_SESSION,
    )
    async def list_pulls(
        self,
        *,
        current_member: NamedDependency[Member],
        pulls_service: NamedDependency[PullsService],
        web_settings: NamedDependency[WebSettings],
        limit: Annotated[
            int, QueryParameter(ge=1, le=MAX_PULL_LIST_LIMIT, description="The maximum number of pulls to return.")
        ] = DEFAULT_PULL_LIST_LIMIT,
        before: Annotated[
            datetime | None, QueryParameter(description="Only return pulls that started before this timestamp.")
        ] = None,
        pug: Annotated[bool, QueryParameter(description="Show only my pickup runs instead of guild raids.")] = False,
    ) -> list[PullListItem]:
        return await pulls_service.list_for_guild(
            web_settings.GUILD_ID,
            limit=limit,
            before=before,
            base_url=web_settings.BASE_URL,
            viewer=current_member,
            officer=is_officer(current_member, web_settings.OFFICER_ROLE_IDS),
            pug=pug,
        )

    @put(
        "/{public_id:str}/run",
        operation_id="MovePullNight",
        summary="Move a raid night between the guild's list and PUGs",
        description=(
            "Moves every pull of this pull's night. Officers can move any night, members only pulls they uploaded. "
            "New pulls sort themselves: a raid with fewer than half its players in the guild is a PUG, and a group "
            "that carries on stays on the list its last pull is on."
        ),
        response_description="How many pulls moved, and whose PUGs they are.",
        responses={401: NOT_SIGNED_IN, 403: NOT_A_MEMBER, 404: _PULL_NOT_FOUND},
        security=SECURITY_SESSION,
    )
    async def move_night(
        self,
        public_id: _PublicIdPath,
        data: JSONBody[PullMove],
        current_member: NamedDependency[Member],
        pulls_service: NamedDependency[PullsService],
        web_settings: NamedDependency[WebSettings],
    ) -> PullMoved:
        officer = is_officer(current_member, web_settings.OFFICER_ROLE_IDS)
        result = await pulls_service.move_night(public_id, current_member, pug=data.pug, officer=officer)
        if officer and result.moved:
            await record_officer_audit(
                pulls_service.repository.session,
                actor=current_member,
                action="pull.move",
                subject_type="pull",
                subject_id=public_id,
                summary=f"Moved {result.moved} pulls to {'PUGs' if data.pug else 'guild raids'}",
            )
        return result

    @get(
        "/{public_id:str}/parses",
        operation_id="GetPullParses",
        summary="Compare the players on this pull with earlier kills in the same log collection",
        description=(
            "Anyone with the pull link can see the players' performance through this attempt. Guild kills and the "
            "uploader's pickup kills are compared separately. Wipes do not earn ranks."
        ),
        response_description="DPS, HPS, kill count and available personal records and percentiles for this pull.",
        responses={404: _PULL_NOT_FOUND},
        dependencies={"game_data": Provide(provide_optional_game_data)},
    )
    async def get_parses(
        self,
        public_id: _PublicIdPath,
        pulls_service: NamedDependency[PullsService],
        web_settings: NamedDependency[WebSettings],
        game_data: NamedDependency[AsyncClient | None],
    ) -> ParseBoard:
        return await pulls_service.parse_board(web_settings.GUILD_ID, public_id, game_data)

    @get(
        "/{public_id:str}/leaderboard",
        operation_id="GetPullLeaderboard",
        summary="Personal bests for this boss, difficulty and group size across guild or personal PUG kills",
        description=(
            "Guild members can compare the best performances across matching kills. For a pickup run, only the "
            "uploader can view the leaderboard, and it includes only their own pickup runs."
        ),
        response_description="Best performances by player and specialization, with histories and sample counts.",
        responses={401: NOT_SIGNED_IN, 403: NOT_A_MEMBER, 404: _PULL_NOT_FOUND},
        security=SECURITY_SESSION,
        dependencies={"game_data": Provide(provide_optional_game_data)},
    )
    async def get_leaderboard(
        self,
        public_id: _PublicIdPath,
        current_member: NamedDependency[Member],
        pulls_service: NamedDependency[PullsService],
        web_settings: NamedDependency[WebSettings],
        game_data: NamedDependency[AsyncClient | None],
    ) -> ParseBoard:
        return await pulls_service.parse_board(web_settings.GUILD_ID, public_id, game_data, viewer=current_member)

    @get(
        "/{public_id:str}/night",
        operation_id="GetPullNight",
        summary="Get every fight of a pull's raid night",
        description=(
            "Public, like the pull itself: the same pulls its previous/next links walk through, oldest first. Each "
            "has every player's damage and healing, the damage the group took by ability, and its deaths, so a page "
            "can add any of them together."
        ),
        response_description="The night's pulls with their totals.",
        responses={404: _PULL_NOT_FOUND},
    )
    async def get_night(
        self, public_id: _PublicIdPath, pulls_service: NamedDependency[PullsService]
    ) -> list[ReportFight]:
        return await pulls_service.night_report(public_id)

    @get(
        "/{public_id:str}/gear",
        operation_id="GetPullGear",
        summary="Name the gear worn on a pull",
        description=(
            "Name, quality and icon of every item in this pull's logged gear, from Wowhead. The site asks about each "
            "item once and keeps the answer. Items Wowhead doesn't have are left out."
        ),
        response_description="The items, in no particular order.",
        responses={404: _PULL_NOT_FOUND},
        dependencies={"wowhead": Provide(provide_wowhead)},
    )
    async def get_gear(
        self,
        public_id: _PublicIdPath,
        pulls_service: NamedDependency[PullsService],
        db_session: NamedDependency[AsyncSession],
        wowhead: NamedDependency[httpx.AsyncClient],
    ) -> Response[list[GearItem]]:
        items, complete = await worn_items(db_session, wowhead, await pulls_service.gear_ids(public_id))
        gear = [
            GearItem(
                item_id=item_id,
                name=item.name,
                quality=item.quality,
                icon_url=ICON_URL.format(icon=quote(item.icon)) if item.icon else None,
            )
            for item_id, item in items.items()
        ]
        # A list with gaps must not stick in the browser: the next visit fills them in.
        return Response(gear, headers={"Cache-Control": "private, max-age=3600" if complete else "no-store"})

    @get(
        "/{public_id:str}/warcraftlogs",
        operation_id="GetPullWarcraftLogs",
        summary="Compare a pull's players with everyone on Warcraft Logs",
        description=(
            "Percentiles against every ranked kill of this boss by the same specialization: healing for those who "
            "mostly healed, damage for everyone else. Players Warcraft Logs doesn't have are left out, and a site "
            "without a Warcraft Logs key answers an empty list. Answers are kept for a day, or two hours while a new "
            "kill isn't there yet."
        ),
        response_description="Each player's percentiles, in the pull's order.",
        responses={404: _PULL_NOT_FOUND},
        dependencies={"warcraftlogs": Provide(provide_warcraftlogs)},
    )
    async def get_warcraftlogs(
        self,
        public_id: _PublicIdPath,
        pulls_service: NamedDependency[PullsService],
        db_session: NamedDependency[AsyncSession],
        warcraftlogs: NamedDependency[WarcraftLogs | None],
    ) -> Response[list[PullParse]]:
        summary, slugs = await pulls_service.summary_with_slugs(public_id)
        found, complete = await pull_parses(db_session, warcraftlogs, summary, slugs) if warcraftlogs else ([], False)
        return Response(found, headers={"Cache-Control": "private, max-age=3600" if complete else "no-store"})

    @post(
        "/{public_id:str}/rotation/{unit:int}",
        operation_id="SimPullRotation",
        summary="Sim a logged player's build against alternatives",
        description=(
            "Runs the player's captured talents and gear (from the pull's PullUnit.talents/.gear) through "
            "wowsims/forever, the same engine the gear-swap sims use. Compares the captured build against the "
            "spec's preset default talents, any officer-pinned talent builds for the same spec, and an alternate "
            "rotation preset, all under the same gear and an encounter length matched to this pull. Healer specs "
            "and specs with no runnable rotation are refused. Signed-in members only; rate limited per member."
        ),
        response_description="The captured build's DPS, and each alternative's DPS/noise/talent-rotation changes.",
        responses={
            400: ResponseSpec(None, description="This pull/unit can't be sim'd (missing data or unsupported spec)."),
            401: NOT_SIGNED_IN,
            403: NOT_A_MEMBER,
            404: _PULL_NOT_FOUND,
            429: _ROTATION_RATE_LIMITED,
        },
        security=SECURITY_SESSION,
        dependencies={
            "game_data": Provide(provide_game_data),
            "talent_builds_service": Provide(provide_talent_builds_service),
        },
    )
    async def sim_pull_rotation(
        self,
        public_id: _PublicIdPath,
        unit: Annotated[int, PathParameter(description="The player's zero-based index in the pull's units list.")],
        *,
        current_member: NamedDependency[Member],
        pulls_service: NamedDependency[PullsService],
        game_data: NamedDependency[AsyncClient],
        talent_builds_service: NamedDependency[TalentBuildsService],
        wowsims_dir: NamedDependency[Path],
        web_settings: NamedDependency[WebSettings],
    ) -> RotationSimResult:
        detail = await pulls_service.get_detail(public_id, base_url=web_settings.BASE_URL)
        if detail.review and detail.review.analysis:
            player = next((p for p in detail.review.analysis.players if p.unit == unit), None)
            if player and player.role != "dps":
                raise HTTPException(status_code=400, detail="Only DPS roles can compare damage builds.")
        return await run_rotation_sim(
            detail.summary,
            unit,
            public_id=public_id,
            member_id=current_member.id,
            game_data=game_data,
            talent_builds_service=talent_builds_service,
            wowsims_dir=wowsims_dir,
        )


class PullsBotController(Controller):
    """``/api/guilds/{guild_id}/pulls``: the bot's pending poll, review/Discord acks, and the pull channel setting."""

    path = "/pulls"
    tags = ["After-pull review bot"]
    dependencies = {"pulls_service": Provide(provide_pulls_service)}

    @get(
        "/pending",
        operation_id="ListPendingPulls",
        summary="List pulls still needing a Discord post or review",
        description=(
            "Pulls whose review is still pending, or that haven't been posted to Discord yet, oldest first, "
            "max 10. Dungeons, runs marked as a PUG and old pulls have no channel: they get a review but no post. An "
            "old pull is only listed, one at a time, when nothing new is waiting. Includes earlier pulls of the same "
            "raid night for context."
        ),
        response_description="The pending pulls.",
        dependencies={"game_data": Provide(provide_optional_game_data)},
    )
    async def list_pending(
        self,
        guild_id: GuildIdPath,
        pulls_service: NamedDependency[PullsService],
        web_settings: NamedDependency[WebSettings],
        game_data: NamedDependency[AsyncClient | None],
    ) -> list[PullPending]:
        _require_site_guild(guild_id, web_settings)
        return await pulls_service.list_pending(guild_id, base_url=web_settings.BASE_URL, game_data=game_data)

    @put(
        "/{public_id:str}/review",
        operation_id="SetPullReview",
        status_code=HTTP_204_NO_CONTENT,
        summary="Save a pull's AI review",
        description="Sets the review and its status (done/failed/skipped). 404 for an unknown pull.",
        response_description="The review was saved.",
        responses={404: _PULL_NOT_FOUND},
    )
    async def set_review(
        self,
        guild_id: GuildIdPath,
        public_id: _PublicIdPath,
        data: JSONBody[Review],
        pulls_service: NamedDependency[PullsService],
        web_settings: NamedDependency[WebSettings],
    ) -> None:
        _require_site_guild(guild_id, web_settings)
        await pulls_service.update_review(guild_id, public_id, data)

    @put(
        "/{public_id:str}/discord",
        operation_id="SetPullDiscord",
        status_code=HTTP_204_NO_CONTENT,
        summary="Record a pull's posted Discord message",
        description="Records the stats embed the bot posted, so the next poll edits it instead of reposting.",
        response_description="The Discord post was recorded.",
        responses={404: _PULL_NOT_FOUND},
    )
    async def set_discord(
        self,
        guild_id: GuildIdPath,
        public_id: _PublicIdPath,
        data: JSONBody[PullDiscordUpdate],
        pulls_service: NamedDependency[PullsService],
        web_settings: NamedDependency[WebSettings],
    ) -> None:
        _require_site_guild(guild_id, web_settings)
        await pulls_service.update_discord(guild_id, public_id, data)

    @get(
        "/channel",
        operation_id="GetPullChannel",
        summary="Get the pull-review channel",
        description="Where the bot posts pending pull reviews, when a pull's softres sheet has no Discord group.",
        response_description="The configured channel, or null.",
    )
    async def get_channel(
        self,
        guild_id: GuildIdPath,
        pulls_service: NamedDependency[PullsService],
        web_settings: NamedDependency[WebSettings],
    ) -> PullChannel:
        _require_site_guild(guild_id, web_settings)
        return await pulls_service.get_channel(guild_id)

    @put(
        "/channel",
        operation_id="SetPullChannel",
        summary="Set the pull-review channel",
        description="Send `channel_id: null` to clear it.",
        response_description="The channel's new value.",
    )
    async def set_channel(
        self,
        guild_id: GuildIdPath,
        data: JSONBody[PullChannelUpdate],
        pulls_service: NamedDependency[PullsService],
        web_settings: NamedDependency[WebSettings],
    ) -> PullChannel:
        _require_site_guild(guild_id, web_settings)
        channel_id = int(data.channel_id) if data.channel_id is not None else None
        return await pulls_service.set_channel(guild_id, channel_id)
