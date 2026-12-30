"""After-pull review persistence: uploaded PullSummary payloads, their review state, and the Discord post.

See ``local://pull-review-contract.md``. SideQuest Companion uploads a ``PullSummary`` v1 payload seconds after a
boss wipe or kill; the API stores it gzip-compressed plus the columns needed to list and dedupe pulls without
decompressing every row. The bot then posts a stats embed, asks the LLM for a review, and edits the embed in.
"""

from datetime import datetime  # SQLAlchemy resolves Mapped[] annotations at runtime
from uuid import UUID  # SQLAlchemy resolves Mapped[] annotations at runtime

from advanced_alchemy.base import UUIDAuditBase
from advanced_alchemy.types import DateTimeUTC, JsonB
from sqlalchemy import (
    BigInteger,
    Boolean,
    Float,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    false,
)
from sqlalchemy.orm import Mapped, mapped_column


class Pull(UUIDAuditBase):
    """One uploaded pull (one boss attempt).

    Stores a gzip-compressed ``PullSummary`` payload plus the extracted columns the listing and dedupe queries
    need without decompressing ``payload_gz``.

    ``public_id`` is the unguessable, url-safe id shared in ``/pulls/pull/?id=<public_id>`` (PUG-shareable, unlike
    the internal ``id``). Within each guild or uploader's PUG collection, dedupe by encounter and a ten-second window
    (``PullsService.ingest``): a later upload for the same attempt replaces ``payload_gz`` and every column below
    down to ``track_sample_count`` when it carries more track samples, but always keeps ``id``, ``public_id``,
    ``review``, ``review_status``, ``discord_channel_id`` and ``discord_message_id``.

    ``track_sample_count`` is the total number of ``[t, posX, posY, hp_pct]`` rows across every tracked unit, used
    only to decide whether a re-upload is richer than what is already stored. ``softres_sheet_id`` links the sheet
    whose raid, timing and leader/reserves matched at ingest (``null`` if none did); never recomputed afterwards.
    """

    __tablename__ = "pull"
    __table_args__ = {"comment": "One uploaded after-pull review (PullSummary), its review state and Discord post."}

    public_id: Mapped[str] = mapped_column(String(16), unique=True, index=True)
    guild_id: Mapped[int] = mapped_column(BigInteger, index=True)
    pug: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    """Pickup run: indexed only for the uploader; never part of a guild raid night."""
    uploaded_by: Mapped[int | None] = mapped_column(
        ForeignKey("member.id", ondelete="SET NULL"), index=True, default=None
    )
    """The member whose session or sync token uploaded the pull; ``null`` if that member was later deleted."""
    encounter_id: Mapped[int] = mapped_column(Integer, index=True)
    encounter_name: Mapped[str] = mapped_column(Text)
    zone: Mapped[str] = mapped_column(Text, index=True)
    difficulty_id: Mapped[int] = mapped_column(Integer)
    group_size: Mapped[int] = mapped_column(Integer)
    success: Mapped[bool] = mapped_column(Boolean)
    boss_hp_pct_end: Mapped[float | None] = mapped_column(Float, default=None)
    fight_ms: Mapped[int] = mapped_column(Integer)
    started_at: Mapped[datetime] = mapped_column(DateTimeUTC(timezone=True), index=True)
    ended_at: Mapped[datetime] = mapped_column(DateTimeUTC(timezone=True))
    death_count: Mapped[int] = mapped_column(Integer, default=0)
    track_sample_count: Mapped[int] = mapped_column(Integer, default=0)
    payload_gz: Mapped[bytes] = mapped_column(LargeBinary)
    """The ``PullSummary`` v1 JSON, gzip-compressed (re-gzipped on write if Companion sent it plain)."""
    softres_sheet_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("softres_sheet.id", ondelete="SET NULL"), index=True, default=None
    )
    review: Mapped[dict | None] = mapped_column(JsonB, default=None)
    """The bot-posted ``Review`` (headline, per-role notes, per-player notes, next-pull advice); ``null`` while
    ``review_status`` is ``"pending"``."""
    review_status: Mapped[str] = mapped_column(String(20), default="pending")
    """``"pending"`` (bot hasn't posted a review yet), ``"done"``, ``"failed"``, or ``"skipped"`` (no AI configured)."""
    discord_channel_id: Mapped[int | None] = mapped_column(BigInteger, default=None)
    discord_message_id: Mapped[int | None] = mapped_column(BigInteger, default=None)


class PullParticipant(UUIDAuditBase):
    """One player in one pull, kept out of ``payload_gz`` so a character's history and trends never decompress it.

    Replaced with the payload on richer uploads. Full names are a fallback for missing Battle.net IDs.
    """

    __tablename__ = "pull_participant"
    __table_args__ = (
        UniqueConstraint("pull_id", "guid", name="uq_pull_participant_pull_guid"),
        {"comment": "One player's identity in one pull, for a character's appearance history."},
    )

    pull_id: Mapped[UUID] = mapped_column(ForeignKey("pull.id", ondelete="CASCADE"), index=True)
    guid: Mapped[str] = mapped_column(Text)
    """The combat-log GUID (``Player-...``); unique with ``pull_id``, never a pet or NPC."""
    blizzard_id: Mapped[int | None] = mapped_column(BigInteger, index=True, default=None)
    """The Battle.net id in ``guid``, when it parses as one (see ``pickup.player_id``)."""
    character_slug: Mapped[str | None] = mapped_column(Text, index=True, default=None)
    """The canonical full name from the log, absent for short names."""
    damage: Mapped[int | None] = mapped_column(BigInteger, default=None)
    """Theirs and their summons'; ``null``, like ``healing``, when the log came without totals."""
    healing: Mapped[int | None] = mapped_column(BigInteger, default=None)
    alive_ms: Mapped[int | None] = mapped_column(Integer, default=None)
    """How much of the fight they were on their feet."""


class PullUploadAttempt(UUIDAuditBase):
    """One ``POST /api/pulls`` call, logged only to enforce the per-token rate limit (240/hour).

    Never read back except to count recent rows for ``actor_key``, which is a sync token's sha256 hash, or
    ``f"member:{member.id}"`` for a session upload.
    """

    __tablename__ = "pull_upload_attempt"
    __table_args__ = {"comment": "One POST /api/pulls call, for the per-token upload rate limit."}

    actor_key: Mapped[str] = mapped_column(String(80), index=True)
