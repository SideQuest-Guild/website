"""Raid signups in any Discord server with the bot, and each server's settings.

Revision ID: c5e93a1b7d40
Revises: b4c81e7f2a56
"""

import sqlalchemy as sa
from advanced_alchemy.types import GUID, DateTimeUTC, JsonB
from alembic import op

revision = "c5e93a1b7d40"
down_revision = "b4c81e7f2a56"
branch_labels = None
depends_on = None


def _audit_columns() -> list[sa.Column]:
    return [
        sa.Column("sa_orm_sentinel", sa.Integer(), nullable=True),
        sa.Column("created_at", DateTimeUTC(timezone=True), nullable=False),
        sa.Column("updated_at", DateTimeUTC(timezone=True), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "discord_server",
        sa.Column("id", GUID(length=16), nullable=False),
        sa.Column("guild_id", sa.BigInteger(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("icon_hash", sa.Text(), nullable=True),
        sa.Column("channels", JsonB, nullable=False),
        sa.Column("roles", JsonB, nullable=False),
        sa.Column("managers", JsonB, nullable=False),
        sa.Column("organizers", JsonB, nullable=False),
        sa.Column("seen_at", DateTimeUTC(timezone=True), nullable=False),
        sa.Column("signups_enabled", sa.Boolean(), nullable=False),
        sa.Column("signup_channel_id", sa.BigInteger(), nullable=True),
        sa.Column("organizer_role_ids", JsonB, nullable=False),
        sa.Column("pull_reviews", sa.String(length=10), nullable=False),
        sa.Column("pull_channel_id", sa.BigInteger(), nullable=True),
        *_audit_columns(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_discord_server")),
        comment="A Discord server the bot is in, and what its admins let the bot do there.",
    )
    op.create_index(op.f("ix_discord_server_guild_id"), "discord_server", ["guild_id"], unique=True)

    op.create_table(
        "raid_signup",
        sa.Column("id", GUID(length=16), nullable=False),
        sa.Column("guild_id", sa.BigInteger(), nullable=False),
        sa.Column("channel_id", sa.BigInteger(), nullable=False),
        sa.Column("message_id", sa.BigInteger(), nullable=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("raid", sa.String(length=30), nullable=True),
        sa.Column("loot", sa.String(length=10), nullable=False),
        sa.Column("softres_sheet_id", GUID(length=16), nullable=True),
        sa.Column("starts_at", DateTimeUTC(timezone=True), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("pull_reviews", sa.Boolean(), nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=False),
        sa.Column("leader_name", sa.Text(), nullable=False),
        sa.Column("closed", sa.Boolean(), nullable=False),
        sa.Column("cancelled", sa.Boolean(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("posted_version", sa.Integer(), nullable=False),
        sa.Column("post_error", sa.Text(), nullable=True),
        *_audit_columns(),
        sa.ForeignKeyConstraint(
            ["softres_sheet_id"],
            ["softres_sheet.id"],
            name=op.f("fk_raid_signup_softres_sheet_id_softres_sheet"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["member.id"], name=op.f("fk_raid_signup_created_by_member"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_raid_signup")),
        comment="A raid signup posted to a Discord server.",
    )
    for column in ("guild_id", "softres_sheet_id", "starts_at", "created_by"):
        op.create_index(op.f(f"ix_raid_signup_{column}"), "raid_signup", [column])

    op.create_table(
        "raid_signup_entry",
        sa.Column("id", GUID(length=16), nullable=False),
        sa.Column("signup_id", GUID(length=16), nullable=False),
        sa.Column("discord_id", sa.BigInteger(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("role", sa.String(length=10), nullable=True),
        sa.Column("wow_class", sa.String(length=20), nullable=True),
        sa.Column("spec", sa.String(length=20), nullable=True),
        sa.Column("number", sa.Integer(), nullable=False),
        *_audit_columns(),
        sa.ForeignKeyConstraint(
            ["signup_id"],
            ["raid_signup.id"],
            name=op.f("fk_raid_signup_entry_signup_id_raid_signup"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_raid_signup_entry")),
        sa.UniqueConstraint("signup_id", "discord_id", name="uq_raid_signup_entry_signup_user"),
        comment="One person's answer on a raid signup.",
    )
    for column in ("signup_id", "discord_id"):
        op.create_index(op.f(f"ix_raid_signup_entry_{column}"), "raid_signup_entry", [column])

    op.create_table(
        "raid_signup_pull",
        sa.Column("id", GUID(length=16), nullable=False),
        sa.Column("signup_id", GUID(length=16), nullable=False),
        sa.Column("pull_id", GUID(length=16), nullable=False),
        *_audit_columns(),
        sa.ForeignKeyConstraint(
            ["signup_id"],
            ["raid_signup.id"],
            name=op.f("fk_raid_signup_pull_signup_id_raid_signup"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["pull_id"], ["pull.id"], name=op.f("fk_raid_signup_pull_pull_id_pull"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_raid_signup_pull")),
        sa.UniqueConstraint("signup_id", "pull_id", name="uq_raid_signup_pull_signup_pull"),
        comment="Pull reviews posted to the Discord server a raid signup is in.",
    )
    for column in ("signup_id", "pull_id"):
        op.create_index(op.f(f"ix_raid_signup_pull_{column}"), "raid_signup_pull", [column])


def downgrade() -> None:
    op.drop_table("raid_signup_pull")
    op.drop_table("raid_signup_entry")
    op.drop_table("raid_signup")
    op.drop_table("discord_server")
