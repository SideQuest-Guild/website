"""Guild hub v2 endpoints.

``GuildHubController`` (``/api/guild``): roster/crafters (member), news/announcements (public read), and
site-made announcements (officer). ``EpgpRecruitsController``/``EpgpMemberNotesController`` sit under
``/api/epgp`` alongside the EPGP domain (officer-only, same guards as the rest of EPGP admin).
``GuildAnnouncementsBotController`` is mounted in ``guild_controllers`` (``X-API-Key``, see
``sidequest_api.domain.__init__``): the bot polls pending Discord announcements and marks them posted.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated
from uuid import UUID

from litestar import Controller, get, post, put
from litestar.datastructures import ResponseHeader
from litestar.di import NamedDependency, Provide
from litestar.exceptions import HTTPException, NotFoundException
from litestar.openapi.datastructures import ResponseSpec
from litestar.params import JSONBody, Parameter, QueryParameter
from litestar.status_codes import HTTP_503_SERVICE_UNAVAILABLE
from wow import AsyncClient

from sidequest_api.domain.characters.dependencies import provide_characters_service
from sidequest_api.domain.characters.services import CharactersService
from sidequest_api.domain.guild_hub.dependencies import provide_guild_hub_service
from sidequest_api.domain.guild_hub.services import GuildHubService
from sidequest_api.lib.game_data import provide_optional_game_data
from sidequest_api.lib.openapi import (
    BAD_SYNC_OR_SESSION,
    NOT_A_MEMBER,
    NOT_AN_OFFICER,
    NOT_SIGNED_IN,
    SECURITY_SESSION,
    SECURITY_SESSION_OR_SYNC_TOKEN,
    GuildIdPath,
)
from sidequest_api.lib.website import EDGE_CACHE_HEADER, SKIP_SESSION
from sidequest_common.models import Member
from sidequest_common.schemas import (
    AnnouncementPosted,
    AnnouncementPostedResult,
    EpgpMemberNoteList,
    EpgpRecruitList,
    EpgpRecruitRow,
    EpgpRecruitUpdate,
    EpgpRecruitVoteCreate,
    GuildAnnouncementCreate,
    GuildAnnouncementRow,
    GuildAnnouncementsPage,
    GuildBankContributors,
    GuildBankPage,
    GuildCrafters,
    GuildDirectory,
    GuildMarket,
    GuildNewsPage,
    GuildOfficers,
    GuildRoster,
    GuildStock,
    PendingAnnouncementsPage,
)
from sidequest_common.settings import WebSettings

# The addon syncs roster/ranks periodically: five minutes at the edge, then stale for an hour while one fetch
# refreshes it.
EDGE_OFFICERS_CACHE = ResponseHeader(name=EDGE_CACHE_HEADER, value="max-age=300, stale-while-revalidate=3600")

DEFAULT_NEWS_LIMIT = 30
MAX_NEWS_LIMIT = 60
DEFAULT_BANK_LIMIT = 50
MAX_BANK_LIMIT = 200


def _require_site_guild(guild_id: int, web_settings: WebSettings) -> None:
    if guild_id != web_settings.GUILD_ID:
        msg = f"No guild {guild_id}"
        raise NotFoundException(msg)


class GuildHubController(Controller):
    """``/api/guild``: roster, crafters, news, bank, and announcements."""

    path = "/api/guild"
    dependencies = {
        "guild_hub_service": Provide(provide_guild_hub_service),
        "optional_game_data": Provide(provide_optional_game_data),
    }

    @get(
        "/roster",
        operation_id="GetGuildRoster",
        tags=["Guild hub"],
        security=SECURITY_SESSION_OR_SYNC_TOKEN,
        summary="Get the guild roster",
        description=(
            "Returns the current roster. Alts are grouped under their linked member. A guild member's session "
            "or sync token works."
        ),
        response_description="The current roster.",
        responses={401: BAD_SYNC_OR_SESSION, 403: NOT_A_MEMBER},
    )
    async def get_roster(
        self, member_or_sync_token: NamedDependency[Member], guild_hub_service: NamedDependency[GuildHubService]
    ) -> GuildRoster:
        del member_or_sync_token
        return await guild_hub_service.get_roster()

    @get(
        "/officers",
        operation_id="GetGuildOfficers",
        tags=["Guild hub"],
        opt=SKIP_SESSION,
        response_headers=[EDGE_OFFICERS_CACHE],
        summary="Get the guild officers",
        description="Returns current members on an officer rank, sorted by rank then name.",
        response_description="The guild's current officers.",
    )
    async def get_officers(self, guild_hub_service: NamedDependency[GuildHubService]) -> GuildOfficers:
        return await guild_hub_service.get_officers()

    @get(
        "/crafters",
        operation_id="GetGuildCrafters",
        tags=["Guild hub"],
        security=SECURITY_SESSION_OR_SYNC_TOKEN,
        summary="Search guild crafters",
        description=(
            "Returns characters that know a recipe matching the search term or profession. A guild member's "
            "session or sync token works."
        ),
        response_description="Characters matching the search.",
        responses={401: BAD_SYNC_OR_SESSION, 403: NOT_A_MEMBER},
    )
    async def get_crafters(
        self,
        member_or_sync_token: NamedDependency[Member],
        guild_hub_service: NamedDependency[GuildHubService],
        optional_game_data: NamedDependency[AsyncClient | None],
        q: Annotated[str | None, Parameter(description="A recipe or item name to search for.")] = None,
        profession: Annotated[str | None, Parameter(description="A profession to filter by.")] = None,
    ) -> GuildCrafters:
        del member_or_sync_token
        return await guild_hub_service.get_crafters(q=q, profession=profession, game_data=optional_game_data)

    @get(
        "/directory",
        operation_id="GetGuildDirectory",
        tags=["Guild hub"],
        security=SECURITY_SESSION,
        summary="Get the guild directory",
        description=(
            "Returns every character with directory data: professions and skill, character basics, attunements, "
            "tracked reputations, craft cooldowns, and when each section was last updated."
        ),
        response_description="Every character's directory record.",
        responses={401: NOT_SIGNED_IN, 403: NOT_A_MEMBER},
    )
    async def get_directory(
        self, current_member: NamedDependency[Member], guild_hub_service: NamedDependency[GuildHubService]
    ) -> GuildDirectory:
        del current_member
        return await guild_hub_service.get_directory()

    @get(
        "/market",
        operation_id="GetGuildMarket",
        tags=["Guild hub"],
        security=SECURITY_SESSION_OR_SYNC_TOKEN,
        summary="Get the guild market",
        description=(
            "Returns everyone's sell/buy listings and open material requests, with item names and prices. A "
            "guild member's session or sync token works."
        ),
        response_description="The guild's sell/buy listings and requests.",
        responses={401: BAD_SYNC_OR_SESSION, 403: NOT_A_MEMBER},
    )
    async def get_market(
        self, member_or_sync_token: NamedDependency[Member], guild_hub_service: NamedDependency[GuildHubService]
    ) -> GuildMarket:
        del member_or_sync_token
        return await guild_hub_service.get_market()

    @get(
        "/stock",
        operation_id="GetGuildStock",
        tags=["Guild hub"],
        security=SECURITY_SESSION,
        summary="Find who holds an item",
        description="Returns which characters hold the given item in their bags or guild-relevant bank stock.",
        response_description="Characters holding the item, with counts.",
        responses={401: NOT_SIGNED_IN, 403: NOT_A_MEMBER},
    )
    async def get_stock(
        self,
        current_member: NamedDependency[Member],
        guild_hub_service: NamedDependency[GuildHubService],
        item_id: Annotated[int, Parameter(description="The item id to look up.")],
    ) -> GuildStock:
        del current_member
        return await guild_hub_service.get_stock(item_id)

    @get(
        "/news",
        operation_id="GetGuildNews",
        tags=["Guild news"],
        summary="List guild news",
        description="Returns the guild news feed, newest first.",
        response_description="The guild's news feed.",
    )
    async def get_news(
        self,
        guild_hub_service: NamedDependency[GuildHubService],
        limit: Annotated[
            int, QueryParameter(ge=1, le=MAX_NEWS_LIMIT, description="The maximum number of items to return.")
        ] = DEFAULT_NEWS_LIMIT,
    ) -> GuildNewsPage:
        return await guild_hub_service.get_news(limit=limit)

    @get(
        "/bank",
        operation_id="GetGuildBank",
        tags=["Guild hub"],
        security=SECURITY_SESSION,
        summary="Get the guild bank log",
        description="Returns guild bank log rows, newest first, with 30-day totals.",
        response_description="The guild bank log.",
        responses={401: NOT_SIGNED_IN, 403: NOT_A_MEMBER},
    )
    async def get_bank(
        self,
        current_member: NamedDependency[Member],
        guild_hub_service: NamedDependency[GuildHubService],
        limit: Annotated[
            int, QueryParameter(ge=1, le=MAX_BANK_LIMIT, description="The maximum number of rows to return.")
        ] = DEFAULT_BANK_LIMIT,
        before: Annotated[
            datetime | None, QueryParameter(description="Only return rows logged before this timestamp.")
        ] = None,
    ) -> GuildBankPage:
        del current_member
        return await guild_hub_service.get_bank(limit=limit, before=before)

    @get(
        "/bank/contributors",
        operation_id="GetGuildBankContributors",
        tags=["Guild hub"],
        security=SECURITY_SESSION,
        summary="Get guild bank contributions per player",
        description="Returns what each player has put into and taken out of the guild bank, biggest giver first. "
        "A site member's characters count together.",
        response_description="Each player's guild bank totals.",
        responses={401: NOT_SIGNED_IN, 403: NOT_A_MEMBER},
    )
    async def get_bank_contributors(
        self,
        current_member: NamedDependency[Member],
        guild_hub_service: NamedDependency[GuildHubService],
    ) -> GuildBankContributors:
        del current_member
        return await guild_hub_service.get_bank_contributors()

    @get(
        "/announcements",
        operation_id="GetGuildAnnouncements",
        tags=["Guild news"],
        summary="List guild announcements",
        description="Returns the last 20 announcements, from the game or the site.",
        response_description="The guild's recent announcements.",
    )
    async def get_announcements(self, guild_hub_service: NamedDependency[GuildHubService]) -> GuildAnnouncementsPage:
        return await guild_hub_service.get_announcements()

    @post(
        "/announcements",
        operation_id="CreateGuildAnnouncement",
        status_code=201,
        tags=["Guild hub admin"],
        security=SECURITY_SESSION,
        summary="Post a guild announcement",
        description="Creates a site-made announcement.",
        response_description="The new announcement.",
        responses={401: NOT_SIGNED_IN, 403: NOT_AN_OFFICER},
    )
    async def create_announcement(
        self,
        data: JSONBody[GuildAnnouncementCreate],
        current_officer: NamedDependency[Member],
        guild_hub_service: NamedDependency[GuildHubService],
    ) -> GuildAnnouncementRow:
        return await guild_hub_service.create_announcement(data, current_officer)


class EpgpRecruitsController(Controller):
    """``/api/epgp/recruits``: recruiting candidates and officer votes (officer-only)."""

    path = "/api/epgp/recruits"
    tags = ["EPGP recruits"]
    security = SECURITY_SESSION
    dependencies = {
        "guild_hub_service": Provide(provide_guild_hub_service),
        "characters_service": Provide(provide_characters_service),
        "optional_game_data": Provide(provide_optional_game_data),
    }

    @get(
        "/",
        operation_id="ListEpgpRecruits",
        summary="List EPGP recruits",
        description="Returns every recruiting candidate, newest first.",
        response_description="The recruiting candidates.",
        responses={401: NOT_SIGNED_IN, 403: NOT_AN_OFFICER},
    )
    async def list_recruits(
        self, current_officer: NamedDependency[Member], guild_hub_service: NamedDependency[GuildHubService]
    ) -> EpgpRecruitList:
        del current_officer
        return await guild_hub_service.list_recruits()

    @put(
        "/{recruit_id:uuid}",
        operation_id="UpdateEpgpRecruit",
        summary="Update an EPGP recruit",
        description=(
            "Updates a recruit's status, note, checklist or Battle.net character (`slug`, `name-surname`). Only the "
            "fields present are changed. Setting `slug` looks the character up on Battle.net and stores it, so the "
            "recruit list shows its guild, level, item level and last login: 404 if Battle.net has no such character, "
            "503 if Battle.net is not configured or did not answer, and 502 if Battle.net answered with something the "
            "site can't read."
        ),
        response_description="The recruit's updated record.",
        responses={
            401: NOT_SIGNED_IN,
            403: NOT_AN_OFFICER,
            404: ResponseSpec(None, description="No recruit has this ID, or Battle.net has no such character."),
        },
    )
    async def update_recruit(
        self,
        recruit_id: Annotated[UUID, Parameter(description="The recruit's ID.")],
        data: JSONBody[EpgpRecruitUpdate],
        current_officer: NamedDependency[Member],
        *,
        guild_hub_service: NamedDependency[GuildHubService],
        characters_service: NamedDependency[CharactersService],
        optional_game_data: NamedDependency[AsyncClient | None],
    ) -> EpgpRecruitRow:
        del current_officer
        if data.slug is not None:
            if optional_game_data is None:
                raise HTTPException(status_code=HTTP_503_SERVICE_UNAVAILABLE, detail="Battle.net is not configured")
            await characters_service.get_character(data.slug.casefold(), optional_game_data)
        return await guild_hub_service.update_recruit(recruit_id, data)

    @post(
        "/{recruit_id:uuid}/votes",
        operation_id="CreateEpgpRecruitVote",
        summary="Vote on an EPGP recruit",
        description="Adds or replaces the signed-in officer's vote on a recruit.",
        response_description="The recruit's updated record.",
        responses={
            401: NOT_SIGNED_IN,
            403: NOT_AN_OFFICER,
            404: ResponseSpec(None, description="No recruit has this ID."),
        },
    )
    async def add_vote(
        self,
        recruit_id: Annotated[UUID, Parameter(description="The recruit's ID.")],
        data: JSONBody[EpgpRecruitVoteCreate],
        current_officer: NamedDependency[Member],
        guild_hub_service: NamedDependency[GuildHubService],
    ) -> EpgpRecruitRow:
        return await guild_hub_service.add_recruit_vote(recruit_id, data, current_officer)


class EpgpMemberNotesController(Controller):
    """``/api/epgp/member-notes``: officer notes about members/characters (officer-only, read-only on the site)."""

    path = "/api/epgp/member-notes"
    tags = ["Member notes"]
    security = SECURITY_SESSION
    dependencies = {"guild_hub_service": Provide(provide_guild_hub_service)}

    @get(
        "/",
        operation_id="ListEpgpMemberNotes",
        summary="List officer notes",
        description="Returns officer notes about members and characters, optionally filtered to one member.",
        response_description="The officer notes.",
        responses={401: NOT_SIGNED_IN, 403: NOT_AN_OFFICER},
    )
    async def list_notes(
        self,
        current_officer: NamedDependency[Member],
        guild_hub_service: NamedDependency[GuildHubService],
        member_id: Annotated[int | None, Parameter(description="Only return notes about this member.")] = None,
    ) -> EpgpMemberNoteList:
        del current_officer
        return await guild_hub_service.list_member_notes(member_id=member_id)


class GuildAnnouncementsBotController(Controller):
    """``/api/guilds/{guild_id}/announcements``: the bot's pending-announcement poll, bot-key only.

    404s for any ``guild_id`` other than ``WebSettings.GUILD_ID`` (same rule as ``badges``/``member_links``).
    """

    path = "/announcements"
    tags = ["Guild announcements"]
    dependencies = {"guild_hub_service": Provide(provide_guild_hub_service)}

    @get(
        "/pending",
        operation_id="GetPendingAnnouncements",
        summary="List pending guild announcements",
        description=(
            "Returns Discord-queued announcements not yet posted, oldest first. Returns 404 for any guild_id "
            "other than the SideQuest server."
        ),
        response_description="The pending announcements.",
        responses={404: ResponseSpec(None, description="This guild_id is not the SideQuest server.")},
    )
    async def get_pending(
        self,
        guild_id: GuildIdPath,
        guild_hub_service: NamedDependency[GuildHubService],
        web_settings: NamedDependency[WebSettings],
    ) -> PendingAnnouncementsPage:
        _require_site_guild(guild_id, web_settings)
        return await guild_hub_service.list_pending_announcements()

    @post(
        "/{announcement_id:uuid}/posted",
        operation_id="MarkAnnouncementPosted",
        status_code=200,
        summary="Mark a guild announcement as posted",
        description=(
            "Records that an announcement posted to Discord with the given message ID. Returns 404 for any "
            "guild_id other than the SideQuest server, or an unknown announcement_id."
        ),
        response_description="The announcement's posted state.",
        responses={
            404: ResponseSpec(
                None,
                description="This guild_id is not the SideQuest server, or the announcement does not exist.",
            )
        },
    )
    async def mark_posted(
        self,
        guild_id: GuildIdPath,
        announcement_id: Annotated[UUID, Parameter(description="The announcement's ID.")],
        data: JSONBody[AnnouncementPosted],
        guild_hub_service: NamedDependency[GuildHubService],
        web_settings: NamedDependency[WebSettings],
    ) -> AnnouncementPostedResult:
        _require_site_guild(guild_id, web_settings)
        return await guild_hub_service.mark_announcement_posted(announcement_id, data.message_id)


class GuildCraftersBotController(Controller):
    """``/api/guilds/{guild_id}/crafters``: the bot's crafter search, bot-key only.

    Same results as ``GET /api/guild/crafters`` (the member route). 404s for any ``guild_id`` other than
    ``WebSettings.GUILD_ID`` (same rule as ``badges``/``member_links``).
    """

    path = "/crafters"
    tags = ["Guild hub"]
    dependencies = {
        "guild_hub_service": Provide(provide_guild_hub_service),
        "optional_game_data": Provide(provide_optional_game_data),
    }

    @get(
        "/",
        operation_id="GetGuildCraftersBot",
        summary="Search guild crafters (bot)",
        description=(
            "Returns characters that know a recipe matching the search term or profession, the same results as "
            "GET /api/guild/crafters. Returns 404 for any guild_id other than the SideQuest server."
        ),
        response_description="Characters matching the search.",
        responses={404: ResponseSpec(None, description="This guild_id is not the SideQuest server.")},
    )
    async def get_crafters(
        self,
        guild_id: GuildIdPath,
        guild_hub_service: NamedDependency[GuildHubService],
        optional_game_data: NamedDependency[AsyncClient | None],
        web_settings: NamedDependency[WebSettings],
        *,
        q: Annotated[str | None, Parameter(description="A recipe or item name to search for.")] = None,
        profession: Annotated[str | None, Parameter(description="A profession to filter by.")] = None,
    ) -> GuildCrafters:
        _require_site_guild(guild_id, web_settings)
        return await guild_hub_service.get_crafters(q=q, profession=profession, game_data=optional_game_data)
