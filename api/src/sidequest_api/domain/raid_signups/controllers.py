"""Raid signup and Discord server routes: the site's, and the bot's."""

from typing import Annotated
from uuid import UUID

from litestar import Controller, delete, get, patch, post, put
from litestar.di import NamedDependency, Provide
from litestar.exceptions import NotFoundException, PermissionDeniedException
from litestar.openapi.datastructures import ResponseSpec
from litestar.params import JSONBody, Parameter
from litestar.status_codes import HTTP_200_OK, HTTP_204_NO_CONTENT

from sidequest_api.domain.pulls.dependencies import provide_pulls_service
from sidequest_api.domain.pulls.services import PullsService
from sidequest_api.domain.raid_signups.dependencies import (
    provide_discord_servers_service,
    provide_raid_signups_service,
)
from sidequest_api.domain.raid_signups.services import DiscordServersService, RaidSignupsService, invite_url
from sidequest_api.domain.softres.dependencies import provide_softres_service
from sidequest_api.domain.softres.services import SoftresService
from sidequest_api.lib.member_auth import provide_optional_member
from sidequest_api.lib.openapi import NOT_SIGNED_IN, SECURITY_SESSION, GuildIdPath
from sidequest_common.models import Member
from sidequest_common.schemas import (
    DiscordServerList,
    DiscordServerReport,
    DiscordServerSettings,
    DiscordServerSettingsUpdate,
    DiscordServerView,
    RaidSignupAnswer,
    RaidSignupAnswered,
    RaidSignupAssistantAdd,
    RaidSignupAssistants,
    RaidSignupCreate,
    RaidSignupMove,
    RaidSignupPing,
    RaidSignupPost,
    RaidSignupPosted,
    RaidSignupPullPost,
    RaidSignupUpdate,
    RaidSignupView,
    ServerRaids,
)
from sidequest_common.settings import WebSettings

_ServerIdPath = Annotated[int, Parameter(description="The Discord server's ID.")]
_SignupIdPath = Annotated[UUID, Parameter(description="The signup's ID.")]
_PersonIdPath = Annotated[UUID, Parameter(description="The person's answer on the signup.")]
_DiscordIdPath = Annotated[int, Parameter(description="The person's Discord user ID.")]
_NO_SERVER = ResponseSpec(None, description="The bot isn't in that server.")
_NO_RAIDS_PAGE = ResponseSpec(None, description="Unknown page ID, or the server turned its page off.")
_NOT_A_MANAGER = ResponseSpec(None, description="You don't have Manage Server in that server.")
_NOT_AN_ORGANIZER = ResponseSpec(None, description="You may not post signups there, or you don't run that sheet.")
_NO_SIGNUP = ResponseSpec(None, description="Unknown signup ID.")
_NOT_A_HELPER = ResponseSpec(None, description="You don't lead or assist this raid, or manage its server.")
_NOT_THE_LEADER = ResponseSpec(None, description="You are neither the raid leader nor a manager of that server.")
_CANT_MOVE = ResponseSpec(None, description="The raid is cancelled or over, or the person said they can't come.")
_NO_PERSON = ResponseSpec(None, description="Unknown signup, or the person is no longer on it.")
_NOT_OPEN = ResponseSpec(None, description="The raid is cancelled, closed, over or full. `detail` says which.")


def _require_site_guild(guild_id: int, web_settings: WebSettings) -> None:
    if guild_id != web_settings.GUILD_ID:
        msg = f"No guild {guild_id}"
        raise NotFoundException(msg)


class DiscordServersController(Controller):
    """``/api/servers``: the signed-in person's servers with the bot."""

    path = "/api/servers"
    tags = ["Discord servers"]
    security = SECURITY_SESSION
    dependencies = {"servers_service": Provide(provide_discord_servers_service)}

    @get(
        "/",
        operation_id="ListMyDiscordServers",
        summary="List your servers with the bot",
        description=(
            "The Discord servers with the bot where you have Manage Server or an organizer role, and the link that "
            "adds the bot to another one. You don't need to be a guild member."
        ),
        response_description="Your servers.",
        responses={401: NOT_SIGNED_IN},
    )
    async def list_servers(
        self,
        servers_service: NamedDependency[DiscordServersService],
        authenticated_member: NamedDependency[Member],
        web_settings: NamedDependency[WebSettings],
    ) -> DiscordServerList:
        return DiscordServerList(
            invite_url=invite_url(web_settings.DISCORD_CLIENT_ID),
            servers=await servers_service.for_member(authenticated_member),
        )

    @patch(
        "/{server_id:int}",
        operation_id="UpdateDiscordServerSettings",
        summary="Change a server's settings",
        description="Changes only the fields present in the body. Needs Manage Server in that Discord server.",
        response_description="The server with its new settings.",
        responses={401: NOT_SIGNED_IN, 403: _NOT_A_MANAGER, 404: _NO_SERVER},
    )
    async def update_server(
        self,
        server_id: _ServerIdPath,
        data: JSONBody[DiscordServerSettingsUpdate],
        servers_service: NamedDependency[DiscordServersService],
        authenticated_member: NamedDependency[Member],
    ) -> DiscordServerView:
        return await servers_service.update_settings(server_id, authenticated_member, data)


class RaidSignupsController(Controller):
    """``/api/raid-signups``."""

    path = "/api/raid-signups"
    tags = ["Raid signups"]
    dependencies = {
        "signups_service": Provide(provide_raid_signups_service),
        "servers_service": Provide(provide_discord_servers_service),
        "softres_service": Provide(provide_softres_service),
        "optional_member": Provide(provide_optional_member),
    }

    @get(
        "/",
        operation_id="ListSheetRaidSignups",
        summary="List a soft reserve sheet's signups",
        description="The Discord signups linked to a sheet, soonest first. Empty for an unknown sheet.",
        response_description="The sheet's signups.",
    )
    async def list_for_sheet(
        self,
        sheet: Annotated[str, Parameter(description="The sheet's public code.", min_length=8, max_length=8)],
        signups_service: NamedDependency[RaidSignupsService],
        optional_member: NamedDependency[Member | None],
        web_settings: NamedDependency[WebSettings],
    ) -> list[RaidSignupView]:
        return await signups_service.for_sheet(sheet, optional_member, base_url=web_settings.BASE_URL)

    @get(
        "/mine",
        operation_id="ListMyRaidSignups",
        security=SECURITY_SESSION,
        summary="List the signups you run",
        description="Signups you made or assist with, soonest first. A raid drops off a day after its start.",
        response_description="Your signups.",
        responses={401: NOT_SIGNED_IN},
    )
    async def list_mine(
        self,
        signups_service: NamedDependency[RaidSignupsService],
        authenticated_member: NamedDependency[Member],
        web_settings: NamedDependency[WebSettings],
    ) -> list[RaidSignupView]:
        return await signups_service.for_member(authenticated_member, base_url=web_settings.BASE_URL)

    @get(
        "/servers/{page_id:uuid}",
        operation_id="ListServerRaids",
        summary="List a server's upcoming raids",
        description=(
            "Every raid posted in one Discord server that isn't over, with how many seats are taken. Anyone with the "
            "page's link may read it, unless the server's admins turned it off. `raids_page_id` on a signup or a "
            "server holds the ID."
        ),
        response_description="The server's raids.",
        responses={404: _NO_RAIDS_PAGE},
    )
    async def list_for_server(
        self,
        page_id: Annotated[UUID, Parameter(description="The page's ID, which isn't the Discord server's.")],
        signups_service: NamedDependency[RaidSignupsService],
        servers_service: NamedDependency[DiscordServersService],
    ) -> ServerRaids:
        server = await servers_service.with_raids_page(page_id)
        return ServerRaids(server_name=server.name, raids=await signups_service.for_server(server))

    @get(
        "/{signup_id:uuid}",
        operation_id="GetRaidSignup",
        summary="Get a signup",
        description="The signup and everyone's answers. Anyone with its link may read it.",
        response_description="The signup.",
        responses={404: _NO_SIGNUP},
    )
    async def get_signup(
        self,
        signup_id: _SignupIdPath,
        signups_service: NamedDependency[RaidSignupsService],
        optional_member: NamedDependency[Member | None],
        web_settings: NamedDependency[WebSettings],
    ) -> RaidSignupView:
        signup = await signups_service.find(signup_id)
        return await signups_service.view(signup, optional_member, base_url=web_settings.BASE_URL)

    @post(
        "/",
        operation_id="CreateRaidSignup",
        security=SECURITY_SESSION,
        summary="Post a signup in a Discord server",
        description=(
            "Queues a signup; the bot posts it within a few seconds. Needs Manage Server or an organizer role in that "
            "server, and for soft reserve loot, a sheet you run."
        ),
        response_description="The new signup.",
        responses={401: NOT_SIGNED_IN, 403: _NOT_AN_ORGANIZER, 404: _NO_SERVER},
    )
    async def create_signup(
        self,
        *,
        data: JSONBody[RaidSignupCreate],
        signups_service: NamedDependency[RaidSignupsService],
        servers_service: NamedDependency[DiscordServersService],
        softres_service: NamedDependency[SoftresService],
        authenticated_member: NamedDependency[Member],
        web_settings: NamedDependency[WebSettings],
    ) -> RaidSignupView:
        server = await servers_service.present(int(data.server_id))
        if not servers_service.may_post(server, authenticated_member.discord_id):
            msg = "You can't post signups in that server"
            raise PermissionDeniedException(msg)
        sheet = None
        if data.softres_code is not None:
            sheet = await softres_service.get_sheet(data.softres_code)
            if not await softres_service.can_manage(sheet, authenticated_member, web_settings.OFFICER_ROLE_IDS):
                msg = "You don't run that sheet"
                raise PermissionDeniedException(msg)
        signup = await signups_service.create_signup(authenticated_member, server, data, sheet)
        return await signups_service.view(signup, authenticated_member, base_url=web_settings.BASE_URL)

    @patch(
        "/{signup_id:uuid}",
        operation_id="UpdateRaidSignup",
        security=SECURITY_SESSION,
        summary="Change a signup",
        description="Changes only the fields present; the bot edits its post. For the raid leader and server managers.",
        response_description="The changed signup.",
        responses={
            401: NOT_SIGNED_IN,
            403: _NOT_THE_LEADER,
            404: _NO_SIGNUP,
            409: ResponseSpec(None, description="The raid was cancelled."),
        },
    )
    async def update_signup(
        self,
        signup_id: _SignupIdPath,
        data: JSONBody[RaidSignupUpdate],
        signups_service: NamedDependency[RaidSignupsService],
        authenticated_member: NamedDependency[Member],
        web_settings: NamedDependency[WebSettings],
    ) -> RaidSignupView:
        signup = await signups_service.change(signup_id, authenticated_member.discord_id, data)
        return await signups_service.view(signup, authenticated_member, base_url=web_settings.BASE_URL)

    @patch(
        "/{signup_id:uuid}/people/{person_id:uuid}",
        operation_id="MoveRaidSignupPerson",
        security=SECURITY_SESSION,
        summary="Move someone on or off the bench",
        description=(
            "Gives one person a seat in a role, even past the limits, or benches them. The bot pings them. For the "
            "raid leader, assistants and server managers."
        ),
        response_description="The changed signup.",
        responses={401: NOT_SIGNED_IN, 403: _NOT_A_HELPER, 404: _NO_PERSON, 409: _CANT_MOVE},
    )
    async def move_person(
        self,
        *,
        signup_id: _SignupIdPath,
        person_id: _PersonIdPath,
        data: JSONBody[RaidSignupMove],
        signups_service: NamedDependency[RaidSignupsService],
        authenticated_member: NamedDependency[Member],
        web_settings: NamedDependency[WebSettings],
    ) -> RaidSignupView:
        signup = await signups_service.move(signup_id, person_id, authenticated_member.discord_id, data)
        return await signups_service.view(signup, authenticated_member, base_url=web_settings.BASE_URL)

    @post(
        "/{signup_id:uuid}/assistants",
        operation_id="AddRaidSignupAssistant",
        security=SECURITY_SESSION,
        status_code=HTTP_200_OK,
        summary="Make someone an assistant",
        description=(
            "Lets someone who answered the signup move people, close signups and ping everyone. For the raid leader "
            "and server managers."
        ),
        response_description="The changed signup.",
        responses={
            401: NOT_SIGNED_IN,
            403: _NOT_THE_LEADER,
            404: _NO_PERSON,
            409: ResponseSpec(None, description="It has as many assistants as it can."),
        },
    )
    async def add_assistant(
        self,
        *,
        signup_id: _SignupIdPath,
        data: JSONBody[RaidSignupAssistantAdd],
        signups_service: NamedDependency[RaidSignupsService],
        authenticated_member: NamedDependency[Member],
        web_settings: NamedDependency[WebSettings],
    ) -> RaidSignupView:
        signup = await signups_service.add_assistant(signup_id, data.person_id, authenticated_member.discord_id)
        return await signups_service.view(signup, authenticated_member, base_url=web_settings.BASE_URL)

    @delete(
        "/{signup_id:uuid}/assistants/{assistant_id:uuid}",
        operation_id="RemoveRaidSignupAssistant",
        security=SECURITY_SESSION,
        status_code=HTTP_200_OK,
        summary="Remove an assistant",
        description="For the raid leader and server managers.",
        response_description="The changed signup.",
        responses={401: NOT_SIGNED_IN, 403: _NOT_THE_LEADER, 404: _NO_SIGNUP},
    )
    async def remove_assistant(
        self,
        *,
        signup_id: _SignupIdPath,
        assistant_id: Annotated[UUID, Parameter(description="The assistant's ID on this signup.")],
        signups_service: NamedDependency[RaidSignupsService],
        authenticated_member: NamedDependency[Member],
        web_settings: NamedDependency[WebSettings],
    ) -> RaidSignupView:
        signup = await signups_service.remove_assistant(signup_id, assistant_id, authenticated_member.discord_id)
        return await signups_service.view(signup, authenticated_member, base_url=web_settings.BASE_URL)


class DiscordServerBotController(Controller):
    """``/api/guilds/{guild_id}/server``: what the bot sees in any server it's in."""

    path = "/server"
    tags = ["Raid signups bot"]
    dependencies = {"servers_service": Provide(provide_discord_servers_service)}

    @put(
        "/",
        operation_id="ReportDiscordServer",
        summary="Report a server the bot is in",
        description="Saves the server's channels, roles and managers. Works for every server, not only SideQuest's.",
        response_description="The server's settings.",
    )
    async def report_server(
        self,
        guild_id: GuildIdPath,
        data: JSONBody[DiscordServerReport],
        servers_service: NamedDependency[DiscordServersService],
    ) -> DiscordServerSettings:
        return await servers_service.report(guild_id, data)


class RaidSignupsBotController(Controller):
    """``/api/guilds/{guild_id}/raid-signups``: the bot's side of every server's signups, under the site's guild."""

    path = "/raid-signups"
    tags = ["Raid signups bot"]
    dependencies = {
        "signups_service": Provide(provide_raid_signups_service),
        "pulls_service": Provide(provide_pulls_service),
        "softres_service": Provide(provide_softres_service),
    }

    @get(
        "/pending",
        operation_id="ListPendingRaidSignups",
        summary="List signups to post or edit",
        description="Signups in any server whose Discord message is missing or out of date. Max 20.",
        response_description="The signups to post.",
    )
    async def list_pending(
        self,
        guild_id: GuildIdPath,
        signups_service: NamedDependency[RaidSignupsService],
        web_settings: NamedDependency[WebSettings],
    ) -> list[RaidSignupPost]:
        _require_site_guild(guild_id, web_settings)
        return await signups_service.to_post(base_url=web_settings.BASE_URL)

    @post(
        "/due",
        operation_id="TakeDueRaidSignupPings",
        status_code=HTTP_200_OK,
        summary="Take the pings that are due",
        description=(
            "Reminders for raids about to start, and people who were moved off the bench. Each is handed over once. "
            "Also makes the next signup of every repeating raid that has ended."
        ),
        response_description="Who to ping, and about which signup.",
    )
    async def take_due(
        self,
        guild_id: GuildIdPath,
        signups_service: NamedDependency[RaidSignupsService],
        softres_service: NamedDependency[SoftresService],
        web_settings: NamedDependency[WebSettings],
    ) -> list[RaidSignupPing]:
        _require_site_guild(guild_id, web_settings)
        return await signups_service.due(softres_service, base_url=web_settings.BASE_URL)

    @get(
        "/{signup_id:uuid}",
        operation_id="GetRaidSignupForBot",
        summary="Get a signup for the bot",
        description="The signup with its leader's and raiders' Discord IDs.",
        response_description="The signup.",
        responses={404: _NO_SIGNUP},
    )
    async def get_for_bot(
        self,
        guild_id: GuildIdPath,
        signup_id: _SignupIdPath,
        signups_service: NamedDependency[RaidSignupsService],
        web_settings: NamedDependency[WebSettings],
    ) -> RaidSignupPost:
        _require_site_guild(guild_id, web_settings)
        return await signups_service.post(await signups_service.find(signup_id), base_url=web_settings.BASE_URL)

    @post(
        "/{signup_id:uuid}/posted",
        operation_id="SetRaidSignupPosted",
        status_code=HTTP_204_NO_CONTENT,
        summary="Record a signup's Discord message",
        description="Says which version the message shows, or why it couldn't be posted.",
        response_description="Recorded.",
        responses={404: _NO_SIGNUP},
    )
    async def set_posted(
        self,
        guild_id: GuildIdPath,
        signup_id: _SignupIdPath,
        data: JSONBody[RaidSignupPosted],
        signups_service: NamedDependency[RaidSignupsService],
        web_settings: NamedDependency[WebSettings],
    ) -> None:
        _require_site_guild(guild_id, web_settings)
        await signups_service.posted(signup_id, data)

    @put(
        "/{signup_id:uuid}/answers/{discord_id:int}",
        operation_id="PutRaidSignupAnswer",
        summary="Record someone's answer",
        description=(
            "Creates or replaces one person's answer. Without a class it reuses the one they last picked for that "
            "role. When every seat is taken they go on the bench until one frees up."
        ),
        response_description="The signup with their answer, and what became of it.",
        responses={404: _NO_SIGNUP, 409: _NOT_OPEN},
    )
    async def put_answer(
        self,
        *,
        guild_id: GuildIdPath,
        signup_id: _SignupIdPath,
        discord_id: _DiscordIdPath,
        data: JSONBody[RaidSignupAnswer],
        signups_service: NamedDependency[RaidSignupsService],
        web_settings: NamedDependency[WebSettings],
    ) -> RaidSignupAnswered:
        _require_site_guild(guild_id, web_settings)
        return await signups_service.answer(signup_id, discord_id, data, base_url=web_settings.BASE_URL)

    @delete(
        "/{signup_id:uuid}/answers/{discord_id:int}",
        operation_id="DeleteRaidSignupAnswer",
        status_code=HTTP_200_OK,
        summary="Remove someone's answer",
        description="Takes the person off the signup. Their seat goes to whoever is waiting for one.",
        response_description="The signup without them.",
        responses={404: _NO_SIGNUP, 409: _NOT_OPEN},
    )
    async def delete_answer(
        self,
        guild_id: GuildIdPath,
        signup_id: _SignupIdPath,
        discord_id: _DiscordIdPath,
        signups_service: NamedDependency[RaidSignupsService],
        web_settings: NamedDependency[WebSettings],
    ) -> RaidSignupPost:
        _require_site_guild(guild_id, web_settings)
        return await signups_service.withdraw(signup_id, discord_id, base_url=web_settings.BASE_URL)

    @patch(
        "/{signup_id:uuid}/as/{discord_id:int}",
        operation_id="UpdateRaidSignupByDiscord",
        summary="Change a signup from Discord",
        description="Changes a signup for the Discord user who asked: its leader, or a manager of its server.",
        response_description="The changed signup.",
        responses={
            403: _NOT_THE_LEADER,
            404: _NO_SIGNUP,
            409: ResponseSpec(None, description="The raid was cancelled."),
        },
    )
    async def update_as(
        self,
        *,
        guild_id: GuildIdPath,
        signup_id: _SignupIdPath,
        discord_id: _DiscordIdPath,
        data: JSONBody[RaidSignupUpdate],
        signups_service: NamedDependency[RaidSignupsService],
        web_settings: NamedDependency[WebSettings],
    ) -> RaidSignupPost:
        _require_site_guild(guild_id, web_settings)
        signup = await signups_service.change(signup_id, discord_id, data)
        return await signups_service.post(signup, base_url=web_settings.BASE_URL)

    @patch(
        "/{signup_id:uuid}/people/{person_id:uuid}/as/{discord_id:int}",
        operation_id="MoveRaidSignupPersonByDiscord",
        summary="Move someone from Discord",
        description="Moves a person for a Discord user who leads or assists the raid, or manages its server.",
        response_description="The changed signup.",
        responses={403: _NOT_A_HELPER, 404: _NO_PERSON, 409: _CANT_MOVE},
    )
    async def move_as(
        self,
        *,
        guild_id: GuildIdPath,
        signup_id: _SignupIdPath,
        person_id: _PersonIdPath,
        discord_id: _DiscordIdPath,
        data: JSONBody[RaidSignupMove],
        signups_service: NamedDependency[RaidSignupsService],
        web_settings: NamedDependency[WebSettings],
    ) -> RaidSignupPost:
        _require_site_guild(guild_id, web_settings)
        signup = await signups_service.move(signup_id, person_id, discord_id, data)
        return await signups_service.post(signup, base_url=web_settings.BASE_URL)

    @put(
        "/{signup_id:uuid}/assistants/as/{discord_id:int}",
        operation_id="SetRaidSignupAssistantsByDiscord",
        summary="Choose assistants from Discord",
        description="Makes exactly these people the assistants, for the signup's leader or a manager of its server.",
        response_description="The changed signup.",
        responses={403: _NOT_THE_LEADER, 404: _NO_SIGNUP},
    )
    async def set_assistants_as(
        self,
        *,
        guild_id: GuildIdPath,
        signup_id: _SignupIdPath,
        discord_id: _DiscordIdPath,
        data: JSONBody[RaidSignupAssistants],
        signups_service: NamedDependency[RaidSignupsService],
        web_settings: NamedDependency[WebSettings],
    ) -> RaidSignupPost:
        _require_site_guild(guild_id, web_settings)
        people = {int(person.id): person.name for person in data.people}
        signup = await signups_service.choose_assistants(signup_id, discord_id, people)
        return await signups_service.post(signup, base_url=web_settings.BASE_URL)

    @get(
        "/pulls",
        operation_id="ListRaidSignupPulls",
        summary="List pull reviews to post in other servers",
        description="Finished reviews of raids whose signup, or server, asks for them. Max 5, oldest first.",
        response_description="The reviews to post.",
    )
    async def list_pulls(
        self,
        guild_id: GuildIdPath,
        signups_service: NamedDependency[RaidSignupsService],
        pulls_service: NamedDependency[PullsService],
        web_settings: NamedDependency[WebSettings],
    ) -> list[RaidSignupPullPost]:
        _require_site_guild(guild_id, web_settings)
        return await signups_service.pulls_to_post(
            pulls_service, site_guild_id=web_settings.GUILD_ID, base_url=web_settings.BASE_URL
        )

    @post(
        "/{signup_id:uuid}/pulls/{public_id:str}",
        operation_id="SetRaidSignupPullPosted",
        status_code=HTTP_204_NO_CONTENT,
        summary="Record a posted pull review",
        description="The review won't be offered for this signup again, whether or not Discord took it.",
        response_description="Recorded.",
        responses={404: ResponseSpec(None, description="Unknown signup or pull.")},
    )
    async def set_pull_posted(
        self,
        guild_id: GuildIdPath,
        signup_id: _SignupIdPath,
        public_id: Annotated[str, Parameter(description="The pull's public ID.")],
        signups_service: NamedDependency[RaidSignupsService],
        web_settings: NamedDependency[WebSettings],
    ) -> None:
        _require_site_guild(guild_id, web_settings)
        await signups_service.pull_posted(signup_id, public_id)
