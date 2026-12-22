"""Store the defeated bosses on each soft-reserves sheet.

Revision ID: 9c363c8450aa
Revises: 75417cab5a10
"""

import sqlalchemy as sa
from advanced_alchemy.types import JsonB
from alembic import op

revision = "9c363c8450aa"
down_revision = "75417cab5a10"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("softres_sheet", sa.Column("downed_bosses", JsonB, nullable=False, server_default="[]"))


def downgrade() -> None:
    op.drop_column("softres_sheet", "downed_bosses")
