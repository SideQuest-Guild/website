"""Soft reserves (SR) persistence: a sheet for one raid, its entries, and its change log.

See ``local://softres-contract.md``. A sheet is a PUG raid leader's SR list for one of the three Forever raids;
entries are identified by Discord member, softres Battle.net session, or a bearer token for a typed-only name
(``X-Softres-Token``, stored as a salted hash). Every create/change/remove is logged to ``SoftresChange``.
"""

from datetime import datetime  # SQLAlchemy resolves Mapped[] annotations at runtime
from uuid import UUID  # SQLAlchemy resolves Mapped[] annotations at runtime

from advanced_alchemy.base import UUIDAuditBase
from advanced_alchemy.types import DateTimeUTC, JsonB
from sqlalchemy import BigInteger, Boolean, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column


class SoftresSheet(UUIDAuditBase):
    """One soft-reserves sheet for one raid. ``code`` is the public 8-char base62 id (``/softres/sheet/?id=<code>``).

    ``hard_reserves`` is a list of item ids nobody may reserve. ``extra_items`` is a list of leader-added items
    (resolved through ``ItemsService`` at write time), each ``{"id": int, "name": str, "slot": str, "quality": int}``
    (``boss`` is always ``None``/absent for these; the API fills it in as ``null``). ``locked_at`` set, or
    ``locks_at`` passed, means the sheet is locked (computed on read, not stored twice).

    ``discord_status`` (``requested``/``ready``/``failed``, ``null`` until first requested) is the sheet's
    one-click PUG Discord group: the bot polls for ``requested`` sheets and acks with ``discord_invite_url``,
    ``discord_channel_id`` and ``discord_session_id`` (the ``GroupSession`` row it opened), or ``discord_error``.
    The API derives ``ended`` on read when ``discord_session_id``'s ``GroupSession.ended_at`` is set, and treats a
    ``requested`` status stale after ``SOFTRES_DISCORD_STALE_MINUTES`` as ``failed``.

    ``addon_seq``/``addon_generated_at`` are the ``seq``/``generated_at`` of the last accepted SideQuest addon
    ``SQR1:`` return payload (``SoftresService.apply_addon_update``). Only an exact replay matching
    ``addon_payload_hash`` is a no-op. Older updates are rejected as stale. Once a sheet
    has an accepted addon update, ``addon_fingerprint`` is a hash of the sheet's own data (entries, hard reserves,
    boss plan, downed bosses...) as it stood right after that apply; a later apply in the same generation 409s if
    the live fingerprint no longer matches it (a site edit raced the addon).
    """

    __tablename__ = "softres_sheet"
    __table_args__ = {"comment": "One soft-reserves sheet for one PUG raid."}

    code: Mapped[str] = mapped_column(String(8), unique=True, index=True)
    raid: Mapped[str] = mapped_column(String(30))
    title: Mapped[str] = mapped_column(Text)
    starts_at: Mapped[datetime | None] = mapped_column(DateTimeUTC(timezone=True), default=None)
    locks_at: Mapped[datetime | None] = mapped_column(DateTimeUTC(timezone=True), default=None)
    locked_at: Mapped[datetime | None] = mapped_column(DateTimeUTC(timezone=True), default=None)
    reserves_per_player: Mapped[int] = mapped_column(Integer, default=2)
    allow_double: Mapped[bool] = mapped_column(Boolean, default=False)
    hide_reserves: Mapped[bool] = mapped_column(Boolean, default=False)
    note: Mapped[str] = mapped_column(Text, default="")
    hard_reserves: Mapped[list[int]] = mapped_column(JsonB, default=list)
    downed_bosses: Mapped[list[str]] = mapped_column(JsonB, default=list, server_default="[]")
    limits: Mapped[dict | None] = mapped_column(JsonB, default=None)
    """The sheet's ``SoftresLimits`` contract object (caps, bonus reserves, hard-reserve notes...); ``None`` while
    nothing is set. Carried verbatim in the addon ``SQS1:`` export and merged from a ``SQR1:`` return."""
    require_sign_in: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    """Whether a viewer needs a Discord or Battle.net identity to save their own entry."""
    unlisted: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    """Keeps a test or a private raid out of the guild's past raids. Its link still works."""
    boss_plan: Mapped[dict | None] = mapped_column(JsonB, default=None)
    extra_items: Mapped[list[dict]] = mapped_column(JsonB, default=list)
    created_by: Mapped[int] = mapped_column(ForeignKey("member.id", ondelete="CASCADE"), index=True)
    helper_code: Mapped[str | None] = mapped_column(String(8), default=None)
    """The code that lets someone help run this sheet (``SoftresHelper``). ``None`` while nobody can join."""
    discord_status: Mapped[str | None] = mapped_column(String(20), default=None)
    discord_requested_at: Mapped[datetime | None] = mapped_column(DateTimeUTC(timezone=True), default=None)
    discord_requested_by: Mapped[int | None] = mapped_column(
        ForeignKey("member.id", ondelete="SET NULL"), index=True, default=None
    )
    discord_invite_url: Mapped[str | None] = mapped_column(Text, default=None)
    discord_channel_id: Mapped[int | None] = mapped_column(BigInteger, default=None)
    discord_session_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("group_session.id", ondelete="SET NULL"), default=None
    )
    discord_error: Mapped[str | None] = mapped_column(Text, default=None)
    addon_seq: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    addon_generated_at: Mapped[datetime | None] = mapped_column(DateTimeUTC(timezone=True), default=None)
    addon_fingerprint: Mapped[str | None] = mapped_column(String(64), default=None)
    addon_payload_hash: Mapped[str | None] = mapped_column(String(64), default=None)
    loot: Mapped[list[dict]] = mapped_column(JsonB, default=list, server_default="[]")
    """Who got what, newest first: ``SoftresAddonLoot`` rows from the addons of the people running the sheet. Each row's
    ``by`` is the member whose addon sent it (missing on older rows: ``loot_by``); a sync replaces only their own."""
    loot_by: Mapped[int | None] = mapped_column(ForeignKey("member.id", ondelete="SET NULL"), default=None)
    """Whose addon sent the rows that have no ``by``."""
    ended_at: Mapped[datetime | None] = mapped_column(DateTimeUTC(timezone=True), default=None)
    """Set when the leader ends the raid, here or in the addon."""
    addon_ended_at: Mapped[datetime | None] = mapped_column(DateTimeUTC(timezone=True), default=None)
    """The last ``ended_at`` the addon sent, so a repeated sync can't re-end a raid reopened on the site."""
    deleted_at: Mapped[datetime | None] = mapped_column(DateTimeUTC(timezone=True), index=True, default=None)
    """Set while a deleted sheet can still be restored. Every normal lookup must treat it as gone."""
    deleted_by: Mapped[str | None] = mapped_column(Text, default=None)


class SoftresHelper(UUIDAuditBase):
    """Someone who entered a sheet's helper code.

    They run the sheet with its creator, except deleting it or managing helpers. They need a Discord sign-in, but not
    guild membership: PUG leaders are often from elsewhere.
    """

    __tablename__ = "softres_helper"
    __table_args__ = (
        UniqueConstraint("sheet_id", "member_id", name="uq_softres_helper_sheet_member"),
        {"comment": "Who may help run a soft-reserves sheet, besides its creator and officers."},
    )

    sheet_id: Mapped[UUID] = mapped_column(ForeignKey("softres_sheet.id", ondelete="CASCADE"), index=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("member.id", ondelete="CASCADE"), index=True)


class SoftresEntry(UUIDAuditBase):
    """One character's soft reserve on a sheet.

    ``character_key`` is the casefolded, whitespace-collapsed ``character``, unique per sheet (one entry per
    name); it is how a repeat ``PUT /entry`` under the same typed name, or a Battle.net claim over an unverified
    entry, finds the existing row. ``member_id`` is set for a Discord-signed-in entry (cleared, never deleted, if
    the member is later removed). ``battlenet_account_id`` is the softres Battle.net session's account id for a
    Battle.net-verified entry. ``token_hash`` is the sha256 hex digest of a typed-only entry's ``X-Softres-Token``
    bearer secret (``null`` once the entry is claimed by Discord or Battle.net).
    """

    __tablename__ = "softres_entry"
    __table_args__ = (
        UniqueConstraint("sheet_id", "character_key", name="uq_softres_entry_sheet_character"),
        {"comment": "One character's soft reserve on a soft-reserves sheet."},
    )

    sheet_id: Mapped[UUID] = mapped_column(ForeignKey("softres_sheet.id", ondelete="CASCADE"), index=True)
    character: Mapped[str] = mapped_column(Text)
    character_key: Mapped[str] = mapped_column(Text, index=True)
    wow_class: Mapped[str | None] = mapped_column(String(20), default=None)
    items: Mapped[list[int]] = mapped_column(JsonB, default=list)
    note: Mapped[str] = mapped_column(Text, default="")
    member_id: Mapped[int | None] = mapped_column(
        ForeignKey("member.id", ondelete="SET NULL"), index=True, default=None
    )
    battlenet_account_id: Mapped[int | None] = mapped_column(Integer, index=True, default=None)
    token_hash: Mapped[str | None] = mapped_column(String(64), index=True, default=None)


class SoftresChange(UUIDAuditBase):
    """One logged change to a sheet or an entry (``SoftresChange`` in the contract): create, edit, remove, lock...

    ``character``/``items_before``/``items_after`` are ``null``/``[]`` for sheet-level actions (``created``,
    ``settings``, ``locked``, ``unlocked``). ``actor`` is a human-readable label: ``"Discord: <name>"``,
    ``"Battle.net: <battletag>"``, ``"Name only"``, or the leader's display name for a sheet-level action.
    ``detail`` says in words what a sheet-level action changed; ``null`` on older rows and plain pick changes.
    """

    __tablename__ = "softres_change"
    __table_args__ = {"comment": "One logged change to a soft-reserves sheet or one of its entries."}

    sheet_id: Mapped[UUID] = mapped_column(ForeignKey("softres_sheet.id", ondelete="CASCADE"), index=True)
    action: Mapped[str] = mapped_column(String(20))
    character: Mapped[str | None] = mapped_column(Text, default=None)
    items_before: Mapped[list[int]] = mapped_column(JsonB, default=list)
    items_after: Mapped[list[int]] = mapped_column(JsonB, default=list)
    detail: Mapped[str | None] = mapped_column(Text, default=None)
    actor: Mapped[str] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTimeUTC(timezone=True), index=True)
