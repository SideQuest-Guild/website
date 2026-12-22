"""Print the editor's submitted Tavern note in issue one, preserving its News receipt and quiz."""

from datetime import date

import sqlalchemy as sa
from advanced_alchemy.types import JsonB
from alembic import op

revision = "64b37a2c6c8e"
down_revision = "7d61319a2c18"
branch_labels = None
depends_on = None


def upgrade() -> None:
    db = op.get_bind()
    editions = sa.table("herald_edition", sa.column("week", sa.Date), sa.column("issue", JsonB))
    entries = sa.table(
        "herald_entry",
        sa.column("id"),
        sa.column("member_id"),
        sa.column("week", sa.Date),
        sa.column("kind"),
        sa.column("value"),
        sa.column("featured", sa.Boolean),
    )
    members = sa.table(
        "member",
        sa.column("id"),
        sa.column("discord_id", sa.BigInteger),
        sa.column("guild_nick"),
        sa.column("global_name"),
        sa.column("username"),
        sa.column("is_guild_member", sa.Boolean),
        sa.column("roster_removed_at"),
    )
    week = date(2026, 12, 21)
    launch = editions.c.week == week
    issue = db.scalar(sa.select(editions.c.issue).where(launch).with_for_update())
    if not issue or issue["number"] != 1:
        return
    author = sa.func.coalesce(members.c.guild_nick, members.c.global_name, members.c.username)
    note = db.execute(
        sa.select(entries.c.id, entries.c.value, author)
        .join(members, members.c.id == entries.c.member_id)
        .where(
            entries.c.week == week,
            entries.c.kind == "quip",
            entries.c.member_id == 1,
            entries.c.featured.is_(False),
            members.c.is_guild_member.is_(True),
            members.c.roster_removed_at.is_(None),
            members.c.discord_id == 489485360645275650,
        )
        .with_for_update()
    ).one_or_none()
    if not note:
        return
    entry_id, value, byline = note
    title = "Overheard at the Tavern"
    column = next((s for s in issue["sections"] if s["title"] == title), None)
    if column is None:
        column = {"title": title, "lines": []}
        issue["sections"].insert(0, column)
    text = f"{value} — {byline}".replace("|", "¦").replace("@", "@\u200b")
    if not any(line["text"] == text for line in column["lines"]):
        column["lines"].append({"text": text, "url": ""})
        issue["revision"] = issue.get("revision", 1) + 1
        db.execute(editions.update().where(launch).values(issue=issue))
    db.execute(entries.update().where(entries.c.id == entry_id).values(featured=True))


def downgrade() -> None:
    """Keep the printed issue and its author's credit."""
