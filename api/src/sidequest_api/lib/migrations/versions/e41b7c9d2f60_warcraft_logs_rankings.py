"""Keep Warcraft Logs' answers about a character for half a day.

Revision ID: e41b7c9d2f60
Revises: c7d2f18a53ee
"""

import sqlalchemy as sa
from advanced_alchemy.types import GUID, DateTimeUTC, JsonB
from alembic import op

revision = "e41b7c9d2f60"
down_revision = "c7d2f18a53ee"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "wcl_ranking",
        sa.Column("id", GUID(length=16), nullable=False),
        sa.Column("slug", sa.Text(), nullable=False),
        sa.Column("scope", sa.String(length=32), nullable=False),
        sa.Column("answer", JsonB(), nullable=True),
        sa.Column("asked_at", DateTimeUTC(timezone=True), nullable=False),
        sa.Column("sa_orm_sentinel", sa.Integer(), nullable=True),
        sa.Column("created_at", DateTimeUTC(timezone=True), nullable=False),
        sa.Column("updated_at", DateTimeUTC(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_wcl_ranking")),
        sa.UniqueConstraint("slug", "scope", name="uq_wcl_ranking_slug_scope"),
        comment="Warcraft Logs' rankings for a character. A null answer: it has no such character.",
    )


def downgrade() -> None:
    op.drop_table("wcl_ranking")
