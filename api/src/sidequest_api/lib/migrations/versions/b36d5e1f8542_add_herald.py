"""Archive published Herald editions and record reader entries and source notes."""

import sqlalchemy as sa
from advanced_alchemy.types import DateTimeUTC, JsonB
from alembic import op

revision = "b36d5e1f8542"
down_revision = ("1b829fc8d573", "9c363c8450aa")
branch_labels = None
depends_on = None


def _identity() -> list[sa.Column]:
    return [
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), primary_key=True),
        sa.Column("created_at", DateTimeUTC(timezone=True), nullable=False),
        sa.Column("updated_at", DateTimeUTC(timezone=True), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "herald_edition",
        *_identity(),
        sa.Column("week", sa.Date, nullable=False, unique=True),
        sa.Column("draft", JsonB, nullable=False),
        sa.Column("issue", JsonB),
        sa.Column("solution", sa.Integer),
        sa.Column("message_id", sa.String(20)),
        sa.Column("preview_id", sa.String(20)),
    )
    op.create_table(
        "herald_entry",
        *_identity(),
        sa.Column("week", sa.Date, sa.ForeignKey("herald_edition.week"), nullable=False),
        sa.Column(
            "member_id", sa.BigInteger, sa.ForeignKey("member.id", ondelete="CASCADE"), nullable=False, index=True
        ),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("value", sa.Text, nullable=False),
        sa.Column("correct", sa.Boolean, nullable=False),
        sa.Column("featured", sa.Boolean, nullable=False),
        sa.UniqueConstraint("week", "member_id", "kind"),
    )
    op.create_table(
        "herald_change",
        *_identity(),
        sa.Column("fingerprint", sa.String(64), unique=True, nullable=False),
        sa.Column("category", sa.String(20), nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("url", sa.Text, nullable=False),
        sa.Column("published_at", DateTimeUTC(timezone=True), index=True, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("herald_change")
    op.drop_table("herald_entry")
    op.drop_table("herald_edition")
