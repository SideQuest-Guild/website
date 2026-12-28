"""Let a soft-reserves sheet stay out of the guild's past raids.

Revision ID: b5c1e07f42d9
Revises: 8a2f6c1d9e4b
"""

import sqlalchemy as sa
from alembic import op

revision = "b5c1e07f42d9"
down_revision = "8a2f6c1d9e4b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("softres_sheet", sa.Column("unlisted", sa.Boolean(), nullable=False, server_default="false"))


def downgrade() -> None:
    op.drop_column("softres_sheet", "unlisted")
