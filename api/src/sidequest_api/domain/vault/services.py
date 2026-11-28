"""The vault's storage: opaque named byte blobs, kept by name with a sha256 for concurrency and caching.

The service never looks inside ``data``; it only stores and serves it.
"""

import hashlib
import re
from typing import TYPE_CHECKING

from litestar.exceptions import HTTPException
from litestar.status_codes import HTTP_412_PRECONDITION_FAILED, HTTP_422_UNPROCESSABLE_ENTITY
from sqlalchemy import select

from sidequest_common.models import VaultFile
from sidequest_common.schemas import VaultFileInfo, VaultFileList

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

NAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
INVALID_NAME = "`name` must match `^[a-z0-9][a-z0-9._-]{0,63}$`"
IF_MATCH_FAILED = "`If-Match` does not match the file's current sha256"


def _validate_name(name: str) -> None:
    if NAME_PATTERN.fullmatch(name) is None:
        raise HTTPException(status_code=HTTP_422_UNPROCESSABLE_ENTITY, detail=INVALID_NAME)


def _info(row: VaultFile) -> VaultFileInfo:
    return VaultFileInfo(name=row.name, size=row.size, sha256=row.sha256, updated_at=row.updated_at)


class VaultService:
    """Stores and serves one named, opaque blob per key, with sha256-based optimistic concurrency."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def _by_name(self, name: str) -> VaultFile | None:
        return (await self._session.execute(select(VaultFile).where(VaultFile.name == name))).scalar_one_or_none()

    async def put(self, name: str, data: bytes, *, if_match: str | None = None) -> VaultFileInfo:
        """Replace (or create) ``name``'s bytes. 412s if ``if_match`` is set and doesn't match the stored sha256."""
        _validate_name(name)
        existing = await self._by_name(name)
        if if_match is not None and (existing is None or existing.sha256 != if_match):
            raise HTTPException(status_code=HTTP_412_PRECONDITION_FAILED, detail=IF_MATCH_FAILED)
        if existing is None:
            existing = VaultFile(name=name)
            self._session.add(existing)
        existing.data = data
        existing.size = len(data)
        existing.sha256 = hashlib.sha256(data).hexdigest()
        await self._session.commit()
        return _info(existing)

    async def get(self, name: str) -> VaultFile | None:
        """The stored row for ``name``, or ``None`` if there is none. 422s for an invalid name."""
        _validate_name(name)
        return await self._by_name(name)

    async def list(self) -> VaultFileList:
        """Every stored file, sorted by name."""
        rows = (await self._session.execute(select(VaultFile).order_by(VaultFile.name))).scalars().all()
        return VaultFileList(files=[_info(row) for row in rows])

    async def delete(self, name: str) -> bool:
        """Deletes ``name``'s file. Returns whether a row existed. 422s for an invalid name."""
        _validate_name(name)
        existing = await self._by_name(name)
        if existing is None:
            return False
        await self._session.delete(existing)
        await self._session.commit()
        return True
