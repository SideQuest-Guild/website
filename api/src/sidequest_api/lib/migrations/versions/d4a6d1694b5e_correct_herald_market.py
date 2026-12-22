"""Retract the launch issue's unsupported market figures without replaying publication."""

from datetime import date

import sqlalchemy as sa
from advanced_alchemy.types import JsonB
from alembic import op

revision = "d4a6d1694b5e"
down_revision = "b36d5e1f8542"
branch_labels = None
depends_on = None


def upgrade() -> None:
    editions = sa.table("herald_edition", sa.column("week", sa.Date), sa.column("issue", JsonB))
    launch = editions.c.week == date(2026, 12, 21)
    connection = op.get_bind()
    issue = connection.scalar(sa.select(editions.c.issue).where(launch))
    if not issue:
        return
    for section in issue["sections"]:
        if section["title"] == "Berkshire Market" and any("typical price" in line["text"] for line in section["lines"]):
            section["lines"] = [
                {
                    "text": "Correction: We withdrew three price changes. We compared two days of listings, "
                    "not two weeks of prices.",
                    "url": "",
                }
            ]
            issue["revision"] = issue.get("revision", 1) + 1
            connection.execute(editions.update().where(launch).values(issue=issue))
            return


def downgrade() -> None:
    """Rolling back the code must not republish the retracted figures."""
