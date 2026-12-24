"""Move raids that were mostly people outside the guild to their uploaders' pickup lists.

New uploads are sorted as they arrive (``domain/pulls/pickup.py``); this is the same rule for the ones already here,
kept as its own copy because a migration must not change when the app does.
"""

import gzip
import json

import sqlalchemy as sa
from alembic import op

revision = "5e0d7c93ab14"
down_revision = "c9e4a7b2d518"
branch_labels = None
depends_on = None

RAIDS = ("onyxia's lair", "hyjal summit", "barrow deeps")

pull = sa.table(
    "pull",
    sa.column("id"),
    sa.column("pug", sa.Boolean),
    sa.column("zone", sa.Text),
    sa.column("started_at"),
    sa.column("uploaded_by"),
    sa.column("review_status", sa.Text),
    sa.column("payload_gz", sa.LargeBinary),
)
character = sa.table(
    "battlenet_character",
    sa.column("slug", sa.Text),
    sa.column("blizzard_id", sa.BigInteger),
    sa.column("in_roster", sa.Boolean),
    sa.column("left_roster_at"),
)


def is_pickup(connection: sa.Connection, payload: bytes, started_at: object) -> bool:
    units = json.loads(gzip.decompress(payload)).get("units", [])
    ids, names = {}, {}
    for unit in units:
        if unit["kind"] != "player" or not unit["guid"].startswith("Player-"):
            continue
        names["-".join(unit["name"].replace(" ", "-", 1).split("-")[:2]).lower()] = unit["guid"]
        try:
            ids[int(unit["guid"].rsplit("-", 1)[-1], 16)] = unit["guid"]
        except ValueError:
            continue
    rows = connection.execute(
        sa.select(character.c.blizzard_id, character.c.slug).where(
            sa.or_(character.c.blizzard_id.in_(list(ids)), character.c.slug.in_(list(names))),
            sa.or_(character.c.in_roster.is_(True), character.c.left_roster_at > started_at),
        )
    )
    guildies = {guid for number, slug in rows for guid in (ids.get(number), names.get(slug)) if guid}
    return 0 < len(guildies) < len(set(names.values())) / 2


def sort_pickups(connection: sa.Connection) -> int:
    candidates = connection.execute(
        sa.select(pull.c.id, pull.c.started_at).where(
            pull.c.pug.is_(False),
            pull.c.uploaded_by.is_not(None),
            sa.func.replace(sa.func.lower(sa.func.trim(pull.c.zone)), "the ", "").in_(RAIDS),
        )
    ).all()
    moved = []
    for uid, started_at in candidates:
        payload = connection.scalar(sa.select(pull.c.payload_gz).where(pull.c.id == uid))
        if is_pickup(connection, payload, started_at):
            moved.append(uid)
    for uid in moved:
        connection.execute(pull.update().where(pull.c.id == uid).values(pug=True))
        connection.execute(
            pull.update().where(pull.c.id == uid, pull.c.review_status == "pending").values(review_status="skipped")
        )
    return len(moved)


def upgrade() -> None:
    sort_pickups(op.get_bind())


def downgrade() -> None:
    # Which pulls were moved isn't recorded, and putting pickup runs back in the guild's list would publish them.
    pass
