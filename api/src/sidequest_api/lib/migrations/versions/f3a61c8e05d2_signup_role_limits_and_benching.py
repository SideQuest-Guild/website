"""Seats per role on raid signups, and people the raid leader benched.

Revision ID: f3a61c8e05d2
Revises: d7f20b94c6e1
"""

import sqlalchemy as sa
from alembic import op

revision = "f3a61c8e05d2"
down_revision = "d7f20b94c6e1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for column in ("max_tanks", "max_healers", "max_dps"):
        op.add_column("raid_signup", sa.Column(column, sa.Integer(), nullable=True))
    op.add_column("raid_signup_entry", sa.Column("held", sa.Boolean(), nullable=False, server_default=sa.text("false")))


def downgrade() -> None:
    op.drop_column("raid_signup_entry", "held")
    for column in ("max_dps", "max_healers", "max_tanks"):
        op.drop_column("raid_signup", column)
