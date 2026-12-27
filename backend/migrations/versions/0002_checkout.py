"""Checkout capabilities and conservative catalogue declarations."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade():
    op.add_column(
        "dishes", sa.Column("available", sa.Boolean(), nullable=False, server_default="true")
    )
    op.add_column("dishes", sa.Column("allergen_count", sa.SmallInteger()))
    op.add_column("carts", sa.Column("budget_paise", sa.BigInteger()))
    op.add_column("cart_items", sa.Column("unit_price_paise", sa.BigInteger()))
    table = "order_confirmations"
    op.add_column(table, sa.Column("secret_digest", sa.String(64)))
    op.create_unique_constraint("uq_confirmation_digest", table, ["secret_digest"])
    op.add_column(table, sa.Column("fingerprint", sa.String(64)))
    op.add_column(table, sa.Column("constraints", sa.JSON()))
    op.add_column(
        table, sa.Column("second_stage", sa.Boolean(), nullable=False, server_default=sa.false())
    )


def downgrade():
    for name in ("second_stage", "constraints", "fingerprint", "secret_digest"):
        op.drop_column("order_confirmations", name)
    op.drop_column("cart_items", "unit_price_paise")
    op.drop_column("carts", "budget_paise")
    op.drop_column("dishes", "allergen_count")
    op.drop_column("dishes", "available")
