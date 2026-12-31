"""A page of each Discord server's upcoming raids, which its admins can turn off.

Revision ID: b9d35f7082c4
Revises: a8c42e6f91b3
"""

import sqlalchemy as sa
from alembic import op

revision = "b9d35f7082c4"
down_revision = "a8c42e6f91b3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("discord_server", sa.Column("raids_page", sa.Boolean(), server_default="true", nullable=False))


def downgrade() -> None:
    op.drop_column("discord_server", "raids_page")
