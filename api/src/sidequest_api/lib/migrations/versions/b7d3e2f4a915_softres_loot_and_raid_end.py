"""Keep a soft-reserves sheet's loot log and when its raid ended.

Revision ID: b7d3e2f4a915
Revises: f1c40a9e6b72
"""

import sqlalchemy as sa
from advanced_alchemy.types import DateTimeUTC, JsonB
from alembic import op

revision = "b7d3e2f4a915"
down_revision = "f1c40a9e6b72"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("softres_sheet", sa.Column("loot", JsonB, server_default="[]", nullable=False))
    op.add_column("softres_sheet", sa.Column("loot_by", sa.BigInteger(), nullable=True))
    op.create_foreign_key(
        "fk_softres_sheet_loot_by_member", "softres_sheet", "member", ["loot_by"], ["id"], ondelete="SET NULL"
    )
    op.add_column("softres_sheet", sa.Column("ended_at", DateTimeUTC(timezone=True), nullable=True))
    op.add_column("softres_sheet", sa.Column("addon_ended_at", DateTimeUTC(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("softres_sheet", "addon_ended_at")
    op.drop_column("softres_sheet", "ended_at")
    op.drop_constraint("fk_softres_sheet_loot_by_member", "softres_sheet", type_="foreignkey")
    op.drop_column("softres_sheet", "loot_by")
    op.drop_column("softres_sheet", "loot")
