"""Keep a rolling posting window for terminal charts across API workers.

Revision ID: 75417cab5a10
Revises: 96ff11296bea
"""

import sqlalchemy as sa
from advanced_alchemy.types import JsonB
from alembic import op

revision = "75417cab5a10"
down_revision = "96ff11296bea"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("guild_config", sa.Column("terminal_posts", JsonB, nullable=True))


def downgrade() -> None:
    op.drop_column("guild_config", "terminal_posts")
