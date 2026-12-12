"""Private apps' storage: opaque shared/contribution bytes for the guild's private-app distribution feature.

The server never parses these bytes. A "shared" row (``member_id`` ``None``) is written by the app's owner-side
publishing tool and read by any member with access; a "contribution" row is written by a member's own app and
read only by the owner's tool.
"""

from advanced_alchemy.base import UUIDAuditBase
from sqlalchemy import BigInteger, ForeignKey, Integer, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column


class PrivateAppFile(UUIDAuditBase):
    """One private app's shared file, or one member's contribution to it."""

    __tablename__ = "private_app_file"
    __table_args__ = (
        UniqueConstraint("slug", "kind", "member_id", "name", name="uq_private_app_file_slug_kind_member_name"),
        {
            "comment": (
                "Opaque bytes for a private app's shared file or a member's contribution; the server never parses them."
            )
        },
    )

    slug: Mapped[str] = mapped_column(Text, index=True)
    """The private app's slug, from ``WebSettings.PRIVATE_APPS``."""
    kind: Mapped[str] = mapped_column(String(20))
    """``"shared"`` (one row per app/name, ``member_id`` ``None``) or ``"contribution"`` (one per app/member/name)."""
    member_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("member.id", ondelete="CASCADE"), index=True, default=None
    )
    """``None`` for a shared file; the contributing member for a contribution."""
    name: Mapped[str] = mapped_column(Text)
    data: Mapped[bytes] = mapped_column(LargeBinary)
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
