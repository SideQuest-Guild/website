"""Moderation case log: cases, the incidents that group them, and saved thread transcripts."""

from datetime import datetime  # SQLAlchemy resolves Mapped[] annotations at runtime
from typing import Literal
from uuid import UUID  # SQLAlchemy resolves Mapped[] annotations at runtime

from advanced_alchemy.base import UUIDAuditBase
from advanced_alchemy.types import DateTimeUTC, JsonB
from sqlalchemy import BigInteger, Boolean, ForeignKey, Integer, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column


class ModIncident(UUIDAuditBase):
    """Related cases grouped so officers see one story. ``incident_number`` counts up from 1 per guild."""

    __tablename__ = "mod_incident"
    __table_args__ = (
        UniqueConstraint("guild_id", "incident_number"),
        {"comment": "Groups of related moderation cases (reports, the reported member's side, actions)."},
    )

    guild_id: Mapped[int] = mapped_column(BigInteger, index=True)
    incident_number: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(200))
    status: Mapped[Literal["open", "closed"]] = mapped_column(String(10), default="open")
    notes: Mapped[str | None] = mapped_column(Text, default=None)
    """Officers' running summary or outcome."""
    created_by: Mapped[int | None] = mapped_column(BigInteger, default=None)
    """Discord id of the officer who opened it."""
    post_channel_id: Mapped[int | None] = mapped_column(BigInteger, default=None)
    post_message_id: Mapped[int | None] = mapped_column(BigInteger, default=None)
    post_stale: Mapped[bool] = mapped_column(Boolean, default=True)
    """The incident's post in ``#moderator-only`` needs posting or editing; the bot clears it after it does."""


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
    """``open`` or ``closed`` for a report or response; ``None`` for every other action."""
    thread_id: Mapped[int | None] = mapped_column(BigInteger, default=None)
    resolution: Mapped[str | None] = mapped_column(Text, default=None)
    report_number: Mapped[int | None] = mapped_column(Integer, default=None)
    incident_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("mod_incident.id", ondelete="SET NULL"), index=True, default=None
    )
    user_name: Mapped[str | None] = mapped_column(String(100), default=None)
    moderator_name: Mapped[str | None] = mapped_column(String(100), default=None)
    reporter_name: Mapped[str | None] = mapped_column(String(100), default=None)
    """Discord display names as the bot saw them, so the case reads right for people with no site account."""


class ModCaseMessage(UUIDAuditBase):
    """One message from a report or response thread, kept live as it's posted, edited, or deleted."""

    __tablename__ = "mod_case_message"
    __table_args__ = (
        UniqueConstraint("case_id", "message_id"),
        {"comment": "Saved transcripts of report and response threads, for officers."},
    )

    case_id: Mapped[UUID] = mapped_column(ForeignKey("mod_case.id", ondelete="CASCADE"), index=True)
    message_id: Mapped[int] = mapped_column(BigInteger)
    author_id: Mapped[int] = mapped_column(BigInteger)
    author_name: Mapped[str] = mapped_column(String(100))
    content: Mapped[str] = mapped_column(Text, default="")
    attachments: Mapped[list[str]] = mapped_column(JsonB, default=list)
    """Legacy Discord attachment URLs, from rows saved before the site kept its own copies. New rows store ``[]``
    here and use ``ModCaseAttachment`` instead."""
    posted_at: Mapped[datetime] = mapped_column(DateTimeUTC(timezone=True))
    edited_at: Mapped[datetime | None] = mapped_column(DateTimeUTC(timezone=True), default=None)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTimeUTC(timezone=True), default=None)
    edits: Mapped[list[dict[str, str]]] = mapped_column(JsonB, default=list)
    """Earlier versions, oldest first: ``{"content": str, "at": iso8601 str}``."""


class ModCaseAttachment(UUIDAuditBase):
    """One attachment on a saved transcript message, with the site's own copy of its bytes."""

    __tablename__ = "mod_case_attachment"
    __table_args__ = (
        UniqueConstraint("message_row_id", "attachment_id"),
        {"comment": "The site's own copies of transcript message attachments, so they survive Discord deleting them."},
    )

    message_row_id: Mapped[UUID] = mapped_column(ForeignKey("mod_case_message.id", ondelete="CASCADE"), index=True)
    attachment_id: Mapped[int] = mapped_column(BigInteger)
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str | None] = mapped_column(String(100), default=None)
    size: Mapped[int] = mapped_column(Integer)
    source_url: Mapped[str] = mapped_column(Text)
    """Discord's link at the time; it expires, so ``data`` is the copy officers are actually served."""
    data: Mapped[bytes | None] = mapped_column(LargeBinary, default=None, deferred=True)
    """The attachment's bytes, loaded only when explicitly fetched; ``None`` until the bot uploads them."""
