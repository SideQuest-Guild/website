"""Raid signups the bot posts in any Discord server it's in, and what each server's admins allow it to do."""

from datetime import datetime  # SQLAlchemy resolves Mapped[] annotations at runtime
from uuid import UUID  # SQLAlchemy resolves Mapped[] annotations at runtime

from advanced_alchemy.base import UUIDAuditBase
from advanced_alchemy.types import DateTimeUTC, JsonB
from sqlalchemy import BigInteger, Boolean, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column


class DiscordServer(UUIDAuditBase):
    """A Discord server with the bot in it: what the bot last reported about it, and its admins' settings.

    ``managers`` and ``organizers`` are Discord user ids as strings. Managers have Manage Server there and change the
    settings; organizers hold one of ``organizer_role_ids`` and may post signups. The bot works both out, so the site
    never needs to read a visitor's server list.
    """

    __tablename__ = "discord_server"
    __table_args__ = {"comment": "A Discord server the bot is in, and what its admins let the bot do there."}

    guild_id: Mapped[int] = mapped_column(BigInteger, unique=True, index=True)
    name: Mapped[str] = mapped_column(Text)
    icon_hash: Mapped[str | None] = mapped_column(Text, default=None)
    channels: Mapped[list[dict]] = mapped_column(JsonB, default=list)
    """Text channels the bot can post in, in server order: ``{"id": str, "name": str}``."""
    roles: Mapped[list[dict]] = mapped_column(JsonB, default=list)
    """Roles an admin can pick from, highest first: ``{"id": str, "name": str}``."""
    managers: Mapped[list[str]] = mapped_column(JsonB, default=list)
    organizers: Mapped[list[str]] = mapped_column(JsonB, default=list)
    seen_at: Mapped[datetime] = mapped_column(DateTimeUTC(timezone=True))
    """When the bot last reported it. It stops when the bot is removed."""

    signups_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    signup_channel_id: Mapped[int | None] = mapped_column(BigInteger, default=None)
    """The channel picked by default for a new signup."""
    organizer_role_ids: Mapped[list[str]] = mapped_column(JsonB, default=list)
    pull_reviews: Mapped[str] = mapped_column(String(10), default="chosen")
    """``off``, ``chosen`` (only raids whose signup asks for them) or ``all`` (every raid signed up there)."""
    pull_channel_id: Mapped[int | None] = mapped_column(BigInteger, default=None)
    """Where pull reviews go; ``null`` for the signup's own channel."""
    raids_page: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    """Whether anyone with its link may see a page of the server's upcoming raids. The link holds this row's ``id``, not
    ``guild_id``, which others can find out."""


class RaidSignup(UUIDAuditBase):
    """One raid signup post.

    Every change bumps ``version``. The bot posts or edits the message until ``posted_version`` catches up, so a
    change made on the site while the bot is down still lands.
    """

    __tablename__ = "raid_signup"
    __table_args__ = {"comment": "A raid signup posted to a Discord server."}

    guild_id: Mapped[int] = mapped_column(BigInteger, index=True)
    channel_id: Mapped[int] = mapped_column(BigInteger)
    message_id: Mapped[int | None] = mapped_column(BigInteger, default=None)
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, default="")
    raid: Mapped[str | None] = mapped_column(String(30), default=None)
    loot: Mapped[str] = mapped_column(String(10))
    """``softres`` (see ``softres_sheet_id``) or ``msos`` (main spec rolls first)."""
    softres_sheet_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("softres_sheet.id", ondelete="SET NULL"), index=True, default=None
    )
    starts_at: Mapped[datetime] = mapped_column(DateTimeUTC(timezone=True), index=True)
    duration_minutes: Mapped[int] = mapped_column(Integer)
    size: Mapped[int] = mapped_column(Integer)
    """Seats. Whoever signs up after they're taken goes to the bench."""
    max_tanks: Mapped[int | None] = mapped_column(Integer, default=None)
    max_healers: Mapped[int | None] = mapped_column(Integer, default=None)
    max_dps: Mapped[int | None] = mapped_column(Integer, default=None)
    """Seats per role, melee and ranged together; ``None`` for no limit of its own."""
    pull_reviews: Mapped[bool] = mapped_column(Boolean, default=False)
    reminder_minutes: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    """How long before the start everyone coming is pinged; 0 for never."""
    remind_at: Mapped[datetime | None] = mapped_column(DateTimeUTC(timezone=True), default=None)
    """When the next reminder is due. Cleared as the bot takes it, so it's never sent twice."""
    repeat_days: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    """Days until the next raid; 0 for a single one. It moves to the next signup when that one is made."""
    timezone: Mapped[str | None] = mapped_column(String(64), default=None)
    """The leader's IANA time zone, so a repeated raid keeps its local start time when the clocks change."""
    created_by: Mapped[int] = mapped_column(ForeignKey("member.id", ondelete="CASCADE"), index=True)
    leader_name: Mapped[str] = mapped_column(Text)
    closed: Mapped[bool] = mapped_column(Boolean, default=False)
    cancelled: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(Integer, default=1)
    posted_version: Mapped[int] = mapped_column(Integer, default=0)
    post_error: Mapped[str | None] = mapped_column(Text, default=None)
    """Why the bot couldn't post ``posted_version``, in words for the leader."""


class RaidSignupEntry(UUIDAuditBase):
    """One Discord user's answer. They need no account on the site."""

    __tablename__ = "raid_signup_entry"
    __table_args__ = (
        UniqueConstraint("signup_id", "discord_id", name="uq_raid_signup_entry_signup_user"),
        {"comment": "One person's answer on a raid signup."},
    )

    signup_id: Mapped[UUID] = mapped_column(ForeignKey("raid_signup.id", ondelete="CASCADE"), index=True)
    discord_id: Mapped[int] = mapped_column(BigInteger, index=True)
    name: Mapped[str] = mapped_column(Text)
    """Their name in that server when they answered."""
    status: Mapped[str] = mapped_column(String(10))
    role: Mapped[str | None] = mapped_column(String(10), default=None)
    wow_class: Mapped[str | None] = mapped_column(String(20), default=None)
    spec: Mapped[str | None] = mapped_column(String(20), default=None)
    number: Mapped[int] = mapped_column(Integer)
    """Their place in the order people answered; kept when they change their answer."""
    waiting_since: Mapped[datetime | None] = mapped_column(DateTimeUTC(timezone=True), default=None)
    """Set while they're on the bench only because every seat was taken. The longest waiting gets the next one."""
    wanted: Mapped[str | None] = mapped_column(String(10), default=None)
    """The answer they get along with a seat: ``going`` or ``late``."""
    tell_moved: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    """They were given a seat, or benched by the leader, and the bot hasn't pinged them about it yet."""
    held: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    """The leader put them on the bench, so only the leader can give them a seat."""


class RaidSignupAssistant(UUIDAuditBase):
    """Someone who helps run a signup: they move people, close signups and ping everyone, but don't change the raid."""

    __tablename__ = "raid_signup_assistant"
    __table_args__ = (
        UniqueConstraint("signup_id", "discord_id", name="uq_raid_signup_assistant_signup_user"),
        {"comment": "Who helps the leader run a raid signup."},
    )

    signup_id: Mapped[UUID] = mapped_column(ForeignKey("raid_signup.id", ondelete="CASCADE"), index=True)
    discord_id: Mapped[int] = mapped_column(BigInteger, index=True)
    name: Mapped[str] = mapped_column(Text)
    """Their name in that server when they were picked."""


class RaidSignupPull(UUIDAuditBase):
    """A pull review already posted for a signup, so it's never posted twice."""

    __tablename__ = "raid_signup_pull"
    __table_args__ = (
        UniqueConstraint("signup_id", "pull_id", name="uq_raid_signup_pull_signup_pull"),
        {"comment": "Pull reviews posted to the Discord server a raid signup is in."},
    )

    signup_id: Mapped[UUID] = mapped_column(ForeignKey("raid_signup.id", ondelete="CASCADE"), index=True)
    pull_id: Mapped[UUID] = mapped_column(ForeignKey("pull.id", ondelete="CASCADE"), index=True)
