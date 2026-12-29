"""Environment-driven settings shared by the API and the bot.

Each concern has its own env prefix: ``DB_``, ``API_``, ``DISCORD_``, ``WEB_``.
"""

import json
import re
from typing import Annotated, Any

from pydantic import BaseModel, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

_BASE_CONFIG = {"env_file": ".env", "extra": "ignore", "case_sensitive": False}
MIN_SESSION_SECRET_LENGTH = 32
_PRIVATE_APP_SLUG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
_PRIVATE_APP_REPO_RE = re.compile(r"^[\w.-]+/[\w.-]+$")
_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")


class PrivateAppConfig(BaseModel):
    """One entry of ``WEB_PRIVATE_APPS``: a private app's distribution settings.

    Names, repos, roles and keys live only here (env/DB), never in public code. ``role_ids`` are Discord role id
    snowflakes (as strings); a caller "has access" when their synced Discord roles intersect this list.
    ``publisher_key_sha256`` is compared, constant-time, against ``sha256(X-Publisher-Key)`` to authenticate
    the app's owner-side tooling.
    """

    slug: str
    name: str
    summary: str
    repo: str
    role_ids: list[str]
    publisher_key_sha256: str
    terminal: bool = False
    """Marks this as the one app the trading terminal (``/api/terminal``) reads; at most one app may set this."""

    @field_validator("slug")
    @classmethod
    def _validate_slug(cls, value: str) -> str:
        if not _PRIVATE_APP_SLUG_RE.fullmatch(value):
            msg = "slug must match ^[a-z0-9]+(-[a-z0-9]+)*$"
            raise ValueError(msg)
        return value

    @field_validator("repo")
    @classmethod
    def _validate_repo(cls, value: str) -> str:
        if not _PRIVATE_APP_REPO_RE.fullmatch(value):
            msg = "repo must be `owner/name`"
            raise ValueError(msg)
        return value

    @field_validator("publisher_key_sha256")
    @classmethod
    def _validate_publisher_key_sha256(cls, value: str) -> str:
        lowered = value.lower()
        if not _SHA256_HEX_RE.fullmatch(lowered):
            msg = "publisher_key_sha256 must be 64 lowercase hex characters"
            raise ValueError(msg)
        return lowered

    @field_validator("role_ids")
    @classmethod
    def _validate_role_ids(cls, value: list[str]) -> list[str]:
        if not value:
            msg = "role_ids must not be empty"
            raise ValueError(msg)
        if not all(role_id.isdigit() for role_id in value):
            msg = "role_ids must be Discord snowflake strings"
            raise ValueError(msg)
        return value


class DatabaseSettings(BaseSettings):
    """Database connection settings (``DB_*``)."""

    model_config = SettingsConfigDict(env_prefix="DB_", **_BASE_CONFIG)

    URL: str = "postgresql+asyncpg://sidequest:sidequest@localhost:55432/sidequest"
    ECHO: bool = False
    POOL_DISABLE: bool = False


class APISettings(BaseSettings):
    """API settings (``API_*``).

    ``KEY`` is the shared secret the bot sends as ``X-API-Key``; both services must agree on it.
    ``URL`` is where the bot reaches the API.
    """

    model_config = SettingsConfigDict(env_prefix="API_", **_BASE_CONFIG)

    KEY: SecretStr
    URL: str = "http://localhost:8000"
    HOST: str = "127.0.0.1"
    PORT: int = 8000
    DEBUG: bool = False


class WowSimsSettings(BaseSettings):
    """wowsims/forever CLI location (``WOWSIMS_*``).

    ``DIR`` holds ``bin/wowsimcli``, ``sim/siml/names.json``, ``assets/database/db.json`` and ``ui/specs/**``, the
    same layout the Dockerfile's Go build stage produces under ``/opt/wowsims`` and ``~/.cache/wowsims-forever``
    has locally after the wow-forever-sim skill's ``setup`` command. ``RUNNER`` starts the background loop that runs
    queued sims in this process (it also needs the binary to exist); tests that only queue jobs turn it off.
    """

    model_config = SettingsConfigDict(env_prefix="WOWSIMS_", **_BASE_CONFIG)

    DIR: str = "/opt/wowsims"
    RUNNER: bool = True


class DiscordSettings(BaseSettings):
    """Discord bot settings (``DISCORD_*``).

    ``GUILD_ID`` is optional; when set, slash commands sync to that guild instantly instead of globally.
    """

    model_config = SettingsConfigDict(env_prefix="DISCORD_", **_BASE_CONFIG)

    TOKEN: SecretStr
    GUILD_ID: int | None = None

    @field_validator("TOKEN")
    @classmethod
    def _token_must_not_be_empty(cls, value: SecretStr) -> SecretStr:
        """Reject an empty token, such as a blank ``DISCORD_TOKEN=`` line in ``.env``, as if it were unset."""
        if not value.get_secret_value():
            msg = "DISCORD_TOKEN must not be empty"
            raise ValueError(msg)
        return value


class WebSettings(BaseSettings):
    """Member hub / website settings (``WEB_*``).

    Discord OAuth2 login (scopes ``identify guilds.members.read``) for guild members, guild events, and addons.
    ``DISCORD_CLIENT_ID``/``DISCORD_CLIENT_SECRET`` are the OAuth *application* credentials (separate from the
    bot's ``DISCORD_TOKEN``); when either is unset the app still boots, but ``/auth/discord/login`` returns 503.
    ``BATTLENET_CLIENT_ID``/``BATTLENET_CLIENT_SECRET`` (a develop.battle.net API client) let signed-in members link
    their Battle.net account; when unset, linking redirects back to the account page with an explanation.
    ``BATTLENET_STATIC_VERSION`` pins Battle.net's static game data (playable classes, items, talents and the
    rest of what only changes with a patch) to one build, such as ``"1.60.1_70399"``, instead of Battle.net's
    current static namespace; unset (the default) keeps today's behavior. Opt-in because whether Blizzard keeps
    an old static namespace reachable after a patch is unknown, so forcing a pin could 404 the whole site once
    one ships.
    """

    model_config = SettingsConfigDict(env_prefix="WEB_", **_BASE_CONFIG)

    BASE_URL: str = "http://localhost:8000"
    SESSION_SECRET: SecretStr | None = None
    DISCORD_CLIENT_ID: str | None = None
    DISCORD_CLIENT_SECRET: SecretStr | None = None
    BATTLENET_CLIENT_ID: str | None = None
    BATTLENET_CLIENT_SECRET: SecretStr | None = None
    BATTLENET_STATIC_VERSION: str | None = None
    WCL_CLIENT_ID: str | None = None
    WCL_CLIENT_SECRET: SecretStr | None = None
    """A Warcraft Logs v2 API client; unset, pull reviews and character pages go without its percentiles."""
    GUILD_ID: int = 1564671275316543508
    # Defaults are the SideQuest server's Quest Master (GM) and Quest Guide roles, like GUILD_ID above; the env vars
    # override them. NoDecode: parsed by _parse_role_ids, so both `123,456` and `[123,456]` work in .env.
    OFFICER_ROLE_IDS: Annotated[list[int], NoDecode] = [1564678042381586532, 1564678035117178960]
    GM_ROLE_IDS: Annotated[list[int], NoDecode] = [1564678042381586532]
    COOKIE_SECURE: bool = False
    MARKET_FEED_KEY: SecretStr | None = None
    """Shared secret the market report feed sends as ``X-Market-Key``; unset, ``POST /api/market/feed`` is 503."""
    VAULT_KEY: SecretStr | None = None
    """Shared secret for the owner-only vault, sent as ``X-Vault-Key``; unset, every ``/api/vault`` route is 503."""
    PRIVATE_APPS: Annotated[list[PrivateAppConfig], NoDecode] = []
    """Private apps distributed to an allowlisted Discord role each; empty/unset disables the whole feature
    (every ``/api/private-apps`` route 404s, the list returns ``[]``). NoDecode: parsed by
    ``_parse_private_apps`` from a JSON array string."""
    PRIVATE_APPS_GITHUB_TOKEN: SecretStr | None = None
    """Fine-grained GitHub token with ``contents:read`` on every listed app's repo. Never logged or returned."""

    @property
    def oauth_configured(self) -> bool:
        """Whether both Discord OAuth app credentials are set."""
        return self.DISCORD_CLIENT_ID is not None and self.DISCORD_CLIENT_SECRET is not None

    @property
    def battlenet_configured(self) -> bool:
        """Whether both Battle.net OAuth client credentials are set."""
        return self.BATTLENET_CLIENT_ID is not None and self.BATTLENET_CLIENT_SECRET is not None

    @field_validator("OFFICER_ROLE_IDS", "GM_ROLE_IDS", mode="before")
    @classmethod
    def _parse_role_ids(cls, value: Any) -> Any:
        """Accept a JSON array (``[123,456]``) or a comma-separated list (``123,456``) from the environment."""
        if not isinstance(value, str):
            return value
        text = value.strip()
        if text.startswith("["):
            return json.loads(text)
        return [part.strip() for part in text.split(",") if part.strip()]

    @field_validator("PRIVATE_APPS", mode="before")
    @classmethod
    def _parse_private_apps(cls, value: Any) -> Any:
        """Accept a JSON array of private app configs from the environment; blank/unset means no apps."""
        if isinstance(value, str):
            text = value.strip()
            return json.loads(text) if text else []
        return value

    @model_validator(mode="after")
    def _validate_session_secret_length(self) -> WebSettings:
        if self.SESSION_SECRET is not None and len(self.SESSION_SECRET.get_secret_value()) < MIN_SESSION_SECRET_LENGTH:
            msg = f"WEB_SESSION_SECRET must be at least {MIN_SESSION_SECRET_LENGTH} characters"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _validate_private_app_slugs_unique(self) -> WebSettings:
        slugs = [app.slug for app in self.PRIVATE_APPS]
        if len(slugs) != len(set(slugs)):
            msg = "WEB_PRIVATE_APPS slugs must be unique"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _validate_at_most_one_terminal_app(self) -> WebSettings:
        if sum(1 for app in self.PRIVATE_APPS if app.terminal) > 1:
            msg = "WEB_PRIVATE_APPS must mark at most one app terminal: true"
            raise ValueError(msg)
        return self
