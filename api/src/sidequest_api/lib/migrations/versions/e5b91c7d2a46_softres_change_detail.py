"""Describe what changed on sheet-level soft-reserve edits.

Revision ID: e5b91c7d2a46
Revises: d4c8a6f21b03
"""

import sqlalchemy as sa
from alembic import op

revision = "e5b91c7d2a46"
down_revision = "d4c8a6f21b03"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("softres_change", sa.Column("detail", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("softres_change", "detail")
