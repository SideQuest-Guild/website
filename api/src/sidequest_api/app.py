"""Litestar application factory: the one backend for the Discord bot, the website, and addons."""

from typing import TYPE_CHECKING

from litestar import Litestar, Router, asgi
from litestar.datastructures import State
from litestar.di import Provide
from litestar.openapi import OpenAPIConfig
from litestar.openapi.plugins import ScalarRenderPlugin
from litestar.openapi.spec import Components
from litestar.plugins.pydantic import PydanticPlugin

from sidequest_common.settings import APISettings, DatabaseSettings, WebSettings, WowSimsSettings

if TYPE_CHECKING:
    from pathlib import Path

    import httpx


def create_app(
    db_settings: DatabaseSettings | None = None,
    api_settings: APISettings | None = None,
    web_settings: WebSettings | None = None,
    wowsims_settings: WowSimsSettings | None = None,
    *,
    website_dist: Path | None = None,
    discord_transport: httpx.BaseTransport | None = None,
    battlenet_transport: httpx.BaseTransport | None = None,
    game_data_transport: httpx.AsyncBaseTransport | None = None,
    wowhead_transport: httpx.AsyncBaseTransport | None = None,
    warcraftlogs_transport: httpx.AsyncBaseTransport | None = None,
    private_apps_github_transport: httpx.AsyncBaseTransport | None = None,
) -> Litestar:
    """Build the app. Settings default to the environment; tests pass their own. Schema comes from migrations.

    Routes: ``/api/guilds/{guild_id}/...`` (bot, requires ``X-API-Key``), ``/health``, ``/schema`` (OpenAPI docs),
    ``/auth`` (Discord sign-in, Battle.net linking), ``/api/me``, ``/api/members``, ``/api/events``, ``/api/addons``
    (member hub), and the website at ``/`` (``website_dist`` defaults to the repo's ``website/dist``).
    ``discord_transport``/``battlenet_transport``/``game_data_transport``/``wowhead_transport``/
    ``warcraftlogs_transport`` let tests mock the Discord API, Battle.net sign-in, Battle.net game data, Wowhead and
    Warcraft Logs.
    """
    from advanced_alchemy.extensions.litestar import SQLAlchemyPlugin
    from pydantic import ValidationError

    from sidequest_api.domain import GUILD_API_PATH, guild_controllers, public_routes
    from sidequest_api.domain.mcp.server import MCP_MOUNT_PATH, build_mcp_mount
    from sidequest_api.domain.private_apps.dependencies import GITHUB_TRANSPORT_STATE_KEY
    from sidequest_api.domain.sims.runner import sim_runner_lifespan
    from sidequest_api.lib.auth import API_KEY_HEADER, api_key_guard
    from sidequest_api.lib.battlenet import BATTLENET_TRANSPORT_STATE_KEY
    from sidequest_api.lib.db import build_alchemy_config
    from sidequest_api.lib.discord import DISCORD_TRANSPORT_STATE_KEY
    from sidequest_api.lib.game_data import game_data_lifespan
    from sidequest_api.lib.logging import install_calendar_log_redaction
    from sidequest_api.lib.member_auth import (
        build_session_config,
        create_current_gm_provider,
        create_current_officer_provider,
        create_full_access_provider,
        create_member_or_bot_provider,
        provide_authenticated_member,
        provide_current_member,
        provide_member_or_sync_token,
    )
    from sidequest_api.lib.openapi import (
        SECURITY_API_KEY,
        SECURITY_SCHEMES,
        TAGS,
        OpenAPIExtensionsMiddleware,
    )
    from sidequest_api.lib.warcraftlogs import warcraftlogs_lifespan
    from sidequest_api.lib.website import (
        DEFAULT_WEBSITE_DIST,
        is_vite_dev_mode,
        prevent_private_download_caching,
        website_routes,
        website_vite_plugin,
    )
    from sidequest_api.lib.wowhead import wowhead_lifespan
    from sidequest_api.lib.wowsims import wowsims_dir as resolve_wowsims_dir
    from sidequest_common.settings import DiscordSettings

    install_calendar_log_redaction()
    db_settings = db_settings or DatabaseSettings()
    api_settings = api_settings or APISettings()
    web_settings = web_settings or WebSettings()
    wowsims_settings = wowsims_settings or WowSimsSettings()
    wowsims_dir = resolve_wowsims_dir(wowsims_settings)
    db_dialect = "sqlite" if db_settings.URL.startswith("sqlite") else "postgresql"
    try:
        bot_token = DiscordSettings().TOKEN.get_secret_value()
    except ValidationError:  # DISCORD_TOKEN unset: the MCP Discord tools say so instead of the app failing to boot
        bot_token = None
    alchemy_config = build_alchemy_config(db_settings)
    mcp_handler, mcp_lifespan = build_mcp_mount(
        web_settings=web_settings,
        session_maker=alchemy_config.create_session_maker(),
        bot_token=bot_token,
        guild_id=web_settings.GUILD_ID,
        discord_transport=discord_transport,
    )
    mcp_mount = asgi(MCP_MOUNT_PATH, is_mount=True, copy_scope=True)(mcp_handler)
    guild_api = Router(
        path=GUILD_API_PATH,
        route_handlers=guild_controllers,
        guards=[api_key_guard(api_settings.KEY.get_secret_value())],
        security=SECURITY_API_KEY,
    )
    website_dev = is_vite_dev_mode()
    website_handlers = [] if website_dev else website_routes(website_dist or DEFAULT_WEBSITE_DIST)
    website_plugins = [website_vite_plugin()] if website_dev else []
    return Litestar(
        route_handlers=[guild_api, mcp_mount, *public_routes, *website_handlers],
        plugins=[
            SQLAlchemyPlugin(config=alchemy_config),
            PydanticPlugin(prefer_alias=True),
            *website_plugins,
        ],
        lifespan=[
            mcp_lifespan,
            game_data_lifespan(web_settings, game_data_transport),
            wowhead_lifespan(wowhead_transport),
            warcraftlogs_lifespan(web_settings, warcraftlogs_transport),
            sim_runner_lifespan(
                alchemy_config.create_session_maker(),
                wowsims_dir=wowsims_dir,
                dialect=db_dialect,
                enabled=wowsims_settings.RUNNER,
            ),
        ],
        middleware=[build_session_config(web_settings).middleware],
        before_send=[prevent_private_download_caching],
        dependencies={
            "web_settings": Provide(lambda: web_settings, sync_to_thread=False),
            "discord_bot_token": Provide(lambda: bot_token, sync_to_thread=False),
            "wowsims_dir": Provide(lambda: wowsims_dir, sync_to_thread=False),
            "authenticated_member": Provide(provide_authenticated_member),
            "current_member": Provide(provide_current_member),
            "member_or_sync_token": Provide(provide_member_or_sync_token),
            "full_access": Provide(create_full_access_provider(api_settings.KEY.get_secret_value())),
            "member_or_bot": Provide(create_member_or_bot_provider(api_settings.KEY.get_secret_value())),
            "current_officer": Provide(create_current_officer_provider(web_settings.OFFICER_ROLE_IDS)),
            "current_gm": Provide(create_current_gm_provider(web_settings.GM_ROLE_IDS)),
        },
        state=State(
            {
                DISCORD_TRANSPORT_STATE_KEY: discord_transport,
                BATTLENET_TRANSPORT_STATE_KEY: battlenet_transport,
                GITHUB_TRANSPORT_STATE_KEY: private_apps_github_transport,
            }
        ),
        openapi_config=OpenAPIConfig(
            title="SideQuest Guild API",
            version="0.1.0",
            description=(
                'The backend for the SideQuest site, the Discord bot "Game Master", and the in-game addon. '
                "Three ways to call it: a session cookie from Discord sign-in (member and officer routes), "
                f"the bot's shared `{API_KEY_HEADER}` header (routes under `/api/guilds/{{guild_id}}`), or a "
                "Bearer token for addon sync and MCP clients. See https://docs.sidequest-guild.com for guides."
            ),
            path="/schema",
            render_plugins=[ScalarRenderPlugin()],
            openapi_router=Router(
                path="/schema",
                route_handlers=[],
                middleware=[OpenAPIExtensionsMiddleware],
                include_in_schema=False,  # a custom router loses Litestar's default of hiding its own routes
            ),
            tags=TAGS,
            components=Components(security_schemes=SECURITY_SCHEMES),
        ),
        debug=api_settings.DEBUG,
    )
