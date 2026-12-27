"""Create catalogue and application schema

Revision ID: 0001
Revises:
Create Date: 2026-12-21 12:31:42.589179

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "allergens",
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.CheckConstraint("name ~ '^[a-z]+(_[a-z]+)*$'", name="ck_allergen_name"),
        sa.PrimaryKeyConstraint("name"),
    )
    op.create_table(
        "cities",
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.CheckConstraint("btrim(name) <> ''", name="ck_city_name"),
        sa.PrimaryKeyConstraint("name"),
    )
    op.create_table(
        "cuisines",
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.CheckConstraint("btrim(name) <> ''", name="ck_cuisine_name"),
        sa.PrimaryKeyConstraint("name"),
    )
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("is_evaluation", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=True),
        sa.Column("password_hash", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(is_evaluation AND email IS NULL AND password_hash IS NULL) OR "
            "(NOT is_evaluation AND email IS NOT NULL AND email = lower(btrim(email)) "
            "AND email <> '' AND password_hash IS NOT NULL AND btrim(password_hash) <> '')",
            name="ck_user_credentials",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email"),
    )
    op.create_table(
        "conversations",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_conversations_user_created", "conversations", ["user_id", "created_at"], unique=False
    )
    op.create_table(
        "delivery_addresses",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("city", sa.String(length=100), nullable=False),
        sa.Column("address_line", sa.Text(), nullable=False),
        sa.Column("lat", sa.Numeric(precision=10, scale=7), nullable=True),
        sa.Column("lng", sa.Numeric(precision=10, scale=7), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("btrim(address_line) <> ''", name="ck_address_line"),
        sa.CheckConstraint(
            "(lat IS NULL) = (lng IS NULL) AND lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180",
            name="ck_address_coordinates",
        ),
        sa.ForeignKeyConstraint(
            ["city"],
            ["cities.name"],
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("id", "user_id", name="uq_address_owner"),
    )
    op.create_index(
        op.f("ix_delivery_addresses_user_id"), "delivery_addresses", ["user_id"], unique=False
    )
    op.create_table(
        "restaurants",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("city", sa.String(length=100), nullable=False),
        sa.Column("cuisine", sa.String(length=100), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, comment="Untrusted catalogue text"),
        sa.Column("lat", sa.Numeric(precision=10, scale=7), nullable=False),
        sa.Column("lng", sa.Numeric(precision=10, scale=7), nullable=False),
        sa.Column("rating", sa.Numeric(precision=3, scale=2), nullable=False),
        sa.Column("is_open", sa.Boolean(), nullable=False),
        sa.Column("price_band", sa.SmallInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("btrim(id) <> '' AND btrim(name) <> ''", name="ck_restaurant_identity"),
        sa.CheckConstraint("source IN ('official', 'fixture')", name="ck_restaurant_source"),
        sa.CheckConstraint(
            "lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180", name="ck_restaurant_coordinates"
        ),
        sa.CheckConstraint("price_band BETWEEN 1 AND 4", name="ck_restaurant_price_band"),
        sa.CheckConstraint("rating BETWEEN 0 AND 5", name="ck_restaurant_rating"),
        sa.ForeignKeyConstraint(
            ["city"],
            ["cities.name"],
        ),
        sa.ForeignKeyConstraint(
            ["cuisine"],
            ["cuisines.name"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_restaurants_city_open_rating",
        "restaurants",
        ["city", "is_open", "rating"],
        unique=False,
    )
    op.create_index(op.f("ix_restaurants_cuisine"), "restaurants", ["cuisine"], unique=False)
    op.create_index(op.f("ix_restaurants_is_open"), "restaurants", ["is_open"], unique=False)
    op.create_index(op.f("ix_restaurants_rating"), "restaurants", ["rating"], unique=False)
    op.create_table(
        "user_profiles",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("diet", sa.String(length=16), nullable=False),
        sa.Column("city", sa.String(length=100), nullable=False),
        sa.Column("budget_paise", sa.BigInteger(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "diet IN ('veg', 'jain', 'eggetarian', 'nonveg')", name="ck_profile_diet"
        ),
        sa.CheckConstraint("budget_paise >= 0", name="ck_profile_budget"),
        sa.ForeignKeyConstraint(
            ["city"],
            ["cities.name"],
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
    )
    op.create_table(
        "carts",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("restaurant_id", sa.String(length=64), nullable=False),
        sa.Column("version", sa.BigInteger(), server_default="1", nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("closed_at >= created_at", name="ck_cart_closed"),
        sa.CheckConstraint("version > 0", name="ck_cart_version"),
        sa.ForeignKeyConstraint(
            ["restaurant_id"],
            ["restaurants.id"],
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("id", "restaurant_id", name="uq_cart_restaurant"),
        sa.UniqueConstraint("id", "user_id", "restaurant_id", name="uq_cart_owner_restaurant"),
    )
    op.create_index(
        "uq_active_cart",
        "carts",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("closed_at IS NULL"),
    )
    op.create_table(
        "conversation_messages",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("btrim(content) <> ''", name="ck_message_content"),
        sa.CheckConstraint("role IN ('user', 'assistant', 'tool')", name="ck_message_role"),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_messages_conversation_id",
        "conversation_messages",
        ["conversation_id", "id"],
        unique=False,
    )
    op.create_table(
        "dishes",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("restaurant_id", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("veg_type", sa.String(length=16), nullable=False),
        sa.Column("jain_friendly", sa.Boolean(), nullable=False),
        sa.Column("spice_level", sa.SmallInteger(), nullable=False),
        sa.Column("price_paise", sa.BigInteger(), nullable=False),
        sa.Column("prep_minutes", sa.Integer(), nullable=False),
        sa.Column("rating", sa.Numeric(precision=3, scale=2), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("NOT jain_friendly OR veg_type = 'veg'", name="ck_dish_jain"),
        sa.CheckConstraint("btrim(id) <> '' AND btrim(name) <> ''", name="ck_dish_identity"),
        sa.CheckConstraint("veg_type IN ('veg', 'egg', 'nonveg')", name="ck_dish_diet"),
        sa.CheckConstraint("prep_minutes > 0", name="ck_dish_prep"),
        sa.CheckConstraint("price_paise > 0", name="ck_dish_price"),
        sa.CheckConstraint("rating BETWEEN 0 AND 5", name="ck_dish_rating"),
        sa.CheckConstraint("spice_level BETWEEN 0 AND 5", name="ck_dish_spice"),
        sa.ForeignKeyConstraint(
            ["restaurant_id"],
            ["restaurants.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("id", "restaurant_id", name="uq_dish_restaurant"),
    )
    op.create_index(op.f("ix_dishes_price_paise"), "dishes", ["price_paise"], unique=False)
    op.create_index(op.f("ix_dishes_rating"), "dishes", ["rating"], unique=False)
    op.create_index(
        "ix_dishes_restaurant_diet_price",
        "dishes",
        ["restaurant_id", "veg_type", "price_paise"],
        unique=False,
    )
    op.create_index(op.f("ix_dishes_veg_type"), "dishes", ["veg_type"], unique=False)
    op.create_table(
        "restaurant_hours",
        sa.Column("restaurant_id", sa.String(length=64), nullable=False),
        sa.Column("opens_at", sa.Time(), nullable=False),
        sa.Column("closes_at", sa.Time(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("opens_at <> closes_at", name="ck_hours_interval"),
        sa.ForeignKeyConstraint(["restaurant_id"], ["restaurants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("restaurant_id"),
    )
    op.create_table(
        "user_profile_allergens",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("allergen_name", sa.String(length=64), nullable=False),
        sa.ForeignKeyConstraint(
            ["allergen_name"],
            ["allergens.name"],
        ),
        sa.ForeignKeyConstraint(["user_id"], ["user_profiles.user_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id", "allergen_name"),
    )
    op.create_table(
        "cart_items",
        sa.Column("cart_id", sa.Uuid(), nullable=False),
        sa.Column("dish_id", sa.String(length=64), nullable=False),
        sa.Column("restaurant_id", sa.String(length=64), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("quantity > 0", name="ck_cart_item_quantity"),
        sa.ForeignKeyConstraint(
            ["cart_id", "restaurant_id"], ["carts.id", "carts.restaurant_id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["dish_id", "restaurant_id"],
            ["dishes.id", "dishes.restaurant_id"],
        ),
        sa.PrimaryKeyConstraint("cart_id", "dish_id"),
    )
    op.create_table(
        "dish_allergens",
        sa.Column("dish_id", sa.String(length=64), nullable=False),
        sa.Column("allergen_name", sa.String(length=64), nullable=False),
        sa.ForeignKeyConstraint(
            ["allergen_name"],
            ["allergens.name"],
        ),
        sa.ForeignKeyConstraint(["dish_id"], ["dishes.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("dish_id", "allergen_name"),
    )
    op.create_index(
        op.f("ix_dish_allergens_allergen_name"), "dish_allergens", ["allergen_name"], unique=False
    )
    op.create_table(
        "order_confirmations",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("cart_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("restaurant_id", sa.String(length=64), nullable=False),
        sa.Column("cart_version", sa.BigInteger(), nullable=False),
        sa.Column("total_paise", sa.BigInteger(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("invalidated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("cart_version > 0 AND total_paise >= 0", name="ck_confirmation_terms"),
        sa.CheckConstraint(
            "consumed_at >= created_at AND consumed_at < expires_at",
            name="ck_confirmation_consumption",
        ),
        sa.CheckConstraint("expires_at > created_at", name="ck_confirmation_expiry"),
        sa.CheckConstraint(
            "invalidated_at IS NULL OR (invalidated_at >= created_at AND consumed_at IS NULL)",
            name="ck_confirmation_invalidation",
        ),
        sa.ForeignKeyConstraint(
            ["cart_id", "user_id", "restaurant_id"],
            ["carts.id", "carts.user_id", "carts.restaurant_id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "id", "user_id", "restaurant_id", "total_paise", name="uq_confirmation_terms"
        ),
    )
    op.create_index(
        "ix_confirmation_cart_version",
        "order_confirmations",
        ["cart_id", "cart_version"],
        unique=False,
    )
    op.create_table(
        "orders",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("confirmation_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("restaurant_id", sa.String(length=64), nullable=False),
        sa.Column("delivery_address_id", sa.Uuid(), nullable=True),
        sa.Column("total_paise", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["confirmation_id", "user_id", "restaurant_id", "total_paise"],
            [
                "order_confirmations.id",
                "order_confirmations.user_id",
                "order_confirmations.restaurant_id",
                "order_confirmations.total_paise",
            ],
        ),
        sa.ForeignKeyConstraint(
            ["delivery_address_id", "user_id"],
            ["delivery_addresses.id", "delivery_addresses.user_id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("confirmation_id"),
        sa.UniqueConstraint("id", "restaurant_id", name="uq_order_restaurant"),
    )
    op.create_index("ix_orders_user_created", "orders", ["user_id", "created_at"], unique=False)
    op.create_table(
        "order_items",
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("dish_id", sa.String(length=64), nullable=False),
        sa.Column("restaurant_id", sa.String(length=64), nullable=False),
        sa.Column("dish_name", sa.Text(), nullable=False),
        sa.Column("unit_price_paise", sa.BigInteger(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.CheckConstraint("btrim(dish_name) <> ''", name="ck_order_item_name"),
        sa.CheckConstraint("quantity > 0 AND unit_price_paise >= 0", name="ck_order_item_values"),
        sa.ForeignKeyConstraint(
            ["dish_id", "restaurant_id"],
            ["dishes.id", "dishes.restaurant_id"],
        ),
        sa.ForeignKeyConstraint(
            ["order_id", "restaurant_id"],
            ["orders.id", "orders.restaurant_id"],
        ),
        sa.PrimaryKeyConstraint("order_id", "dish_id"),
    )
    op.create_table(
        "order_status_events",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('placed', 'accepted', 'preparing', "
            "'out_for_delivery', 'delivered', 'cancelled')",
            name="ck_order_event_status",
        ),
        sa.ForeignKeyConstraint(
            ["order_id"],
            ["orders.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_order_events_order_id", "order_status_events", ["order_id", "id"], unique=False
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_order_events_order_id", table_name="order_status_events")
    op.drop_table("order_status_events")
    op.drop_table("order_items")
    op.drop_index("ix_orders_user_created", table_name="orders")
    op.drop_table("orders")
    op.drop_index("ix_confirmation_cart_version", table_name="order_confirmations")
    op.drop_table("order_confirmations")
    op.drop_index(op.f("ix_dish_allergens_allergen_name"), table_name="dish_allergens")
    op.drop_table("dish_allergens")
    op.drop_table("cart_items")
    op.drop_table("user_profile_allergens")
    op.drop_table("restaurant_hours")
    op.drop_index(op.f("ix_dishes_veg_type"), table_name="dishes")
    op.drop_index("ix_dishes_restaurant_diet_price", table_name="dishes")
    op.drop_index(op.f("ix_dishes_rating"), table_name="dishes")
    op.drop_index(op.f("ix_dishes_price_paise"), table_name="dishes")
    op.drop_table("dishes")
    op.drop_index("ix_messages_conversation_id", table_name="conversation_messages")
    op.drop_table("conversation_messages")
    op.drop_index(
        "uq_active_cart", table_name="carts", postgresql_where=sa.text("closed_at IS NULL")
    )
    op.drop_table("carts")
    op.drop_table("user_profiles")
    op.drop_index(op.f("ix_restaurants_rating"), table_name="restaurants")
    op.drop_index(op.f("ix_restaurants_is_open"), table_name="restaurants")
    op.drop_index(op.f("ix_restaurants_cuisine"), table_name="restaurants")
    op.drop_index("ix_restaurants_city_open_rating", table_name="restaurants")
    op.drop_table("restaurants")
    op.drop_index(op.f("ix_delivery_addresses_user_id"), table_name="delivery_addresses")
    op.drop_table("delivery_addresses")
    op.drop_index("ix_conversations_user_created", table_name="conversations")
    op.drop_table("conversations")
    op.drop_table("users")
    op.drop_table("cuisines")
    op.drop_table("cities")
    op.drop_table("allergens")
