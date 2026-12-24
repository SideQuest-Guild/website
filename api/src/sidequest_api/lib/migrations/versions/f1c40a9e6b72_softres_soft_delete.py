"""Keep deleted soft-reserves sheets restorable for a while.

Revision ID: f1c40a9e6b72
Revises: e5b91c7d2a46
"""

import sqlalchemy as sa
from advanced_alchemy.types import DateTimeUTC
from alembic import op

revision = "f1c40a9e6b72"
down_revision = "e5b91c7d2a46"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("softres_sheet", sa.Column("deleted_at", DateTimeUTC(timezone=True), nullable=True))
    op.add_column("softres_sheet", sa.Column("deleted_by", sa.Text(), nullable=True))
    op.create_index("ix_softres_sheet_deleted_at", "softres_sheet", ["deleted_at"])


def downgrade() -> None:
    # Older code would show deleted sheets again.
    op.execute(sa.text("DELETE FROM softres_sheet WHERE deleted_at IS NOT NULL"))
    op.drop_index("ix_softres_sheet_deleted_at", table_name="softres_sheet")
    op.drop_column("softres_sheet", "deleted_by")
    op.drop_column("softres_sheet", "deleted_at")
