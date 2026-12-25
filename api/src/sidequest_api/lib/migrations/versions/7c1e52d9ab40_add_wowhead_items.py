"""Keep Wowhead's name and icon for each item worn in a raid report.

Revision ID: 7c1e52d9ab40
Revises: d8012159da82
"""

import sqlalchemy as sa
from advanced_alchemy.types import GUID, DateTimeUTC
from alembic import op

revision = "7c1e52d9ab40"
down_revision = "d8012159da82"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "wowhead_item",
        sa.Column("id", GUID(length=16), nullable=False),
        sa.Column("item_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.Text(), nullable=True),
        sa.Column("quality", sa.String(length=20), nullable=False),
        sa.Column("icon", sa.Text(), nullable=True),
        sa.Column("asked_at", DateTimeUTC(timezone=True), nullable=False),
        sa.Column("sa_orm_sentinel", sa.Integer(), nullable=True),
        sa.Column("created_at", DateTimeUTC(timezone=True), nullable=False),
        sa.Column("updated_at", DateTimeUTC(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_wowhead_item")),
        comment="Wowhead's name, quality and icon for an item, asked once. A null name: Wowhead has no such item.",
    )
    op.create_index(op.f("ix_wowhead_item_item_id"), "wowhead_item", ["item_id"], unique=True)


def downgrade() -> None:
    op.drop_table("wowhead_item")
