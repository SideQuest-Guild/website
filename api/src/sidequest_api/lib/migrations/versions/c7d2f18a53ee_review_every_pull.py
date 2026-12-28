"""Give every pull the coach's notes, including the pickup runs that used to go without.

Revision ID: c7d2f18a53ee
Revises: b5c1e07f42d9
"""

import sqlalchemy as sa
from alembic import op

revision = "c7d2f18a53ee"
down_revision = "b5c1e07f42d9"
branch_labels = None
depends_on = None

pull = sa.table("pull", sa.column("review_status", sa.Text))


def queue_reviews(connection: sa.Connection) -> int:
    """Pulls that were skipped, or whose notes failed. The bot works through old ones between new pulls."""
    waiting = pull.update().where(pull.c.review_status.in_(("skipped", "failed"))).values(review_status="pending")
    return connection.execute(waiting).rowcount


def upgrade() -> None:
    queue_reviews(op.get_bind())


def downgrade() -> None:
    # Which pulls were skipped isn't recorded, and their notes can stay.
    pass
