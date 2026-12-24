"""Separate pickup attempts from guild nights and their Discord posts."""

import sqlalchemy as sa
from alembic import op

revision = "a914d1f276c8"
down_revision = "64b37a2c6c8e"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("pull", sa.Column("pug", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    # Do not turn unlisted pickup logs into guild announcements on downgrade.
    if op.get_bind().scalar(sa.text("SELECT 1 FROM pull WHERE pug LIMIT 1")):
        raise RuntimeError("Archive pickup runs before removing their visibility scope.")
    op.drop_column("pull", "pug")
