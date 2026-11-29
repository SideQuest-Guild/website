"""Moderation case log."""

from typing import Literal

from advanced_alchemy.base import UUIDAuditBase
from sqlalchemy import BigInteger, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column


class ModCase(UUIDAuditBase):
    """One moderation action. ``case_number`` counts up from 1 per guild."""

    __tablename__ = "mod_case"
    __table_args__ = (
        UniqueConstraint("guild_id", "case_number"),
        {"comment": "Moderation actions (warn, timeout, kick, ban, reports, ...)."},
    )

    guild_id: Mapped[int] = mapped_column(BigInteger, index=True)
    case_number: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(20))
    user_id: Mapped[int | None] = mapped_column(BigInteger, index=True, default=None)
    moderator_id: Mapped[int | None] = mapped_column(BigInteger, default=None)
    reason: Mapped[str | None] = mapped_column(Text, default=None)
    duration_seconds: Mapped[int | None] = mapped_column(Integer, default=None)
    reporter_id: Mapped[int | None] = mapped_column(BigInteger, index=True, default=None)
    status: Mapped[Literal["open", "closed"] | None] = mapped_column(String(10), default=None)
    """``open`` or ``closed`` for a report; ``None`` for every other action."""
    thread_id: Mapped[int | None] = mapped_column(BigInteger, default=None)
    resolution: Mapped[str | None] = mapped_column(Text, default=None)
    report_number: Mapped[int | None] = mapped_column(Integer, default=None)
