"""Raid signup reminders, repeating raids, and who's waiting for a seat.

Revision ID: d7f20b94c6e1
Revises: c5e93a1b7d40
"""

import sqlalchemy as sa
from advanced_alchemy.types import DateTimeUTC
from alembic import op

revision = "d7f20b94c6e1"
down_revision = "c5e93a1b7d40"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("raid_signup", sa.Column("reminder_minutes", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("raid_signup", sa.Column("remind_at", DateTimeUTC(timezone=True), nullable=True))
    op.add_column("raid_signup", sa.Column("repeat_days", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("raid_signup", sa.Column("timezone", sa.String(length=64), nullable=True))
    op.add_column("raid_signup_entry", sa.Column("waiting_since", DateTimeUTC(timezone=True), nullable=True))
    op.add_column("raid_signup_entry", sa.Column("wanted", sa.String(length=10), nullable=True))
    op.add_column(
        "raid_signup_entry", sa.Column("tell_moved", sa.Boolean(), nullable=False, server_default=sa.text("false"))
    )


def downgrade() -> None:
    for column in ("tell_moved", "wanted", "waiting_since"):
        op.drop_column("raid_signup_entry", column)
    for column in ("timezone", "repeat_days", "remind_at", "reminder_minutes"):
        op.drop_column("raid_signup", column)
