"""Let a soft-reserves sheet's creator share running it with a code.

Revision ID: c9e4a7b2d518
Revises: b7d3e2f4a915
"""

import sqlalchemy as sa
from advanced_alchemy.types import GUID, DateTimeUTC
from alembic import op

revision = "c9e4a7b2d518"
down_revision = "b7d3e2f4a915"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("softres_sheet", sa.Column("helper_code", sa.String(length=8), nullable=True))
    op.create_table(
        "softres_helper",
        sa.Column("id", GUID(length=16), nullable=False),
        sa.Column("sheet_id", GUID(length=16), nullable=False),
        sa.Column("member_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False),
        sa.Column("sa_orm_sentinel", sa.Integer(), nullable=True),
        sa.Column("created_at", DateTimeUTC(timezone=True), nullable=False),
        sa.Column("updated_at", DateTimeUTC(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["member_id"], ["member.id"], name="fk_softres_helper_member_id_member", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["sheet_id"], ["softres_sheet.id"], name="fk_softres_helper_sheet_id_softres_sheet", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_softres_helper"),
        sa.UniqueConstraint("sheet_id", "member_id", name="uq_softres_helper_sheet_member"),
        comment="Who may help run a soft-reserves sheet, besides its creator and officers.",
    )
    op.create_index("ix_softres_helper_sheet_id", "softres_helper", ["sheet_id"])
    op.create_index("ix_softres_helper_member_id", "softres_helper", ["member_id"])


def downgrade() -> None:
    op.drop_table("softres_helper")
    op.drop_column("softres_sheet", "helper_code")
