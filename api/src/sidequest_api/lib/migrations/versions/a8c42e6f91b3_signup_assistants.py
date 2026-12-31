"""People who help run a raid signup.

Revision ID: a8c42e6f91b3
Revises: f3a61c8e05d2
"""

import sqlalchemy as sa
from advanced_alchemy.types import GUID, DateTimeUTC
from alembic import op

revision = "a8c42e6f91b3"
down_revision = "f3a61c8e05d2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "raid_signup_assistant",
        sa.Column("id", GUID(length=16), nullable=False),
        sa.Column("signup_id", GUID(length=16), nullable=False),
        sa.Column("discord_id", sa.BigInteger(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("sa_orm_sentinel", sa.Integer(), nullable=True),
        sa.Column("created_at", DateTimeUTC(timezone=True), nullable=False),
        sa.Column("updated_at", DateTimeUTC(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["signup_id"],
            ["raid_signup.id"],
            name=op.f("fk_raid_signup_assistant_signup_id_raid_signup"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_raid_signup_assistant")),
        sa.UniqueConstraint("signup_id", "discord_id", name="uq_raid_signup_assistant_signup_user"),
        comment="Who helps the leader run a raid signup.",
    )
    for column in ("signup_id", "discord_id"):
        op.create_index(op.f(f"ix_raid_signup_assistant_{column}"), "raid_signup_assistant", [column])


def downgrade() -> None:
    op.drop_table("raid_signup_assistant")
