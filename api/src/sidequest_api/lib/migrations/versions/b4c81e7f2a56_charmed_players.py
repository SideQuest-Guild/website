"""File players who were charmed during a pull as players again, and list them among its participants.

Companion before 0.18.1 took the hostile-pet flags the game gives them for the truth.

Revision ID: b4c81e7f2a56
Revises: a93d5f07c1be
"""

import gzip
import json
import re
import uuid
from datetime import UTC, datetime

import sqlalchemy as sa
from advanced_alchemy.types import GUID, DateTimeUTC
from alembic import op

from sidequest_api.lib.migrations.versions.a93d5f07c1be_character_trends import _alive_ms, _owner
from sidequest_api.lib.migrations.versions.d8012159da82_add_pull_participants import _player_id

revision = "b4c81e7f2a56"
down_revision = "a93d5f07c1be"
branch_labels = None
depends_on = None


def upgrade() -> None:
    _repair(op.get_bind())


def downgrade() -> None:
    """The corrected names are right either way."""


def _repair(connection: sa.Connection) -> None:
    pull = sa.table("pull", sa.column("id", GUID(length=16)), sa.column("payload_gz", sa.LargeBinary))
    participant = sa.table(
        "pull_participant",
        sa.column("id", GUID(length=16)),
        sa.column("pull_id", GUID(length=16)),
        sa.column("guid", sa.Text),
        sa.column("blizzard_id", sa.BigInteger),
        sa.column("character_slug", sa.Text),
        sa.column("damage", sa.BigInteger),
        sa.column("healing", sa.BigInteger),
        sa.column("alive_ms", sa.Integer),
        sa.column("created_at", DateTimeUTC(timezone=True)),
        sa.column("updated_at", DateTimeUTC(timezone=True)),
    )
    # Bound memory even for a long season of raids with large position tracks.
    batch = sa.select(pull).order_by(pull.c.id).limit(20)
    query = batch
    now = datetime.now(UTC)
    while page := connection.execute(query).all():
        for pull_id, payload in page:
            summary = json.loads(gzip.decompress(payload))
            units, totals = summary["units"], summary.get("totals") or []
            charmed = [
                index
                for index, unit in enumerate(units)
                if unit["kind"] == "pet" and unit["guid"].startswith("Player-")
            ]
            if not charmed:
                continue
            for index in charmed:
                name, *rest = units[index]["name"].split("-")
                units[index] |= {"kind": "player", "name": name, "owner": None}
                if len(rest) == 3 and rest[0]:
                    units[index]["surname"] = rest[0]
            rows = []
            for index in charmed:
                unit = units[index]
                slug = f"{unit['name']}-{unit.get('surname') or ''}".lower()
                own = [row for row in totals if _owner(units, row["unit"]) == index]
                rows.append(
                    {
                        "id": uuid.uuid4(),
                        "pull_id": pull_id,
                        "guid": unit["guid"],
                        "blizzard_id": _player_id(unit["guid"]),
                        "character_slug": slug if re.fullmatch(r"[^\s/?#-]+-[^\s/?#-]+", slug) else None,
                        "damage": sum(row["damage_done"] for row in own) if totals else None,
                        "healing": sum(row["healing_done"] for row in own) if totals else None,
                        "alive_ms": _alive_ms(summary, index),
                        "created_at": now,
                        "updated_at": now,
                    }
                )
            connection.execute(
                sa.update(pull)
                .where(pull.c.id == pull_id)
                .values(payload_gz=gzip.compress(json.dumps(summary).encode()))
            )
            connection.execute(sa.insert(participant), rows)
        query = batch.where(pull.c.id > page[-1][0])
