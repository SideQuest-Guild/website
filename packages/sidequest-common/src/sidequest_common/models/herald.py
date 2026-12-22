"""One paper per Monday. Drafts and answers stay separate from the public snapshot."""

from datetime import date, datetime
from typing import Any

from advanced_alchemy.base import BigIntAuditBase
from advanced_alchemy.types import DateTimeUTC, JsonB
from sqlalchemy import BigInteger, Date, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column


class HeraldEdition(BigIntAuditBase):
    """One draft, sealed snapshot and delivery receipts per Monday."""

    __tablename__ = "herald_edition"

    week: Mapped[date] = mapped_column(Date, unique=True)
    draft: Mapped[dict[str, Any]] = mapped_column(JsonB, default=dict)
    issue: Mapped[dict[str, Any] | None] = mapped_column(JsonB)
    solution: Mapped[int | None]
    message_id: Mapped[str | None] = mapped_column(String(20))
    news_revision: Mapped[int] = mapped_column(default=1, server_default="1")
    preview_id: Mapped[str | None] = mapped_column(String(20))


class HeraldEntry(BigIntAuditBase):
    """One answer, contribution or read receipt per member and activity."""

    __tablename__ = "herald_entry"
    __table_args__ = (UniqueConstraint("week", "member_id", "kind"),)

    week: Mapped[date] = mapped_column(Date, ForeignKey("herald_edition.week"))
    member_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("member.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    value: Mapped[str] = mapped_column(Text)
    correct: Mapped[bool] = mapped_column(default=False)
    featured: Mapped[bool] = mapped_column(default=False)


class HeraldChange(BigIntAuditBase):
    """A sourced change, unique across repeated feed polls."""

    __tablename__ = "herald_change"

    fingerprint: Mapped[str] = mapped_column(String(64), unique=True)
    category: Mapped[str] = mapped_column(String(20))
    text: Mapped[str] = mapped_column(Text)
    url: Mapped[str] = mapped_column(Text)
    published_at: Mapped[datetime] = mapped_column(DateTimeUTC(timezone=True), index=True)
