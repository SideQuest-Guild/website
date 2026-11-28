"""DI providers for the vault domain, and the vault's key check."""

import hmac
from typing import TYPE_CHECKING

from litestar.connection import ASGIConnection  # noqa: TC002 - a Litestar DI target, needs a real type
from litestar.di import NamedDependency  # noqa: TC002 - a Litestar DI target, needs a real type
from litestar.exceptions import HTTPException, NotAuthorizedException
from litestar.status_codes import HTTP_503_SERVICE_UNAVAILABLE
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: TC002 - a Litestar DI target, needs a real type

from sidequest_api.domain.vault.services import VaultService

if TYPE_CHECKING:
    from sidequest_common.settings import WebSettings

VAULT_KEY_HEADER = "X-Vault-Key"


async def provide_vault_service(db_session: NamedDependency[AsyncSession]) -> VaultService:
    """A ``VaultService`` bound to the request's session."""
    return VaultService(db_session)


def require_vault_key(connection: ASGIConnection, web_settings: WebSettings) -> None:
    """503 while the site has no vault key configured; 401 unless ``X-Vault-Key`` matches it."""
    expected = web_settings.VAULT_KEY
    if expected is None:
        raise HTTPException(status_code=HTTP_503_SERVICE_UNAVAILABLE, detail="The vault is not set up")
    supplied = connection.headers.get(VAULT_KEY_HEADER, "")
    if not hmac.compare_digest(supplied.encode(), expected.get_secret_value().encode()):
        msg = "Missing or invalid vault key"
        raise NotAuthorizedException(msg)
