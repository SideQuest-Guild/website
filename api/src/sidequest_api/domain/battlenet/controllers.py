"""Link a signed-in member's Battle.net account: redirect to Blizzard, handle the callback, unlink.

These are browser navigations from ``/account/``, so failures redirect back there with ``?error=<code>``
rather than returning JSON. Linking always attaches to the member signed in with Discord; Battle.net is never a
standalone login.
"""

import secrets
from typing import TYPE_CHECKING, Annotated

import httpx
from litestar import Controller, Request, get, post
from litestar.di import NamedDependency, Provide
from litestar.params import QueryParameter
from litestar.response import Redirect
from wow import AsyncClient

if TYPE_CHECKING:
    from wow.models import AccountCharacter

from sidequest_api.domain.characters.services import CLASS_BY_ID
from sidequest_api.domain.members.dependencies import provide_members_service
from sidequest_api.domain.members.services import MembersService
from sidequest_api.lib.battlenet import (
    ACCOUNT_CHARACTERS_SESSION_KEY,
    SOFTRES_BATTLENET_SESSION_KEY,
    BattleNetOAuthError,
    build_authorize_url,
    exchange_code,
    fetch_account_characters,
    fetch_userinfo,
    provide_battlenet_client,
)
from sidequest_api.lib.game_data import provide_optional_game_data
from sidequest_api.lib.member_auth import provide_optional_member, safe_next_path
from sidequest_api.lib.openapi import NOT_SIGNED_IN, SECURITY_SESSION
from sidequest_common.models import Member
from sidequest_common.settings import WebSettings

ACCOUNT_PATH = "/account/"
SOFTRES_DEFAULT_NEXT = "/softres/"
SOFTRES_MAX_CHARACTERS = 30
_STATE_KEY = "battlenet_state"
_NEXT_KEY = "battlenet_next"
_PURPOSE_KEY = "battlenet_purpose"
_SOFTRES_PURPOSE = "softres"


def _back(error: str) -> Redirect:
    return Redirect(f"{ACCOUNT_PATH}?error={error}")


def _with_bnet_error(next_path: str, code: str) -> Redirect:
    separator = "&" if "?" in next_path else "?"
    return Redirect(f"{next_path}{separator}bnet_error={code}")


def _softres_character(character: AccountCharacter) -> dict[str, str | int | None]:
    wow_class = CLASS_BY_ID.get(character.playable_class.id)
    return {
        "name": character.name,
        "surname": character.surname,
        "wow_class": wow_class.value if wow_class else None,
        "level": character.level,
    }


class BattleNetController(Controller):
    """``/auth/battlenet``: link and unlink a Battle.net account."""

    path = "/auth/battlenet"
    tags = ["Battle.net account"]
    dependencies = {
        "battlenet_client": Provide(provide_battlenet_client),
        "members_service": Provide(provide_members_service),
        "optional_member": Provide(provide_optional_member),
        "optional_game_data": Provide(provide_optional_game_data),
    }

    @get(
        "/link",
        operation_id="BattleNetLink",
        summary="Start a Battle.net link",
        description=(
            "Redirects the browser to Battle.net's authorize screen so the signed-in member can link their "
            "Battle.net account. Redirects back to the account page with an error code if the member is not "
            "signed in with Discord or Battle.net is not configured."
        ),
        response_description="Redirect to Battle.net's authorize screen.",
    )
    async def link(
        self,
        request: Request,
        web_settings: NamedDependency[WebSettings],
        optional_member: NamedDependency[Member | None],
        next_target: Annotated[
            str | None, QueryParameter(name="next", description="Where to send the browser after linking.")
        ] = None,
    ) -> Redirect:
        if optional_member is None:
            return _back("signin_first")
        client_id = web_settings.BATTLENET_CLIENT_ID
        if client_id is None or not web_settings.battlenet_configured:
            return _back("battlenet_not_configured")
        state = secrets.token_urlsafe(32)
        request.session[_STATE_KEY] = state
        request.session[_NEXT_KEY] = safe_next_path(next_target) or ACCOUNT_PATH
        request.session.pop(_PURPOSE_KEY, None)  # an abandoned soft-reserves sign-in must not hijack this link
        redirect_uri = f"{web_settings.BASE_URL}/auth/battlenet/callback"
        return Redirect(build_authorize_url(client_id=client_id, redirect_uri=redirect_uri, state=state))

    @get(
        "/softres",
        operation_id="BattleNetSoftresStart",
        summary="Start a soft-reserves Battle.net sign-in",
        description=(
            "Redirects the browser to Battle.net's authorize screen for the PUG soft-reserves flow: proves "
            "ownership of a BattleTag and its characters, with no Discord sign-in and no member link. Redirects "
            "back to `next` (a safe path, default `/softres/`); a failure appends `?bnet_error=<code>` to it "
            "instead (`&` if `next` already has a query string)."
        ),
        response_description="Redirect to Battle.net's authorize screen.",
    )
    async def softres_start(
        self,
        request: Request,
        web_settings: NamedDependency[WebSettings],
        next_target: Annotated[
            str | None, QueryParameter(name="next", description="Where to send the browser after signing in.")
        ] = None,
    ) -> Redirect:
        next_path = safe_next_path(next_target) or SOFTRES_DEFAULT_NEXT
        client_id = web_settings.BATTLENET_CLIENT_ID
        if client_id is None or not web_settings.battlenet_configured:
            return _with_bnet_error(next_path, "battlenet_not_configured")
        state = secrets.token_urlsafe(32)
        request.session[_STATE_KEY] = state
        request.session[_NEXT_KEY] = next_path
        request.session[_PURPOSE_KEY] = _SOFTRES_PURPOSE
        redirect_uri = f"{web_settings.BASE_URL}/auth/battlenet/callback"
        return Redirect(build_authorize_url(client_id=client_id, redirect_uri=redirect_uri, state=state))

    @get("/callback", operation_id="BattleNetCallback", include_in_schema=False)
    async def callback(
        self,
        *,
        request: Request,
        web_settings: NamedDependency[WebSettings],
        optional_member: NamedDependency[Member | None],
        battlenet_client: NamedDependency[httpx.AsyncClient],
        members_service: NamedDependency[MembersService],
        optional_game_data: NamedDependency[AsyncClient | None],
        code: Annotated[str | None, QueryParameter()] = None,
        oauth_state: Annotated[str | None, QueryParameter(name="state")] = None,
        oauth_error: Annotated[str | None, QueryParameter(name="error")] = None,
    ) -> Redirect:
        expected_state = request.session.pop(_STATE_KEY, None)
        next_path = request.session.pop(_NEXT_KEY, None) or ACCOUNT_PATH
        purpose = request.session.pop(_PURPOSE_KEY, None)
        state_ok = bool(oauth_state and expected_state and secrets.compare_digest(oauth_state, expected_state))
        if purpose == _SOFTRES_PURPOSE:
            return await self._softres_callback(
                request,
                web_settings,
                battlenet_client,
                optional_game_data,
                next_path=next_path if next_path != ACCOUNT_PATH else SOFTRES_DEFAULT_NEXT,
                code=code,
                oauth_error=oauth_error,
                state_ok=state_ok,
            )
        return await self._link_callback(
            request,
            web_settings,
            optional_member,
            battlenet_client,
            members_service,
            optional_game_data=optional_game_data,
            next_path=next_path,
            code=code,
            oauth_error=oauth_error,
            state_ok=state_ok,
        )

    @staticmethod
    async def _link_callback(
        request: Request,
        web_settings: WebSettings,
        optional_member: Member | None,
        battlenet_client: httpx.AsyncClient,
        members_service: MembersService,
        *,
        optional_game_data: AsyncClient | None,
        next_path: str,
        code: str | None,
        oauth_error: str | None,
        state_ok: bool,
    ) -> Redirect:
        """The account-link branch of ``callback``: attaches the Battle.net account to the signed-in member."""
        if not state_ok:
            return _back("state")
        if oauth_error or not code:
            return _back("battlenet_denied")
        if optional_member is None:
            return _back("signin_first")
        client_id, client_secret = web_settings.BATTLENET_CLIENT_ID, web_settings.BATTLENET_CLIENT_SECRET
        if client_id is None or client_secret is None:
            return _back("battlenet_not_configured")
        try:
            token = await exchange_code(
                battlenet_client,
                client_id=client_id,
                client_secret=client_secret.get_secret_value(),
                redirect_uri=f"{web_settings.BASE_URL}/auth/battlenet/callback",
                code=code,
            )
            account_id, battletag = await fetch_userinfo(battlenet_client, token)
            characters = await fetch_account_characters(optional_game_data, token) if optional_game_data else None
            await members_service.link_battlenet(
                optional_member,
                account_id=account_id,
                battletag=battletag,
                character_ids=[c.id for c in characters] if characters is not None else None,
            )
        except BattleNetOAuthError as exc:
            return _back(exc.code)
        # Keep private alts in the encrypted browser session, not the guild's character directory.
        request.session[ACCOUNT_CHARACTERS_SESSION_KEY] = {
            "account_id": account_id,
            "characters": [[c.name, c.surname, c.playable_class.id] for c in characters]
            if characters is not None
            else None,
        }
        return Redirect(next_path)

    @staticmethod
    async def _softres_callback(
        request: Request,
        web_settings: WebSettings,
        battlenet_client: httpx.AsyncClient,
        optional_game_data: AsyncClient | None,
        *,
        next_path: str,
        code: str | None,
        oauth_error: str | None,
        state_ok: bool,
    ) -> Redirect:
        """The PUG soft-reserves branch of ``callback``: no member, no link, just a session Battle.net identity."""
        if not state_ok:
            return _with_bnet_error(next_path, "state")
        if oauth_error or not code:
            return _with_bnet_error(next_path, "battlenet_denied")
        client_id, client_secret = web_settings.BATTLENET_CLIENT_ID, web_settings.BATTLENET_CLIENT_SECRET
        if client_id is None or client_secret is None:
            return _with_bnet_error(next_path, "battlenet_not_configured")
        try:
            token = await exchange_code(
                battlenet_client,
                client_id=client_id,
                client_secret=client_secret.get_secret_value(),
                redirect_uri=f"{web_settings.BASE_URL}/auth/battlenet/callback",
                code=code,
            )
            account_id, battletag = await fetch_userinfo(battlenet_client, token)
            characters = (
                await fetch_account_characters(optional_game_data, token) if optional_game_data is not None else []
            )
        except BattleNetOAuthError as exc:
            return _with_bnet_error(next_path, exc.code)
        request.session[SOFTRES_BATTLENET_SESSION_KEY] = {
            "account_id": account_id,
            "battletag": battletag,
            # The session lives in the cookie: keep the highest-level characters only, raiders first.
            "characters": [
                _softres_character(character)
                for character in sorted(characters or [], key=lambda c: c.level, reverse=True)[:SOFTRES_MAX_CHARACTERS]
            ],
        }
        return Redirect(next_path)

    @post(
        "/unlink",
        operation_id="BattleNetUnlink",
        status_code=204,
        summary="Unlink my Battle.net account",
        description="Removes the signed-in member's Battle.net account link.",
        response_description="The Battle.net link was removed.",
        security=SECURITY_SESSION,
        responses={401: NOT_SIGNED_IN},
    )
    async def unlink(
        self,
        request: Request,
        authenticated_member: NamedDependency[Member],
        members_service: NamedDependency[MembersService],
    ) -> None:
        await members_service.unlink_battlenet(authenticated_member)
        request.session.pop(ACCOUNT_CHARACTERS_SESSION_KEY, None)
