"""Retract solo PUG credits and track the revision delivered to the original News message."""

from datetime import date

import sqlalchemy as sa
from advanced_alchemy.types import JsonB
from alembic import op

revision = "7d61319a2c18"
down_revision = "d4a6d1694b5e"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("herald_edition", sa.Column("news_revision", sa.Integer, nullable=False, server_default="1"))
    editions = sa.table("herald_edition", sa.column("week", sa.Date), sa.column("issue", JsonB))
    launch = editions.c.week == date(2026, 12, 21)
    connection = op.get_bind()
    issue = connection.scalar(sa.select(editions.c.issue).where(launch).with_for_update())
    if not issue:
        return
    retracted = [s for s in issue["sections"] if s["title"] in {"Boss Kills", "Closest Wipe"}]
    if not retracted:
        return
    if any(line["text"] == issue["headline"] for section in retracted for line in section["lines"]):
        issue["headline"] = issue["lesson"]["title"]
    issue["sections"] = [s for s in issue["sections"] if s not in retracted]
    issue["revision"] = issue.get("revision", 1) + 1
    connection.execute(editions.update().where(launch).values(issue=issue))


def downgrade() -> None:
    op.drop_column("herald_edition", "news_revision")
