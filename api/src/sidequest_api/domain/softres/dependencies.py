"""DI providers for the soft reserves domain."""

from advanced_alchemy.extensions.litestar.providers import create_service_provider
from litestar import Request  # noqa: TC002 - provide_softres_battlenet is a Litestar DI target

from sidequest_api.domain.softres.services import SoftresBattlenetSession, SoftresService
from sidequest_api.lib.battlenet import SOFTRES_BATTLENET_SESSION_KEY

provide_softres_service = create_service_provider(SoftresService)


async def provide_softres_battlenet(request: Request) -> SoftresBattlenetSession | None:
    """The visitor's soft-reserves Battle.net session (``/auth/battlenet/softres``), or ``None`` without one."""
    data = request.session.get(SOFTRES_BATTLENET_SESSION_KEY)
    if data is None:
        return None
    return SoftresBattlenetSession.model_validate(data)
