"""Group invitations, membership and member-owned lines for host checkout."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade():
    op.create_table(
        "dining_groups",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.func.gen_random_uuid()),
        sa.Column("host_id", sa.Uuid(), sa.ForeignKey("user_profiles.user_id"), nullable=False),
        sa.Column("restaurant_id", sa.String(64), sa.ForeignKey("restaurants.id"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.Column("staged_cart_id", sa.Uuid(), unique=True),
        sa.Column("invite_digest", sa.String(64), unique=True),
        sa.Column("invite_expires_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("id", "restaurant_id", name="uq_group_restaurant"),
        sa.ForeignKeyConstraint(
            ["staged_cart_id", "host_id", "restaurant_id"],
            ["carts.id", "carts.user_id", "carts.restaurant_id"],
        ),
        sa.CheckConstraint("closed_at >= created_at", name="ck_group_closure"),
        sa.CheckConstraint(
            "(invite_digest IS NULL) = (invite_expires_at IS NULL)", name="ck_group_invitation"
        ),
    )
    op.create_index("ix_dining_groups_host_id", "dining_groups", ["host_id"])
    op.create_index("ix_dining_groups_restaurant_id", "dining_groups", ["restaurant_id"])
    op.create_table(
        "group_members",
        sa.Column(
            "group_id",
            sa.Uuid(),
            sa.ForeignKey("dining_groups.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("user_profiles.user_id"), primary_key=True),
        sa.Column(
            "joined_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_group_members_user_id", "group_members", ["user_id"])
    op.create_table(
        "group_lines",
        sa.Column("group_id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), primary_key=True),
        sa.Column("dish_id", sa.String(64), primary_key=True),
        sa.Column("restaurant_id", sa.String(64), nullable=False),
        sa.Column("unit_price_paise", sa.BigInteger(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["group_id", "user_id"],
            ["group_members.group_id", "group_members.user_id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["dish_id", "restaurant_id"], ["dishes.id", "dishes.restaurant_id"]
        ),
        sa.ForeignKeyConstraint(
            ["group_id", "restaurant_id"], ["dining_groups.id", "dining_groups.restaurant_id"]
        ),
        sa.CheckConstraint("unit_price_paise > 0", name="ck_group_line_price"),
        sa.CheckConstraint("quantity BETWEEN 1 AND 99", name="ck_group_line_quantity"),
    )
    op.create_index("ix_group_lines_dish_id", "group_lines", ["dish_id"])


def downgrade():
    op.drop_table("group_lines")
    op.drop_table("group_members")
    op.drop_table("dining_groups")
