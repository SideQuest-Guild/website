"""Soft reserves (SR) HTTP routes: raid/loot catalogs, identity, sheets, entries, history and the addon export.

See ``local://softres-contract.md`` for the full HTTP contract.
"""

from contextlib import suppress
from email.message import Message
from pathlib import Path
from typing import Annotated
from uuid import UUID

import httpx
from litestar import Controller, Request, delete, get, patch, post, put
from litestar.datastructures import ResponseHeader
from litestar.di import NamedDependency, Provide
from litestar.exceptions import HTTPException, NotAuthorizedException, NotFoundException, PermissionDeniedException
from litestar.openapi.datastructures import ResponseSpec
from litestar.params import HeaderParameter, JSONBody, Parameter
from litestar.response import Response
from wow import AsyncClient

from sidequest_api.domain.characters.dependencies import provide_characters_service
from sidequest_api.domain.characters.services import CharactersService, to_page
from sidequest_api.domain.items.dependencies import provide_items_service
from sidequest_api.domain.items.services import ItemsService
from sidequest_api.domain.members.dependencies import provide_members_service
from sidequest_api.domain.members.services import MembersService
from sidequest_api.domain.softres.dependencies import provide_softres_battlenet, provide_softres_service
from sidequest_api.domain.softres.services import SoftresBattlenetSession, SoftresService, list_raids, raid_loot
from sidequest_api.domain.softres.softres_it import fetch_raid
from sidequest_api.domain.softres.suggestions import close_names, suggest
from sidequest_api.lib.battlenet import SOFTRES_BATTLENET_SESSION_KEY
from sidequest_api.lib.game_data import provide_optional_game_data
from sidequest_api.lib.member_auth import is_officer, provide_optional_member
from sidequest_api.lib.officer_audit import record_officer_audit
from sidequest_api.lib.openapi import NOT_A_MEMBER, NOT_SIGNED_IN, SECURITY_SESSION, GuildIdPath
from sidequest_api.lib.website import EDGE_CACHE_HEADER, SKIP_SESSION
from sidequest_api.lib.wowhead import provide_wowhead
from sidequest_common.models import Member
from sidequest_common.models import SoftresSheet as SoftresSheetRow
from sidequest_common.schemas import (
    CHARACTER_SLUG_MAX_LENGTH,
    CHARACTER_SLUG_PATTERN,
    SoftresAddonApplyResult,
    SoftresAddonExport,
    SoftresAddonUpload,
    SoftresChange,
    SoftresDeletedSheet,
    SoftresDiscordAck,
    SoftresDiscordGroup,
    SoftresDiscordRequest,
    SoftresDiscordSheetCreated,
    SoftresEntry,
    SoftresEntryIn,
    SoftresEntryResult,
    SoftresHelperJoin,
    SoftresIdentity,
    SoftresImport,
    SoftresNameMatch,
    SoftresRaid,
    SoftresRecap,
    SoftresRunLoot,
    SoftresRunPage,
    SoftresSheet,
    SoftresSheetCreate,
    SoftresSheetFromDiscord,
    SoftresSheetSummary,
    SoftresSheetUpdate,
    SoftresSuggestions,
    WowClass,
)
from sidequest_common.settings import WebSettings

EDGE_RAIDS_CACHE = ResponseHeader(name=EDGE_CACHE_HEADER, value="max-age=3600, stale-while-revalidate=86400")
NOT_A_MANAGER = ResponseSpec(None, description="You are not this sheet's creator, a helper or an officer.")
NOT_AN_OWNER = ResponseSpec(None, description="You are not this sheet's creator or an officer.")
SHEET_NOT_FOUND = ResponseSpec(None, description="Unknown sheet code.")
LOCKED = ResponseSpec(None, description="The sheet is locked.")
TAKEN = ResponseSpec(None, description="Another entry already has this character's name on this sheet.")
SIGN_IN_REQUIRED = ResponseSpec(
    None, description="This sheet needs a Discord or Battle.net identity to save a soft reserve."
)
DISCORD_BUSY = ResponseSpec(None, description="A Discord group is already requested or running for this sheet.")
_NOT_SITE_GUILD = ResponseSpec(None, description="This guild_id is not the SideQuest server.")
_NOT_SITE_GUILD_OR_SHEET = ResponseSpec(
    None, description="This guild_id is not the SideQuest server, or the sheet code is unknown."
)
_ALREADY_ACKED = ResponseSpec(None, description="This sheet's Discord group request was already acknowledged.")
_NOT_SITE_GUILD_OR_CHANNEL = ResponseSpec(
    None, description="This guild_id is not the SideQuest server, or no sheet's Discord channel is channel_id."
)
_ALREADY_LINKED = ResponseSpec(
    None, description="The group's channel already has a non-ended linked sheet; `extra.code` is the existing one."
)

_SOFTRES_TOKEN_HEADER = Annotated[
    str | None,
    HeaderParameter(
        name="X-Softres-Token",
        required=False,
        description="The viewer's typed-only entry token, from an earlier `PUT .../entry` response.",
    ),
]
_CODE_PATH = Annotated[str, Parameter(description="The sheet's public 8-character code.", max_length=8, min_length=8)]
_ENTRY_ID_PATH = Annotated[UUID, Parameter(description="The entry's id.")]


def _require_site_guild(guild_id: int, web_settings: WebSettings) -> None:
    if guild_id != web_settings.GUILD_ID:
        msg = f"No guild {guild_id}"
        raise NotFoundException(msg)


def _content_disposition_attachment(filename: str) -> str:
    message = Message()
    message.add_header("Content-Disposition", "attachment", filename=filename)
    return message["Content-Disposition"]


async def _require_manager(
    softres_service: SoftresService, code: str, member: Member | None, web_settings: WebSettings
) -> SoftresSheetRow:
    sheet = await softres_service.get_sheet(code)
    if member is None:
        msg = "Not authenticated"
        raise NotAuthorizedException(msg)
    if not await softres_service.can_manage(sheet, member, web_settings.OFFICER_ROLE_IDS):
        msg = "Not this sheet's leader, a helper or an officer"
        raise PermissionDeniedException(msg)
    return sheet


async def _require_owner(
    softres_service: SoftresService, code: str, member: Member, web_settings: WebSettings
) -> SoftresSheetRow:
    sheet = await softres_service.get_sheet(code)
    if not softres_service.owns(sheet, member, web_settings.OFFICER_ROLE_IDS):
        msg = "Not this sheet's creator or an officer"
        raise PermissionDeniedException(msg)
    return sheet


async def _managed_sheet(
    softres_service: SoftresService, sheet: SoftresSheetRow, member: Member, web_settings: WebSettings
) -> SoftresSheet:
    return await softres_service.sheet_schema(
        sheet,
        member=member,
        officer_role_ids=web_settings.OFFICER_ROLE_IDS,
        battlenet=None,
        token=None,
        guild_id=web_settings.GUILD_ID,
    )


async def _audit_if_officer(
    softres_service: SoftresService,
    sheet: SoftresSheetRow,
    *,
    actor: Member,
    web_settings: WebSettings,
    action: str,
    summary: str,
) -> None:
    """Officers acting on a sheet they didn't create also write an audit row.

    Creators managing their own sheet don't trigger it.
    """
    if sheet.created_by != actor.id and is_officer(actor, web_settings.OFFICER_ROLE_IDS):
        await record_officer_audit(
            softres_service.repository.session,
            actor=actor,
            action=action,
            subject_type="softres_sheet",
            subject_id=sheet.code,
            summary=summary,
        )


class SoftresController(Controller):
    """``/api/softres``."""

    path = "/api/softres"
    tags = ["Soft reserves"]
    dependencies = {
        "softres_service": Provide(provide_softres_service),
        "characters_service": Provide(provide_characters_service),
        "items_service": Provide(provide_items_service),
        "game_data": Provide(provide_optional_game_data),
        "optional_member": Provide(provide_optional_member),
        "softres_battlenet": Provide(provide_softres_battlenet),
        "wowhead": Provide(provide_wowhead),
    }

    @get(
        "/raids",
        operation_id="ListSoftresRaids",
        opt=SKIP_SESSION,
        response_headers=[EDGE_RAIDS_CACHE],
        summary="List soft-reserves raids",
        description=(
            "Returns the three Forever raids soft reserves covers, each with its full loot table in kill order "
            "(Barrow Deeps' trash loot as a last pseudo-boss `Trash`), from the OneForAll addon catalog."
        ),
        response_description="The raids.",
    )
    async def list_raids(self) -> list[SoftresRaid]:
        return list_raids()

    @get(
        "/raids/{slug:str}/suggestions",
        operation_id="ListSoftresSuggestions",
        opt=SKIP_SESSION,
        responses={404: ResponseSpec(None, description="Unknown raid.")},
        summary="Suggest reserves for a class",
        description=(
            "Returns a raid's drops worth reserving for one class and spec, best first, scored with stat weights. With "
            "`character`, drops are compared with the gear Battle.net last published for them, and only upgrades are "
            "listed. Without `spec`, uses the character's Battle.net spec, else the class's first. Trinket procs, "
            "on-use effects and set bonuses aren't scored."
        ),
        response_description="The suggestions, and every drop the class can use.",
    )
    async def list_suggestions(
        self,
        *,
        characters_service: NamedDependency[CharactersService],
        game_data: NamedDependency[AsyncClient | None],
        wowsims_dir: NamedDependency[Path],
        slug: Annotated[str, Parameter(description="The raid's slug, such as `hyjal-summit`.", max_length=40)],
        wow_class: Annotated[WowClass, Parameter(description="The class to suggest for.")],
        spec: Annotated[str | None, Parameter(description="A `specs` key.", max_length=20)] = None,
        character: Annotated[
            str | None,
            Parameter(
                description="A `name-surname` slug to compare gear with.",
                max_length=CHARACTER_SLUG_MAX_LENGTH,
                pattern=CHARACTER_SLUG_PATTERN,
            ),
        ] = None,
    ) -> SoftresSuggestions:
        page = None
        if character is not None and game_data is not None:
            # Unknown to Battle.net, or Battle.net is down: suggest from the class alone.
            with suppress(HTTPException):
                page = to_page(await characters_service.get_character(character.casefold(), game_data))
        return suggest(raid_loot(slug), wow_class, spec, page, wowsims_dir)

    @get(
        "/characters",
        operation_id="FindSoftresCharacters",
        opt=SKIP_SESSION,
        summary="Find a character by a mistyped name",
        description=(
            "Returns up to five characters whose name is close to `q`, closest first, for a player typing their name "
            "on a sheet. Searches only the published Battle.net profiles the site has stored, the same ones Search "
            "characters covers."
        ),
        response_description="The close matches.",
    )
    async def find_characters(
        self,
        softres_service: NamedDependency[SoftresService],
        q: Annotated[str, Parameter(description="The name as typed.", min_length=3, max_length=60)],
    ) -> list[SoftresNameMatch]:
        return await close_names(softres_service.repository.session, q)

    @get(
        "/me",
        operation_id="GetSoftresIdentity",
        summary="Get my soft-reserves identity",
        description=(
            "Returns how the viewer may identify a soft reserve: their signed-in Discord identity, their soft-"
            "reserves Battle.net session, and the characters they may pick from either."
        ),
        response_description="The viewer's soft-reserves identity.",
    )
    async def get_identity(
        self,
        softres_service: NamedDependency[SoftresService],
        optional_member: NamedDependency[Member | None],
        softres_battlenet: NamedDependency[SoftresBattlenetSession | None],
    ) -> SoftresIdentity:
        return await softres_service.identity(optional_member, softres_battlenet)

    @post(
        "/me/battlenet/forget",
        operation_id="ForgetSoftresBattlenet",
        status_code=204,
        summary="Forget my soft-reserves Battle.net session",
        description="Clears the visitor's soft-reserves Battle.net session (does not touch a linked member account).",
        response_description="The session was cleared.",
    )
    async def forget_battlenet(self, request: Request) -> None:
        request.session.pop(SOFTRES_BATTLENET_SESSION_KEY, None)

    @get(
        "/",
        operation_id="ListMySoftresSheets",
        security=SECURITY_SESSION,
        responses={401: NOT_SIGNED_IN, 403: NOT_A_MEMBER},
        summary="List my soft-reserves sheets",
        description="Returns sheets the signed-in member created; an officer sees every sheet. Newest first, 50 max.",
        response_description="The sheets.",
    )
    async def list_sheets(
        self,
        softres_service: NamedDependency[SoftresService],
        current_member: NamedDependency[Member],
        web_settings: NamedDependency[WebSettings],
    ) -> list[SoftresSheetSummary]:
        return await softres_service.list_sheets(current_member, officer_role_ids=web_settings.OFFICER_ROLE_IDS)

    @get(
        "/runs",
        operation_id="ListSoftresRuns",
        security=SECURITY_SESSION,
        responses={401: NOT_SIGNED_IN, 403: NOT_A_MEMBER},
        summary="List past soft-reserve raids",
        description=(
            "Returns raids guild members ran on soft reserves, newest first, leaving out raids where nothing died and "
            "nobody won anything, and those hidden with `unlisted`. "
            "Guild members only, since sheets are otherwise reached by their link."
        ),
        response_description="One page of raids.",
    )
    async def list_runs(
        self,
        *,
        softres_service: NamedDependency[SoftresService],
        current_member: NamedDependency[Member],
        web_settings: NamedDependency[WebSettings],
        raid: Annotated[
            str | None, Parameter(description="Only this raid's slug, such as `hyjal-summit`.", max_length=40)
        ] = None,
        q: Annotated[
            str | None, Parameter(description="Only raids where this item dropped or this player won.", max_length=60)
        ] = None,
        page: Annotated[int, Parameter(description="Starts at 1.", ge=1, le=1000)] = 1,
        hidden: Annotated[
            bool, Parameter(description="Instead, the raids kept off the list that the viewer could show again.")
        ] = False,
    ) -> SoftresRunPage:
        return await softres_service.list_runs(
            current_member,
            officer_role_ids=web_settings.OFFICER_ROLE_IDS,
            raid=raid,
            query=q,
            page=page,
            hidden=hidden,
        )

    @get(
        "/runs/loot",
        operation_id="ListSoftresRunLoot",
        security=SECURITY_SESSION,
        responses={401: NOT_SIGNED_IN, 403: NOT_A_MEMBER},
        summary="List loot from past raids",
        description="Returns everything won or disenchanted in the raids `GET /api/softres/runs` lists, newest first.",
        response_description="The drops, 3,000 at most.",
    )
    async def list_run_loot(
        self,
        softres_service: NamedDependency[SoftresService],
        current_member: NamedDependency[Member],  # noqa: ARG002 - the member guard: signed in and in the guild
        wowhead: NamedDependency[httpx.AsyncClient],
    ) -> list[SoftresRunLoot]:
        return await softres_service.list_run_loot(wowhead)

    @get(
        "/deleted",
        operation_id="ListDeletedSoftresSheets",
        security=SECURITY_SESSION,
        responses={401: NOT_SIGNED_IN, 403: NOT_A_MEMBER},
        summary="List deleted soft-reserves sheets",
        description=(
            "Returns deleted sheets the signed-in member can still restore: their own, or every one for an officer. "
            "A sheet is erased 30 days after it was deleted. Latest first, 50 max."
        ),
        response_description="The restorable sheets.",
    )
    async def list_deleted_sheets(
        self,
        softres_service: NamedDependency[SoftresService],
        current_member: NamedDependency[Member],
        web_settings: NamedDependency[WebSettings],
    ) -> list[SoftresDeletedSheet]:
        return await softres_service.list_deleted(current_member, officer_role_ids=web_settings.OFFICER_ROLE_IDS)

    @post(
        "/",
        operation_id="CreateSoftresSheet",
        status_code=201,
        security=SECURITY_SESSION,
        responses={401: NOT_SIGNED_IN, 403: NOT_A_MEMBER},
        summary="Create a soft-reserves sheet",
        description="Creates a new SR sheet for one of the three raids, owned by the signed-in member.",
        response_description="The new sheet.",
    )
    async def create_sheet(
        self,
        *,
        data: JSONBody[SoftresSheetCreate],
        softres_service: NamedDependency[SoftresService],
        current_member: NamedDependency[Member],
        items_service: NamedDependency[ItemsService],
        game_data: NamedDependency[AsyncClient | None],
        web_settings: NamedDependency[WebSettings],
    ) -> SoftresSheet:
        sheet = await softres_service.create_sheet(
            current_member, data, items_service=items_service, game_data=game_data
        )
        if data.discord_group:
            await softres_service.request_discord(sheet, actor=current_member)
        return await softres_service.sheet_schema(
            sheet,
            member=current_member,
            officer_role_ids=web_settings.OFFICER_ROLE_IDS,
            battlenet=None,
            token=None,
            guild_id=web_settings.GUILD_ID,
        )

    @post(
        "/import/softres-it",
        operation_id="ImportSoftresIt",
        status_code=201,
        security=SECURITY_SESSION,
        responses={
            400: ResponseSpec(None, description="Invalid link or unsupported, hidden or conflicting reserves."),
            401: NOT_SIGNED_IN,
            403: NOT_A_MANAGER,
            404: SHEET_NOT_FOUND,
            409: ResponseSpec(None, description="The destination already has player picks."),
            502: ResponseSpec(None, description="Softres.it did not return a readable raid."),
        },
        summary="Import a public Softres.it raid",
        description="Copies public reserves to a new sheet or an empty sheet you manage. No ongoing sync.",
        response_description="The populated sheet, ready for addon export.",
    )
    async def import_softres_it(
        self,
        data: JSONBody[SoftresImport],
        softres_service: NamedDependency[SoftresService],
        authenticated_member: NamedDependency[Member],
        web_settings: NamedDependency[WebSettings],
    ) -> SoftresSheet:
        target = None
        if not data.sheet_code and not authenticated_member.is_guild_member:
            msg = "Only guild members can start a sheet"
            raise PermissionDeniedException(msg)
        if data.sheet_code:
            target = await _require_manager(softres_service, data.sheet_code, authenticated_member, web_settings)
        raid = await fetch_raid(data.link)
        sheet = await softres_service.import_raid(authenticated_member, raid, target=target)
        if target is not None:
            await _audit_if_officer(
                softres_service,
                sheet,
                actor=authenticated_member,
                web_settings=web_settings,
                action="softres.import",
                summary=f"Imported {len(raid.entries)} players from Softres.it {raid.code} into {sheet.code}",
            )
        return await softres_service.sheet_schema(
            sheet,
            member=authenticated_member,
            officer_role_ids=web_settings.OFFICER_ROLE_IDS,
            battlenet=None,
            token=None,
            guild_id=web_settings.GUILD_ID,
        )

    @get(
        "/{code:str}",
        operation_id="GetSoftresSheet",
        responses={404: SHEET_NOT_FOUND},
        summary="Get a soft-reserves sheet",
        description=(
            "Returns one sheet by its public code: its settings, loot and every visible entry. Reads the viewer's "
            "own entry (`mine`) by signed-in member, soft-reserves Battle.net session, or `X-Softres-Token`. "
            "`entries` is withheld (`hidden: true`) from a non-manager viewer while the sheet hides reserves and "
            "is not yet locked; `entry_count` still counts accurately."
        ),
        response_description="The sheet.",
    )
    async def get_sheet(
        self,
        *,
        code: _CODE_PATH,
        softres_service: NamedDependency[SoftresService],
        optional_member: NamedDependency[Member | None],
        softres_battlenet: NamedDependency[SoftresBattlenetSession | None],
        web_settings: NamedDependency[WebSettings],
        token: _SOFTRES_TOKEN_HEADER = None,
    ) -> SoftresSheet:
        sheet = await softres_service.get_sheet(code)
        return await softres_service.sheet_schema(
            sheet,
            member=optional_member,
            officer_role_ids=web_settings.OFFICER_ROLE_IDS,
            battlenet=softres_battlenet,
            token=token,
            guild_id=web_settings.GUILD_ID,
        )

    @patch(
        "/{code:str}",
        operation_id="UpdateSoftresSheet",
        security=SECURITY_SESSION,
        responses={401: NOT_SIGNED_IN, 403: NOT_A_MANAGER, 404: SHEET_NOT_FOUND},
        summary="Update a soft-reserves sheet",
        description=(
            "Updates the present fields of a sheet (manager: its creator, a helper or an officer). `raid` may not be "
            "changed. `locked: true` sets `locked_at` to now; `locked: false` clears `locked_at` and `locks_at`. "
            "`ended: true` ends the raid, locks the sheet and marks bosses with a kill or loot down."
        ),
        response_description="The updated sheet.",
    )
    async def update_sheet(
        self,
        *,
        code: _CODE_PATH,
        data: JSONBody[SoftresSheetUpdate],
        softres_service: NamedDependency[SoftresService],
        authenticated_member: NamedDependency[Member],
        items_service: NamedDependency[ItemsService],
        game_data: NamedDependency[AsyncClient | None],
        web_settings: NamedDependency[WebSettings],
    ) -> SoftresSheet:
        sheet = await _require_manager(softres_service, code, authenticated_member, web_settings)
        await softres_service.update_sheet(
            sheet, data, items_service=items_service, game_data=game_data, actor=authenticated_member
        )
        await _audit_if_officer(
            softres_service,
            sheet,
            actor=authenticated_member,
            web_settings=web_settings,
            action="softres.update",
            summary=f"Updated soft-reserves sheet {code}",
        )
        return await softres_service.sheet_schema(
            sheet,
            member=authenticated_member,
            officer_role_ids=web_settings.OFFICER_ROLE_IDS,
            battlenet=None,
            token=None,
            guild_id=web_settings.GUILD_ID,
        )

    @delete(
        "/{code:str}",
        operation_id="DeleteSoftresSheet",
        status_code=204,
        security=SECURITY_SESSION,
        responses={401: NOT_SIGNED_IN, 403: NOT_A_MANAGER, 404: SHEET_NOT_FOUND},
        summary="Delete a soft-reserves sheet",
        description=(
            "Hides a sheet everywhere (its creator or an officer). It can be restored for 30 days, then it "
            "is erased with its entries and history."
        ),
        response_description="The sheet was deleted.",
    )
    async def delete_sheet(
        self,
        code: _CODE_PATH,
        softres_service: NamedDependency[SoftresService],
        current_member: NamedDependency[Member],
        web_settings: NamedDependency[WebSettings],
    ) -> None:
        sheet = await _require_owner(softres_service, code, current_member, web_settings)
        await _audit_if_officer(
            softres_service,
            sheet,
            actor=current_member,
            web_settings=web_settings,
            action="softres.delete",
            summary=f"Deleted soft-reserves sheet {code}",
        )
        await softres_service.delete_sheet(sheet, actor=current_member)

    @post(
        "/{code:str}/restore",
        operation_id="RestoreSoftresSheet",
        status_code=204,
        security=SECURITY_SESSION,
        responses={401: NOT_SIGNED_IN, 403: NOT_A_MANAGER, 404: SHEET_NOT_FOUND},
        summary="Restore a deleted soft-reserves sheet",
        description=(
            "Brings back a sheet deleted in the last 30 days, with the same link, picks, kills and history (manager: "
            "its creator or an officer). Returns 404 when no such sheet is waiting to be restored."
        ),
        response_description="The sheet was restored.",
    )
    async def restore_sheet(
        self,
        code: _CODE_PATH,
        softres_service: NamedDependency[SoftresService],
        current_member: NamedDependency[Member],
        web_settings: NamedDependency[WebSettings],
    ) -> None:
        sheet = await softres_service.get_deleted_sheet(code)
        if not softres_service.owns(sheet, current_member, web_settings.OFFICER_ROLE_IDS):
            msg = "Not this sheet's creator or an officer"
            raise PermissionDeniedException(msg)
        await _audit_if_officer(
            softres_service,
            sheet,
            actor=current_member,
            web_settings=web_settings,
            action="softres.restore",
            summary=f"Restored soft-reserves sheet {code}",
        )
        await softres_service.restore_sheet(sheet, actor=current_member)

    @post(
        "/{code:str}/discord",
        operation_id="RequestSoftresDiscord",
        security=SECURITY_SESSION,
        responses={401: NOT_SIGNED_IN, 403: NOT_A_MANAGER, 404: SHEET_NOT_FOUND, 409: DISCORD_BUSY},
        summary="Start a Discord PUG group",
        description=(
            "Requests the Discord bot open a one-click PUG voice/chat group for this sheet (manager: its creator, "
            "a helper or an officer). 409 `discord_busy` if a group is already requested or running (and not ended). "
            "The bot polls for the request and acks with the invite; `discord.status` then moves to `ready` or "
            "`failed`, visible to every viewer."
        ),
        response_description="The sheet, with its pending Discord group request.",
    )
    async def request_discord(
        self,
        code: _CODE_PATH,
        softres_service: NamedDependency[SoftresService],
        authenticated_member: NamedDependency[Member],
        web_settings: NamedDependency[WebSettings],
    ) -> SoftresSheet:
        sheet = await _require_manager(softres_service, code, authenticated_member, web_settings)
        await softres_service.request_discord(sheet, actor=authenticated_member)
        await _audit_if_officer(
            softres_service,
            sheet,
            actor=authenticated_member,
            web_settings=web_settings,
            action="softres.discord",
            summary=f"Started a Discord group for soft-reserves sheet {code}",
        )
        return await softres_service.sheet_schema(
            sheet,
            member=authenticated_member,
            officer_role_ids=web_settings.OFFICER_ROLE_IDS,
            battlenet=None,
            token=None,
            guild_id=web_settings.GUILD_ID,
        )

    @put(
        "/{code:str}/entry",
        operation_id="PutSoftresEntry",
        responses={403: SIGN_IN_REQUIRED, 404: SHEET_NOT_FOUND, 409: LOCKED},
        summary="Reserve or change my soft reserve",
        description=(
            "Creates or replaces the viewer's own entry, identified by signed-in member, soft-reserves Battle.net "
            "session, or `X-Softres-Token`. 409 `locked` once the sheet is locked. 400 if `items` is empty, over "
            "`reserves_per_player` (plus any bonus reserves), names an unknown or hard-reserved item, repeats an "
            "item without `allow_double` or over its `limits.copies`, is over an item's player cap, is restricted "
            "to other classes, or the viewer's class can't use it under `limits.usable`. 403 if the sheet requires "
            "a Discord or Battle.net identity and the viewer has neither. 409 `taken` if another entry already "
            "has this name, unless the save is Battle.net-verified and the existing entry with that name is not. "
            "Only a brand-new typed (unverified) entry's response carries a new `token`, which the page keeps for "
            "`X-Softres-Token` on later requests."
        ),
        response_description="The saved entry, and a new token if it was just created without Discord/Battle.net.",
    )
    async def put_entry(
        self,
        *,
        code: _CODE_PATH,
        data: JSONBody[SoftresEntryIn],
        softres_service: NamedDependency[SoftresService],
        optional_member: NamedDependency[Member | None],
        softres_battlenet: NamedDependency[SoftresBattlenetSession | None],
        web_settings: NamedDependency[WebSettings],
        wowsims_dir: NamedDependency[Path],
        token: _SOFTRES_TOKEN_HEADER = None,
    ) -> SoftresEntryResult:
        sheet = await softres_service.get_sheet(code)
        entry, new_token = await softres_service.put_entry(
            sheet, data, member=optional_member, battlenet=softres_battlenet, token=token, wowsims_dir=wowsims_dir
        )
        manager = await softres_service.can_manage(sheet, optional_member, web_settings.OFFICER_ROLE_IDS)
        return SoftresEntryResult(entry=await softres_service.entry_schema(entry, reveal=manager), token=new_token)

    @delete(
        "/{code:str}/entry",
        operation_id="DeleteSoftresEntry",
        status_code=204,
        responses={404: SHEET_NOT_FOUND},
        summary="Remove my soft reserve",
        description=(
            "Deletes the viewer's own entry, identified the same way as `PUT .../entry`. 404 if they have none."
        ),
        response_description="The entry was removed.",
    )
    async def delete_own_entry(
        self,
        code: _CODE_PATH,
        softres_service: NamedDependency[SoftresService],
        optional_member: NamedDependency[Member | None],
        softres_battlenet: NamedDependency[SoftresBattlenetSession | None],
        token: _SOFTRES_TOKEN_HEADER = None,
    ) -> None:
        sheet = await softres_service.get_sheet(code)
        await softres_service.delete_own_entry(sheet, member=optional_member, battlenet=softres_battlenet, token=token)

    @post(
        "/{code:str}/entries",
        operation_id="AddSoftresEntry",
        status_code=201,
        security=SECURITY_SESSION,
        responses={401: NOT_SIGNED_IN, 403: NOT_A_MANAGER, 404: SHEET_NOT_FOUND, 409: TAKEN},
        summary="Add a soft reserve for someone else",
        description=("Adds an entry for a player the manager reserved by other means (e.g. a whisper). Ignores locks."),
        response_description="The new entry.",
    )
    async def add_entry(
        self,
        code: _CODE_PATH,
        data: JSONBody[SoftresEntryIn],
        softres_service: NamedDependency[SoftresService],
        authenticated_member: NamedDependency[Member],
        web_settings: NamedDependency[WebSettings],
    ) -> SoftresEntry:
        sheet = await _require_manager(softres_service, code, authenticated_member, web_settings)
        entry = await softres_service.add_entry_as_manager(sheet, data, actor=authenticated_member)
        await _audit_if_officer(
            softres_service,
            sheet,
            actor=authenticated_member,
            web_settings=web_settings,
            action="softres.add_entry",
            summary=f"Added {data.character} to soft-reserves sheet {code}",
        )
        return await softres_service.entry_schema(entry, reveal=True)

    @put(
        "/{code:str}/entries/{entry_id:uuid}",
        operation_id="UpdateSoftresEntry",
        security=SECURITY_SESSION,
        responses={401: NOT_SIGNED_IN, 403: NOT_A_MANAGER, 404: SHEET_NOT_FOUND, 409: TAKEN},
        summary="Fix a soft reserve",
        description="Fixes a typo'd name, class or items on an entry (manager). Ignores locks.",
        response_description="The updated entry.",
    )
    async def update_entry(
        self,
        *,
        code: _CODE_PATH,
        entry_id: _ENTRY_ID_PATH,
        data: JSONBody[SoftresEntryIn],
        softres_service: NamedDependency[SoftresService],
        authenticated_member: NamedDependency[Member],
        web_settings: NamedDependency[WebSettings],
    ) -> SoftresEntry:
        sheet = await _require_manager(softres_service, code, authenticated_member, web_settings)
        entry = await softres_service.update_entry_as_manager(sheet, entry_id, data, actor=authenticated_member)
        await _audit_if_officer(
            softres_service,
            sheet,
            actor=authenticated_member,
            web_settings=web_settings,
            action="softres.update_entry",
            summary=f"Edited {data.character} on soft-reserves sheet {code}",
        )
        return await softres_service.entry_schema(entry, reveal=True)

    @delete(
        "/{code:str}/entries/{entry_id:uuid}",
        operation_id="DeleteSoftresEntryAsManager",
        status_code=204,
        security=SECURITY_SESSION,
        responses={401: NOT_SIGNED_IN, 403: NOT_A_MANAGER, 404: SHEET_NOT_FOUND},
        summary="Remove a soft reserve",
        description="Removes an entry (manager). Ignores locks.",
        response_description="The entry was removed.",
    )
    async def delete_entry(
        self,
        code: _CODE_PATH,
        entry_id: _ENTRY_ID_PATH,
        softres_service: NamedDependency[SoftresService],
        authenticated_member: NamedDependency[Member],
        web_settings: NamedDependency[WebSettings],
    ) -> None:
        sheet = await _require_manager(softres_service, code, authenticated_member, web_settings)
        await softres_service.delete_entry_as_manager(sheet, entry_id, actor=authenticated_member)
        await _audit_if_officer(
            softres_service,
            sheet,
            actor=authenticated_member,
            web_settings=web_settings,
            action="softres.delete_entry",
            summary=f"Removed an entry from soft-reserves sheet {code}",
        )

    @post(
        "/{code:str}/helper-code",
        operation_id="CreateSoftresHelperCode",
        status_code=200,
        security=SECURITY_SESSION,
        responses={401: NOT_SIGNED_IN, 403: NOT_AN_OWNER, 404: SHEET_NOT_FOUND},
        summary="Make a helper code",
        description=(
            "Gives a sheet a new helper code, replacing any earlier one (its creator or an officer). Anyone signed in "
            "with Discord who enters it can run the sheet. People who already joined stay."
        ),
        response_description="The sheet, with its new `helper_code`.",
    )
    async def create_helper_code(
        self,
        code: _CODE_PATH,
        softres_service: NamedDependency[SoftresService],
        current_member: NamedDependency[Member],
        web_settings: NamedDependency[WebSettings],
    ) -> SoftresSheet:
        sheet = await _require_owner(softres_service, code, current_member, web_settings)
        await softres_service.set_helper_code(sheet, on=True, actor=current_member)
        return await _managed_sheet(softres_service, sheet, current_member, web_settings)

    @delete(
        "/{code:str}/helper-code",
        operation_id="DeleteSoftresHelperCode",
        status_code=200,
        security=SECURITY_SESSION,
        responses={401: NOT_SIGNED_IN, 403: NOT_AN_OWNER, 404: SHEET_NOT_FOUND},
        summary="Turn off the helper code",
        description="Stops the helper code working (its creator or an officer). People who already joined stay.",
        response_description="The sheet, without a `helper_code`.",
    )
    async def delete_helper_code(
        self,
        code: _CODE_PATH,
        softres_service: NamedDependency[SoftresService],
        current_member: NamedDependency[Member],
        web_settings: NamedDependency[WebSettings],
    ) -> SoftresSheet:
        sheet = await _require_owner(softres_service, code, current_member, web_settings)
        await softres_service.set_helper_code(sheet, on=False, actor=current_member)
        return await _managed_sheet(softres_service, sheet, current_member, web_settings)

    @post(
        "/{code:str}/helpers",
        operation_id="JoinSoftresHelpers",
        status_code=200,
        security=SECURITY_SESSION,
        responses={
            401: NOT_SIGNED_IN,
            403: ResponseSpec(None, description="The helper code is wrong or no longer works."),
            404: SHEET_NOT_FOUND,
        },
        summary="Help run a sheet",
        description=(
            "Lets the signed-in viewer run a sheet with its helper code. They needn't be a guild member. Helpers can "
            "do everything except delete the sheet and manage helpers, and the history names them."
        ),
        response_description="The sheet, as its new helper sees it.",
    )
    async def join_helpers(
        self,
        code: _CODE_PATH,
        data: JSONBody[SoftresHelperJoin],
        softres_service: NamedDependency[SoftresService],
        authenticated_member: NamedDependency[Member],
        web_settings: NamedDependency[WebSettings],
    ) -> SoftresSheet:
        sheet = await softres_service.get_sheet(code)
        await softres_service.join_as_helper(
            sheet, data.helper_code, actor=authenticated_member, officer_role_ids=web_settings.OFFICER_ROLE_IDS
        )
        return await _managed_sheet(softres_service, sheet, authenticated_member, web_settings)

    @delete(
        "/{code:str}/helpers/{helper_id:uuid}",
        operation_id="RemoveSoftresHelper",
        status_code=200,
        security=SECURITY_SESSION,
        responses={401: NOT_SIGNED_IN, 403: NOT_AN_OWNER, 404: SHEET_NOT_FOUND},
        summary="Remove a helper",
        description=(
            "Stops someone helping: the viewer themselves, or anyone for the sheet's creator or an officer. Removing "
            "someone else also replaces the helper code."
        ),
        response_description="The sheet, as the viewer now sees it.",
    )
    async def remove_helper(
        self,
        code: _CODE_PATH,
        helper_id: Annotated[UUID, Parameter(description="The helper's id.")],
        softres_service: NamedDependency[SoftresService],
        authenticated_member: NamedDependency[Member],
        web_settings: NamedDependency[WebSettings],
    ) -> SoftresSheet:
        sheet = await _require_manager(softres_service, code, authenticated_member, web_settings)
        owner = softres_service.owns(sheet, authenticated_member, web_settings.OFFICER_ROLE_IDS)
        await softres_service.remove_helper(sheet, helper_id, actor=authenticated_member, owner=owner)
        return await _managed_sheet(softres_service, sheet, authenticated_member, web_settings)

    @get(
        "/{code:str}/recap",
        operation_id="GetSoftresRecap",
        responses={404: SHEET_NOT_FOUND},
        summary="Get a raid's loot recap",
        description=(
            "Returns the raid in the order it happened: each boss with its recorded kill, attempts, and who got "
            "what from it. Loot comes from the leader's SideQuest addon, kills from uploaded pulls."
        ),
        response_description="The recap.",
    )
    async def get_recap(
        self,
        code: _CODE_PATH,
        softres_service: NamedDependency[SoftresService],
        optional_member: NamedDependency[Member | None],
        wowhead: NamedDependency[httpx.AsyncClient],
    ) -> SoftresRecap:
        sheet = await softres_service.get_sheet(code)
        return await softres_service.recap(sheet, member=optional_member, wowhead=wowhead)

    @get(
        "/{code:str}/history",
        operation_id="GetSoftresHistory",
        security=SECURITY_SESSION,
        responses={401: NOT_SIGNED_IN, 403: NOT_A_MANAGER, 404: SHEET_NOT_FOUND},
        summary="Get a sheet's change history",
        description="Returns every logged change to a sheet or its entries, newest first (manager).",
        response_description="The change history.",
    )
    async def get_history(
        self,
        code: _CODE_PATH,
        softres_service: NamedDependency[SoftresService],
        authenticated_member: NamedDependency[Member],
        web_settings: NamedDependency[WebSettings],
    ) -> list[SoftresChange]:
        sheet = await _require_manager(softres_service, code, authenticated_member, web_settings)
        return await softres_service.history(sheet)

    @get(
        "/{code:str}/addon",
        operation_id="GetSoftresAddonExport",
        security=SECURITY_SESSION,
        responses={401: NOT_SIGNED_IN, 403: NOT_A_MANAGER, 404: SHEET_NOT_FOUND},
        summary="Get the addon import string",
        description="Returns the `SQS1:` string to paste into the SideQuest addon's soft-reserves import (manager).",
        response_description="The addon import string.",
    )
    async def get_addon_export(
        self,
        code: _CODE_PATH,
        softres_service: NamedDependency[SoftresService],
        authenticated_member: NamedDependency[Member],
        web_settings: NamedDependency[WebSettings],
    ) -> SoftresAddonExport:
        sheet = await _require_manager(softres_service, code, authenticated_member, web_settings)
        return await softres_service.build_addon_export(sheet, base_url=web_settings.BASE_URL)

    @post(
        "/{code:str}/addon",
        operation_id="ApplySoftresAddonUpdate",
        status_code=200,
        security=SECURITY_SESSION,
        responses={
            400: ResponseSpec(None, description="Malformed payload, wrong sheet/raid, or invalid SR/HR/boss data."),
            401: NOT_SIGNED_IN,
            403: NOT_A_MANAGER,
            404: SHEET_NOT_FOUND,
            409: ResponseSpec(
                None, description="A stale/out-of-order replay, or the sheet changed on the site since this update."
            ),
        },
        summary="Apply the addon's offline edits",
        description=(
            "Merges a SideQuest addon's offline soft-reserve edits and boss kills (the `SQR1:` return string, "
            "pasted or auto-uploaded from the addon) back into the sheet (manager: its creator, a helper or an "
            "officer). Kills merge as a union with the site's, minus any boss the payload explicitly revives, so an "
            "older client's replay can never undo a kill the site already recorded. A duplicate upload of an update "
            "already applied is a no-op (`unchanged`). The addon's loot log and raid end are saved even when its "
            "reserves are refused with a 409."
        ),
        response_description="Whether the update changed the sheet.",
    )
    async def apply_addon_update(
        self,
        code: _CODE_PATH,
        data: JSONBody[SoftresAddonUpload],
        softres_service: NamedDependency[SoftresService],
        authenticated_member: NamedDependency[Member],
        web_settings: NamedDependency[WebSettings],
    ) -> SoftresAddonApplyResult:
        if not authenticated_member.is_guild_member:
            # A guild member's addon may also start the sheet it sends. A helper from outside needs one that exists.
            await _require_manager(softres_service, code, authenticated_member, web_settings)
        result = await softres_service.apply_addon_update(
            data.payload,
            authenticated_member,
            acting_as_officer=is_officer(authenticated_member, web_settings.OFFICER_ROLE_IDS),
            expected_code=code,
        )
        await softres_service.repository.session.commit()
        sheet = await softres_service.get_sheet(code)
        await _audit_if_officer(
            softres_service,
            sheet,
            actor=authenticated_member,
            web_settings=web_settings,
            action="softres.addon",
            summary=f"Applied an addon update to soft-reserves sheet {code}: {result['message']}",
        )
        return SoftresAddonApplyResult.model_validate(result)

    @get(
        "/{code:str}/gargul",
        operation_id="GetSoftresGargulExport",
        responses={
            403: ResponseSpec(None, description="The sheet hides its reserves from you until it locks."),
            404: SHEET_NOT_FOUND,
        },
        summary="Get the Gargul import string",
        description=(
            "Returns the string to paste into the Gargul addon's soft-reserves import. Anyone who can see the "
            "sheet's reserves may copy it."
        ),
        response_description="The Gargul import string.",
    )
    async def get_gargul_export(
        self,
        code: _CODE_PATH,
        softres_service: NamedDependency[SoftresService],
        optional_member: NamedDependency[Member | None],
        web_settings: NamedDependency[WebSettings],
    ) -> SoftresAddonExport:
        sheet = await softres_service.get_sheet(code)
        if (
            sheet.hide_reserves
            and not softres_service.is_locked(sheet)
            and not await softres_service.can_manage(sheet, optional_member, web_settings.OFFICER_ROLE_IDS)
        ):
            msg = "Reserves are hidden until this sheet locks."
            raise PermissionDeniedException(msg)
        return await softres_service.build_gargul_export(sheet, base_url=web_settings.BASE_URL)

    @get(
        "/{code:str}/csv",
        operation_id="GetSoftresCsv",
        security=SECURITY_SESSION,
        responses={401: NOT_SIGNED_IN, 403: NOT_A_MANAGER, 404: SHEET_NOT_FOUND},
        summary="Download a sheet as CSV",
        description=(
            "Returns one CSV row per soft reserve: character, class, item, boss, note and when it was last changed."
        ),
        response_description="The CSV file.",
    )
    async def get_csv(
        self,
        code: _CODE_PATH,
        softres_service: NamedDependency[SoftresService],
        authenticated_member: NamedDependency[Member],
        web_settings: NamedDependency[WebSettings],
    ) -> Response[bytes]:
        sheet = await _require_manager(softres_service, code, authenticated_member, web_settings)
        csv_text = await softres_service.build_csv(sheet)
        return Response(
            content=csv_text.encode(),
            media_type="text/csv",
            headers={"Content-Disposition": _content_disposition_attachment(f"{code}.csv")},
        )


class SoftresDiscordController(Controller):
    """``/api/guilds/{guild_id}/softres``: the bot's Discord group poll/ack, listen-in lookup, and sheet-from-group.

    The one-click PUG Discord group poll and ack, the listen-in speaker lookup, and starting a sheet from an
    already-open Discord PUG group.
    """

    path = "/softres"
    tags = ["Soft reserves bot"]
    dependencies = {
        "softres_service": Provide(provide_softres_service),
        "members_service": Provide(provide_members_service),
    }

    @get(
        "/discord-requests",
        operation_id="ListSoftresDiscordRequests",
        summary="List pending Discord group requests",
        description=(
            "Returns sheets whose manager requested a Discord PUG group within the last 10 minutes and are still "
            "awaiting an ack, oldest first. Returns 404 for any guild_id other than the SideQuest server."
        ),
        response_description="The pending Discord group requests.",
        responses={404: _NOT_SITE_GUILD},
    )
    async def list_discord_requests(
        self,
        guild_id: GuildIdPath,
        softres_service: NamedDependency[SoftresService],
        web_settings: NamedDependency[WebSettings],
    ) -> list[SoftresDiscordRequest]:
        _require_site_guild(guild_id, web_settings)
        return await softres_service.list_discord_requests(base_url=web_settings.BASE_URL)

    @post(
        "/discord-requests/{code:str}",
        operation_id="AckSoftresDiscordRequest",
        status_code=204,
        summary="Acknowledge a Discord group request",
        description=(
            "Records the bot's PUG group creation result: ready with the invite, channel and session id, or a "
            "failure message shown to the leader verbatim. 404 unknown sheet code; 409 if the sheet isn't "
            "awaiting an ack (already acknowledged). Returns 404 for any guild_id other than the SideQuest server."
        ),
        response_description="The request was acknowledged.",
        responses={404: _NOT_SITE_GUILD_OR_SHEET, 409: _ALREADY_ACKED},
    )
    async def ack_discord_request(
        self,
        guild_id: GuildIdPath,
        code: _CODE_PATH,
        data: JSONBody[SoftresDiscordAck],
        softres_service: NamedDependency[SoftresService],
        web_settings: NamedDependency[WebSettings],
    ) -> None:
        _require_site_guild(guild_id, web_settings)
        await softres_service.ack_discord_request(code, data)

    @get(
        "/discord-groups/{channel_id:int}",
        operation_id="GetSoftresDiscordGroup",
        summary="Get a PUG group's listen-in speaker list",
        description=(
            "Returns the sheet-opened PUG group's code, title, sheet link and speaker Discord ids for listen-in "
            "mode: the sheet's creator and Discord group requester, entries saved by a signed-in Discord member, "
            "and members whose linked character matches an entry's character, case-insensitively. 404 when no "
            "sheet's Discord channel is channel_id, or guild_id is not the SideQuest server."
        ),
        response_description="The group's listen-in speaker list.",
        responses={404: _NOT_SITE_GUILD_OR_CHANNEL},
    )
    async def get_discord_group(
        self,
        guild_id: GuildIdPath,
        channel_id: Annotated[int, Parameter(description="The group's voice channel ID, as a snowflake.")],
        softres_service: NamedDependency[SoftresService],
        web_settings: NamedDependency[WebSettings],
    ) -> SoftresDiscordGroup:
        _require_site_guild(guild_id, web_settings)
        return await softres_service.get_discord_group(channel_id, base_url=web_settings.BASE_URL)

    @post(
        "/sheets",
        operation_id="CreateSoftresSheetFromDiscord",
        status_code=201,
        summary="Start a soft-reserves sheet from an open PUG group",
        description=(
            "Creates a sheet for an already-open Discord PUG raid group, linked ready (status, invite, channel, "
            "session) exactly as if the site had requested it and the bot had acked it. Creates the creator's "
            "Member row if they have none yet. 403 if the creator is not a guild member. 409 `already_linked` "
            "(with the existing sheet's code in `extra.code`) if the group's channel already has a non-ended "
            "linked sheet. Returns 404 for any guild_id other than the SideQuest server."
        ),
        response_description="The new sheet's code and link.",
        responses={403: NOT_A_MEMBER, 404: _NOT_SITE_GUILD, 409: _ALREADY_LINKED},
    )
    async def create_sheet_from_discord(
        self,
        guild_id: GuildIdPath,
        data: JSONBody[SoftresSheetFromDiscord],
        softres_service: NamedDependency[SoftresService],
        members_service: NamedDependency[MembersService],
        web_settings: NamedDependency[WebSettings],
    ) -> SoftresDiscordSheetCreated:
        _require_site_guild(guild_id, web_settings)
        creator = await members_service.get_or_create_from_bot(int(data.creator_discord_id))
        if not creator.is_guild_member:
            msg = "This Discord user is not a guild member."
            raise PermissionDeniedException(msg)
        return await softres_service.create_sheet_from_discord(data, creator=creator, base_url=web_settings.BASE_URL)
