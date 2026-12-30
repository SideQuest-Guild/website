"""Keep what every player did in a pull beside their name, for the trends on a character's page.

Revision ID: a93d5f07c1be
Revises: e41b7c9d2f60
"""

import gzip
import json

import sqlalchemy as sa
from advanced_alchemy.types import GUID
from alembic import op

revision = "a93d5f07c1be"
down_revision = "e41b7c9d2f60"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("pull_participant", sa.Column("damage", sa.BigInteger(), nullable=True))
    op.add_column("pull_participant", sa.Column("healing", sa.BigInteger(), nullable=True))
    op.add_column("pull_participant", sa.Column("alive_ms", sa.Integer(), nullable=True))
    _backfill(op.get_bind())


def downgrade() -> None:
    for column in ("alive_ms", "healing", "damage"):
        op.drop_column("pull_participant", column)


def _owner(units: list[dict], index: int) -> int | None:
    for _ in units:
        if not 0 <= index < len(units):
            break
        if units[index].get("owner") is None:
            return index if units[index]["kind"] == "player" else None
        index = units[index]["owner"]
    return None


def _alive_ms(summary: dict, unit: int) -> int:
    fight = summary["encounter"]["fight_ms"]
    deaths = sorted(min(death["t"], fight) for death in summary.get("deaths") or () if death["unit"] == unit)
    seen = [int(row[0]) for row in summary["tracks"].get("units", {}).get(str(unit), ()) if row[3] > 0]
    seen += [cast["t"] for cast in summary.get("player_casts") or () if cast["unit"] == unit]
    alive, since = 0, 0
    for died in deaths:
        if died < since:
            continue
        alive += died - since
        # Seen again this long after dying: brought back.
        back = min((t for t in seen if t > died + 1500), default=None)
        if back is None:
            return alive
        since = min(back, fight)
    return alive + fight - since


def _backfill(connection: sa.Connection) -> None:
    pull = sa.table("pull", sa.column("id", GUID(length=16)), sa.column("payload_gz", sa.LargeBinary))
    participant = sa.table(
        "pull_participant",
        sa.column("pull_id", GUID(length=16)),
        sa.column("guid", sa.Text),
        sa.column("damage", sa.BigInteger),
        sa.column("healing", sa.BigInteger),
        sa.column("alive_ms", sa.Integer),
    )
    update = (
        sa.update(participant)
        .where(participant.c.pull_id == sa.bindparam("in_pull"), participant.c.guid == sa.bindparam("who"))
        .values(damage=sa.bindparam("did"), healing=sa.bindparam("healed"), alive_ms=sa.bindparam("alive"))
    )
    # Bound memory even for a long season of raids with large position tracks.
    batch = sa.select(pull).order_by(pull.c.id).limit(20)
    query = batch
    while page := connection.execute(query).all():
        rows = []
        for pull_id, payload in page:
            summary = json.loads(gzip.decompress(payload))
            units, totals = summary["units"], summary.get("totals") or []
            done: dict[int | None, list[int]] = {}
            for row in totals:
                sums = done.setdefault(_owner(units, row["unit"]), [0, 0])
                sums[0] += row["damage_done"]
                sums[1] += row["healing_done"]
            for index, unit in enumerate(units):
                if unit["kind"] == "player" and unit["guid"].startswith("Player-"):
                    damage, healing = done.get(index, (0, 0)) if totals else (None, None)
                    rows.append(
                        {
                            "in_pull": pull_id,
                            "who": unit["guid"],
                            "did": damage,
                            "healed": healing,
                            "alive": _alive_ms(summary, index),
                        }
                    )
        if rows:
            connection.execute(update, rows)
        query = batch.where(pull.c.id > page[-1][0])
