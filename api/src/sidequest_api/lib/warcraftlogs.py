"""Warcraft Logs: how a character's kills rank against everyone else's on WoW: Forever.

Anyone's upload counts, so most raiders are ranked there without SideQuest uploading a thing. One GraphQL request asks
about a whole raid. A free key gets 250 "database points" an hour for rankings: one boss costs 1 a character, and a
whole raid's bosses cost 5. So callers keep the answers: see ``sidequest_api.domain.characters.warcraftlogs``.

One HTTP client serves the whole app, opened by ``warcraftlogs_lifespan``; tests pass a mock transport to
``create_app``.
"""

import time
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any, Literal, NamedTuple

import httpx
from litestar.datastructures import State  # noqa: TC002 - provide_warcraftlogs is a Litestar DI target

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Callable
    from contextlib import AbstractAsyncContextManager

    from litestar import Litestar

    from sidequest_common.settings import WebSettings

STATE_KEY = "warcraftlogs"
TOKEN_URL = "https://www.warcraftlogs.com/oauth/token"  # noqa: S105 - an address, not a token
API_URL = "https://forever.warcraftlogs.com/api/v2/client"
CHARACTER_URL = "https://forever.warcraftlogs.com/character/id/{id}"
USER_AGENT = "SideQuest guild site (+https://sidequest-guild.com)"
SERVER = 'serverSlug: "normal", serverRegion: "us"'
"""The guild's realm. A combat log names it on every player, but an upload keeps only the character's name."""

Metric = Literal["dps", "hps"]


class Ask(NamedTuple):
    """One question: a character's rankings in a whole raid (``zone``) or on one boss (``encounter``)."""

    slug: str
    kind: Literal["zone", "encounter"]
    id: int
    metric: Metric


class WarcraftLogs:
    """The site's Warcraft Logs client. Raises ``httpx.HTTPError`` or ``ValueError`` when it can't get an answer."""

    def __init__(self, http: httpx.AsyncClient, client_id: str, client_secret: str) -> None:
        self._http = http
        self._auth = (client_id, client_secret)
        self._token = ""
        self._expires = 0.0

    async def _bearer(self) -> str:
        if time.monotonic() >= self._expires:
            response = await self._http.post(TOKEN_URL, data={"grant_type": "client_credentials"}, auth=self._auth)
            response.raise_for_status()
            body = response.json()
            self._token = body["access_token"]
            self._expires = time.monotonic() + body["expires_in"] - 60
        return self._token

    async def rankings(self, asks: list[Ask]) -> dict[Ask, dict[str, Any] | None]:
        """Answers by question, ``None`` for a character Warcraft Logs doesn't have or keeps private.

        A question it wouldn't answer, as when the hour's points run out halfway, is left out.
        """
        fields = {
            "zone": "zoneRankings(zoneID: {id}, metric: {metric})",
            "encounter": "encounterRankings(encounterID: {id}, metric: {metric})",
        }
        parts = [
            f"a{i}: characterData {{ character(name: $n{i}, {SERVER}) {{ id rankings: "
            f"{fields[ask.kind].format(id=ask.id, metric=ask.metric)} }} }}"
            for i, ask in enumerate(asks)
        ]
        query = f"query({', '.join(f'$n{i}: String!' for i in range(len(asks)))}) {{ {' '.join(parts)} }}"
        response = await self._http.post(
            API_URL,
            json={"query": query, "variables": {f"n{i}": ask.slug.replace("-", " ") for i, ask in enumerate(asks)}},
            headers={"Authorization": f"Bearer {await self._bearer()}"},
        )
        response.raise_for_status()
        body = response.json()
        data = body.get("data")
        refused = {error["path"][0] for error in body.get("errors") or () if error.get("path")}
        if not data:
            msg = "Warcraft Logs answered without data"
            raise ValueError(msg)
        answers: dict[Ask, dict[str, Any] | None] = {}
        for i, ask in enumerate(asks):
            if f"a{i}" in refused:
                continue
            found = (data.get(f"a{i}") or {}).get("character")
            rankings = (found or {}).get("rankings")
            if found and isinstance(rankings, dict) and "error" not in rankings:
                answers[ask] = {"id": found["id"], **rankings}
            else:
                answers[ask] = None
        return answers


def warcraftlogs_lifespan(
    settings: WebSettings, transport: httpx.AsyncBaseTransport | None = None
) -> Callable[[Litestar], AbstractAsyncContextManager[None]]:
    """Open the app's Warcraft Logs client when the app starts; ``None`` without a key."""

    @asynccontextmanager
    async def lifespan(app: Litestar) -> AsyncIterator[None]:
        if settings.WCL_CLIENT_ID is None or settings.WCL_CLIENT_SECRET is None:
            app.state[STATE_KEY] = None
            yield
            return
        async with httpx.AsyncClient(transport=transport, timeout=15.0, headers={"User-Agent": USER_AGENT}) as http:
            app.state[STATE_KEY] = WarcraftLogs(
                http, settings.WCL_CLIENT_ID, settings.WCL_CLIENT_SECRET.get_secret_value()
            )
            yield

    return lifespan


async def provide_warcraftlogs(state: State) -> WarcraftLogs | None:
    """The app's Warcraft Logs client, or ``None`` when the site has no key."""
    client: WarcraftLogs | None = state[STATE_KEY]
    return client
