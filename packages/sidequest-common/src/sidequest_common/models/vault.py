"""The vault's storage: opaque named byte blobs for the site owner's own tools.

The server never decrypts or parses these bytes; it only keeps the latest copy per name along with its sha256,
for optimistic concurrency (``If-Match``) and caching (``ETag``/``If-None-Match``).
"""

from advanced_alchemy.base import UUIDAuditBase
from sqlalchemy import Integer, LargeBinary, String, Text
from sqlalchemy.orm import Mapped, mapped_column


class VaultFile(UUIDAuditBase):
    """One named file in the vault, replaced in full on every write."""

    __tablename__ = "vault_file"
    __table_args__ = {
        "comment": "Private encrypted file storage for the site owner's own tools; the server never reads it.",
    }

    name: Mapped[str] = mapped_column(Text, unique=True, index=True)
    data: Mapped[bytes] = mapped_column(LargeBinary)
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
