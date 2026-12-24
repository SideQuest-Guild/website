"""Track each soft-reserves sheet's last accepted SideQuest addon `SQR1:` return (seq, generation, fingerprint).

Revision ID: d4c8a6f21b03
Revises: b2e7f4a9c1d6
"""

import sqlalchemy as sa
from advanced_alchemy.types import DateTimeUTC
from alembic import op

revision = "d4c8a6f21b03"
down_revision = "b2e7f4a9c1d6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("softres_sheet", sa.Column("addon_seq", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("softres_sheet", sa.Column("addon_generated_at", DateTimeUTC(timezone=True), nullable=True))
    op.add_column("softres_sheet", sa.Column("addon_fingerprint", sa.String(length=64), nullable=True))
    op.add_column("softres_sheet", sa.Column("addon_payload_hash", sa.String(length=64), nullable=True))


def downgrade() -> None:
    op.drop_column("softres_sheet", "addon_payload_hash")
    op.drop_column("softres_sheet", "addon_fingerprint")
    op.drop_column("softres_sheet", "addon_generated_at")
    op.drop_column("softres_sheet", "addon_seq")
