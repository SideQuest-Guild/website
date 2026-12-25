"""Correct the launch issue's milestones without resending the paper or redrawing prizes."""

from datetime import date

import sqlalchemy as sa
from advanced_alchemy.types import JsonB
from alembic import op

revision = "3f817b39da60"
down_revision = "64b37a2c6c8e"
branch_labels = None
depends_on = None


def upgrade() -> None:
    editions = sa.table("herald_edition", sa.column("week", sa.Date), sa.column("issue", JsonB))
    characters = sa.table("battlenet_character", sa.column("slug", sa.Text), sa.column("in_roster", sa.Boolean))
    launch = editions.c.week == date(2026, 12, 21)
    connection = op.get_bind()
    issue = connection.scalar(sa.select(editions.c.issue).where(launch).with_for_update())
    if not issue:
        return
    for section in issue["sections"]:
        if section["title"] != "Milestones":
            continue
        lines = section["lines"]
        slugs = [line["text"].partition(" reached level ")[0].lower() for line in lines]
        removed = sa.select(characters.c.slug).where(characters.c.slug.in_(slugs), characters.c.in_roster.is_(False))
        departed = set(connection.scalars(removed))
        if not departed:
            return
        section["lines"] = [line for line, slug in zip(lines, slugs, strict=True) if slug not in departed]
        if not section["lines"]:
            issue["sections"].remove(section)
        issue["revision"] = issue.get("revision", 1) + 1
        connection.execute(editions.update().where(launch).values(issue=issue))
        return


def downgrade() -> None:
    """Do not restore retracted names on rollback."""
