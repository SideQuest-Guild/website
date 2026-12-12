"""Private apps: a guild-only distribution feature for apps shared with an allowlisted Discord role.

Mirrors the private-apps contract (local://private-apps-contract.md): names, repos and keys never appear in
this schema or anywhere else in this public repo, only in ``WebSettings.PRIVATE_APPS``/the database.
"""

from datetime import datetime  # pydantic needs it at runtime

from pydantic import BaseModel, Field


class PrivateAppSummary(BaseModel):
    """One app the caller can access, on ``GET /api/private-apps``."""

    slug: str = Field(description="The app's slug.")
    name: str = Field(description="The app's display name.")
    summary: str = Field(description="A short description of the app.")


class PrivateAppReleaseAsset(BaseModel):
    """One downloadable asset of a private app's latest release."""

    name: str = Field(description="The asset's file name.")
    size: int = Field(ge=0, description="The asset's size in bytes.")
    sha256: str = Field(description="The asset's sha256, from the release's `SHA256SUMS.txt`.")


class PrivateAppRelease(BaseModel):
    """`GET /api/private-apps/{slug}/release`: the app's latest GitHub release."""

    tag: str = Field(description="The release's git tag.")
    version: str = Field(description="The tag without its leading `v`.")
    published_at: datetime = Field(description="When the release was published.")
    notes: str = Field(description="The release's notes (its GitHub body).")
    assets: list[PrivateAppReleaseAsset] = Field(
        description="Every asset with a matching entry in `SHA256SUMS.txt`, which is itself omitted."
    )


class PrivateAppFileInfo(BaseModel):
    """One stored shared file's name, size, sha256 and last update time."""

    name: str = Field(description="The file's name.")
    size: int = Field(ge=0, description="The file's size in bytes.")
    sha256: str = Field(description="The sha256 of the file's bytes, as 64 lowercase hex characters.")
    updated_at: datetime = Field(description="When the file was last stored.")


class PrivateAppContributionInfo(BaseModel):
    """One member's stored contribution, on `GET /api/private-apps/{slug}/contributions` (publisher-only)."""

    member_id: int = Field(description="The contributing member's id.")
    name: str = Field(description="The contribution's name.")
    size: int = Field(ge=0, description="The contribution's size in bytes.")
    sha256: str = Field(description="The sha256 of the contribution's bytes, as 64 lowercase hex characters.")
    updated_at: datetime = Field(description="When the contribution was last stored.")
