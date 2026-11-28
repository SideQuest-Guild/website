"""The vault: a generic, owner-only encrypted file store. The server never decrypts or parses what it holds."""

from datetime import datetime  # pydantic needs it at runtime

from pydantic import BaseModel, Field


class VaultFileInfo(BaseModel):
    """One stored file's name, size, sha256 and last update time."""

    name: str = Field(description="The file's name.")
    size: int = Field(ge=0, description="The file's size in bytes.")
    sha256: str = Field(description="The sha256 of the file's bytes, as 64 lowercase hex characters.")
    updated_at: datetime = Field(description="When the file was last stored.")


class VaultFileList(BaseModel):
    """``GET /api/vault``: every stored file, sorted by name."""

    files: list[VaultFileInfo] = Field(description="Every stored file, sorted by name.")
