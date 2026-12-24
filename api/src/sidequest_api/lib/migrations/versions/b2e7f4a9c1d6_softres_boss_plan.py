"""Store each soft-reserves sheet's optional boss run plan (reorder/skip without losing picks).

Revision ID: b2e7f4a9c1d6
Revises: a914d1f276c8
"""

from advanced_alchemy.types import JsonB
from alembic import op
from sqlalchemy import Column

revision = "b2e7f4a9c1d6"
down_revision = "a914d1f276c8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("softres_sheet", Column("boss_plan", JsonB, nullable=True))


def downgrade() -> None:
    op.drop_column("softres_sheet", "boss_plan")
