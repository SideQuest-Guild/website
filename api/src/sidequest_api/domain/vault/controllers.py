"""Vault endpoints: a generic, owner-only encrypted file store that the server never decrypts or parses."""

from email.utils import format_datetime
from typing import Annotated

from litestar import Controller, Request, Response, delete, get, put
from litestar.di import NamedDependency, Provide
from litestar.exceptions import NotFoundException
from litestar.openapi.datastructures import ResponseSpec
from litestar.params import Parameter, RawBody
from litestar.status_codes import HTTP_304_NOT_MODIFIED

from sidequest_api.domain.vault.dependencies import provide_vault_service, require_vault_key
from sidequest_api.domain.vault.services import VaultService
from sidequest_api.lib.openapi import SECURITY_VAULT
from sidequest_common.schemas import VaultFileInfo, VaultFileList
from sidequest_common.settings import WebSettings

VAULT_PUT_MAX_BYTES = 16 * 1024 * 1024

_BAD_KEY = ResponseSpec(None, description="The `X-Vault-Key` header is missing or wrong.")
_NOT_SET_UP = ResponseSpec(None, description="The site has no vault key set.")
_NO_FILE = ResponseSpec(None, description="No vault file has this name.")


def _etag(sha256: str) -> str:
    return f'"{sha256}"'


def _if_none_match_hit(header_value: str | None, sha256: str) -> bool:
    if header_value is None:
        return False
    wanted = _etag(sha256)
    return any(candidate.strip() in {wanted, "*"} for candidate in header_value.split(","))


class VaultFilesController(Controller):
    """``/api/vault``: lists every stored file."""

    path = "/api/vault"
    tags = ["Vault"]
    security = SECURITY_VAULT
    dependencies = {"vault_service": Provide(provide_vault_service)}

    @get(
        "/",
        operation_id="ListVaultFiles",
        summary="List vault files",
        description=(
            "Lists every file stored in the vault, sorted by name. Needs the `X-Vault-Key` header. Answers 503 "
            "while the site has no vault key set."
        ),
        response_description="Every stored file's name, size, sha256 and update time.",
        responses={401: _BAD_KEY, 503: _NOT_SET_UP},
    )
    async def list_files(
        self,
        request: Request,
        web_settings: NamedDependency[WebSettings],
        vault_service: NamedDependency[VaultService],
    ) -> VaultFileList:
        require_vault_key(request, web_settings)
        return await vault_service.list()


class VaultFileController(Controller):
    """``/api/vault/{name}``: stores, serves and deletes one file."""

    path = "/api/vault/{name:str}"
    tags = ["Vault"]
    security = SECURITY_VAULT
    dependencies = {"vault_service": Provide(provide_vault_service)}

    @put(
        "/",
        operation_id="PutVaultFile",
        request_max_body_size=VAULT_PUT_MAX_BYTES,
        summary="Store a vault file",
        description=(
            "Replaces (or creates) one named file with opaque bytes (`application/octet-stream`), up to 16 MiB. "
            "Needs the `X-Vault-Key` header. `name` must match `^[a-z0-9][a-z0-9._-]{0,63}$`. An `If-Match` header "
            "with a sha256 fails the write with 412 unless it matches the stored file's current sha256 (or there is "
            "no stored file yet, when any `If-Match` 412s). Answers 503 while the site has no vault key set."
        ),
        response_description="The stored file's name, size, sha256 and update time.",
        responses={
            401: _BAD_KEY,
            412: ResponseSpec(None, description="`If-Match` does not match the file's current sha256."),
            413: ResponseSpec(None, description="The body is over 16 MiB."),
            422: ResponseSpec(None, description="`name` does not match the allowed pattern."),
            503: _NOT_SET_UP,
        },
    )
    async def put_file(
        self,
        request: Request,
        body: RawBody,
        name: Annotated[str, Parameter(description="The file's name.")],
        web_settings: NamedDependency[WebSettings],
        vault_service: NamedDependency[VaultService],
    ) -> VaultFileInfo:
        require_vault_key(request, web_settings)
        if_match = request.headers.get("If-Match")
        return await vault_service.put(name, bytes(body), if_match=if_match)

    @get(
        "/",
        operation_id="GetVaultFile",
        summary="Get a vault file",
        description=(
            "Returns one named file's raw bytes (`application/octet-stream`), with an `ETag` of its sha256. Send "
            "`If-None-Match` with a previous `ETag` to get 304 when the file is unchanged. Needs the `X-Vault-Key` "
            "header. Answers 404 for an unknown name, 503 while the site has no vault key set."
        ),
        response_description="The file's raw bytes, or 304 if unchanged since `If-None-Match`.",
        responses={
            304: ResponseSpec(None, description="The file is unchanged since `If-None-Match`."),
            401: _BAD_KEY,
            404: _NO_FILE,
            503: _NOT_SET_UP,
        },
    )
    async def get_file(
        self,
        request: Request,
        name: Annotated[str, Parameter(description="The file's name.")],
        web_settings: NamedDependency[WebSettings],
        vault_service: NamedDependency[VaultService],
    ) -> Response[bytes]:
        require_vault_key(request, web_settings)
        row = await vault_service.get(name)
        if row is None:
            raise NotFoundException(_NO_FILE.description)
        headers = {"ETag": _etag(row.sha256), "Last-Modified": format_datetime(row.updated_at, usegmt=True)}
        if _if_none_match_hit(request.headers.get("If-None-Match"), row.sha256):
            return Response(content=b"", status_code=HTTP_304_NOT_MODIFIED, headers=headers)
        return Response(content=row.data, media_type="application/octet-stream", headers=headers)

    @delete(
        "/",
        operation_id="DeleteVaultFile",
        summary="Delete a vault file",
        description=(
            "Deletes one named file. Needs the `X-Vault-Key` header. Answers 404 for an unknown name, 503 while "
            "the site has no vault key set."
        ),
        response_description="The file was deleted.",
        responses={401: _BAD_KEY, 404: _NO_FILE, 503: _NOT_SET_UP},
    )
    async def delete_file(
        self,
        request: Request,
        name: Annotated[str, Parameter(description="The file's name.")],
        web_settings: NamedDependency[WebSettings],
        vault_service: NamedDependency[VaultService],
    ) -> None:
        require_vault_key(request, web_settings)
        if not await vault_service.delete(name):
            raise NotFoundException(_NO_FILE.description)
