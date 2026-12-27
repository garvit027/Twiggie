"""Conversation state and short-lived turn ownership."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade():
    op.add_column(
        "conversations", sa.Column("state", sa.JSON(), nullable=False, server_default="{}")
    )
    op.add_column("conversations", sa.Column("turn_id", sa.Uuid()))
    op.add_column("conversations", sa.Column("busy_until", sa.DateTime(timezone=True)))


def downgrade():
    for name in ("busy_until", "turn_id", "state"):
        op.drop_column("conversations", name)
