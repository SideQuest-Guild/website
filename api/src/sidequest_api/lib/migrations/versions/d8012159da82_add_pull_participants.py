"""Index players in new and historical combat logs for character history.

Revision ID: d8012159da82
Revises: 5e0d7c93ab14
"""

import gzip
import json
import re
import uuid
from datetime import UTC, datetime

import sqlalchemy as sa
from advanced_alchemy.types import GUID, DateTimeUTC
from alembic import op

revision = "d8012159da82"
down_revision = "5e0d7c93ab14"
branch_labels = None
depends_on = None


def upgrade() -> None:
    participants = op.create_table(
        "pull_participant",
        sa.Column("id", GUID(length=16), nullable=False),
        sa.Column("pull_id", GUID(length=16), nullable=False),
        sa.Column("guid", sa.Text(), nullable=False),
        sa.Column("blizzard_id", sa.BigInteger(), nullable=True),
        sa.Column("character_slug", sa.Text(), nullable=True),
        sa.Column("sa_orm_sentinel", sa.Integer(), nullable=True),
        sa.Column("created_at", DateTimeUTC(timezone=True), nullable=False),
        sa.Column("updated_at", DateTimeUTC(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["pull_id"], ["pull.id"], name=op.f("fk_pull_participant_pull_id_pull"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pull_participant")),
        sa.UniqueConstraint("pull_id", "guid", name="uq_pull_participant_pull_guid"),
        comment="One player's identity in one pull, for a character's appearance history.",
    )
    _backfill(op.get_bind(), participants)
    for column in ("pull_id", "blizzard_id", "character_slug"):
        op.create_index(op.f(f"ix_pull_participant_{column}"), "pull_participant", [column])


def downgrade() -> None:
    op.drop_table("pull_participant")


def _player_id(guid: str) -> int | None:
    try:
        number = int(guid.rsplit("-", 1)[-1], 16)
    except ValueError:
        return None
    return number if 0 < number < 2**63 else None


def _slug(name: str) -> str | None:
    # Old exports can have a realm after the surname. Never match just a first name.
    parts = name.strip().replace(" ", "-", 1).split("-", 2)
    key = "-".join(parts[:2]).lower()
    return key if re.fullmatch(r"[^\s/?#-]+-[^\s/?#-]+", key) else None


def _backfill(connection: sa.Connection, participants: sa.Table) -> None:
    pull = sa.table("pull", sa.column("id", GUID(length=16)), sa.column("payload_gz", sa.LargeBinary))
    # Bound memory even for a long season of raids with large position tracks.
    batch = sa.select(pull).order_by(pull.c.id).limit(50)
    query = batch
    now = datetime.now(UTC)
    while page := connection.execute(query).all():
        rows = []
        for pull_id, payload in page:
            players = {
                unit["guid"]: unit["name"]
                for unit in json.loads(gzip.decompress(payload))["units"]
                if unit["kind"] == "player" and unit["guid"].startswith("Player-")
            }
            for guid, name in players.items():
                rows.append(
                    {
                        "id": uuid.uuid4(),
                        "pull_id": pull_id,
                        "guid": guid,
                        "blizzard_id": _player_id(guid),
                        "character_slug": _slug(name) if name != guid else None,
                        "created_at": now,
                        "updated_at": now,
                    }
                )
        if rows:
            connection.execute(sa.insert(participants), rows)
        query = batch.where(pull.c.id > page[-1][0])
