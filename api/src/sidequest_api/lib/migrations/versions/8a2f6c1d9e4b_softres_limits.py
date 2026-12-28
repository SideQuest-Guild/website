"""Add soft-reserves limits and require-sign-in to softres_sheet.

Revision ID: 8a2f6c1d9e4b
Revises: 3f817b39da60
"""

import sqlalchemy as sa
from advanced_alchemy.types import JsonB
from alembic import op

revision = "8a2f6c1d9e4b"
down_revision = "3f817b39da60"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("softres_sheet", sa.Column("limits", JsonB, nullable=True))
    op.add_column("softres_sheet", sa.Column("require_sign_in", sa.Boolean(), nullable=False, server_default="false"))


def downgrade() -> None:
    op.drop_column("softres_sheet", "require_sign_in")
    op.drop_column("softres_sheet", "limits")
