"""Track officer recognition separately from public milestone announcements.

Revision ID: 1b829fc8d573
Revises: 75417cab5a10
"""

import sqlalchemy as sa
from advanced_alchemy.types import JsonB
from alembic import op

revision = "1b829fc8d573"
down_revision = "75417cab5a10"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("battlenet_character", sa.Column("officer_recognition", JsonB, nullable=True))


def downgrade() -> None:
    op.drop_column("battlenet_character", "officer_recognition")
