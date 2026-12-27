"""Application-owned data. Competition fixtures never create accounts or transactions."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps

UUIDKey = Annotated[UUID, mapped_column(primary_key=True, server_default=func.gen_random_uuid())]
EventKey = Annotated[int, mapped_column(BigInteger, Identity(), primary_key=True)]
RecordedAt = Annotated[datetime, mapped_column(DateTime(timezone=True), server_default=func.now())]


class User(Timestamps, Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "(is_evaluation AND email IS NULL AND password_hash IS NULL) OR "
            "(NOT is_evaluation AND email IS NOT NULL AND email = lower(btrim(email)) "
            "AND email <> '' AND password_hash IS NOT NULL AND btrim(password_hash) <> '')",
            name="ck_user_credentials",
        ),
    )

    id: Mapped[UUIDKey]
    is_evaluation: Mapped[bool] = mapped_column(server_default=text("false"))
    email: Mapped[str | None] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str | None] = mapped_column(Text)


class UserProfile(Timestamps, Base):
    __tablename__ = "user_profiles"
    __table_args__ = (
        CheckConstraint("diet IN ('veg', 'jain', 'eggetarian', 'nonveg')", name="ck_profile_diet"),
        CheckConstraint("budget_paise >= 0", name="ck_profile_budget"),
    )

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    diet: Mapped[str] = mapped_column(String(16))
    city: Mapped[str] = mapped_column(ForeignKey("cities.name"))
    budget_paise: Mapped[int | None] = mapped_column(BigInteger)


class UserProfileAllergen(Base):
    __tablename__ = "user_profile_allergens"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("user_profiles.user_id", ondelete="CASCADE"), primary_key=True
    )
    allergen_name: Mapped[str] = mapped_column(ForeignKey("allergens.name"), primary_key=True)


class DeliveryAddress(Timestamps, Base):
    __tablename__ = "delivery_addresses"
    __table_args__ = (
        UniqueConstraint("id", "user_id", name="uq_address_owner"),
        CheckConstraint("btrim(address_line) <> ''", name="ck_address_line"),
        CheckConstraint(
            "(lat IS NULL) = (lng IS NULL) AND lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180",
            name="ck_address_coordinates",
        ),
    )

    id: Mapped[UUIDKey]
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    city: Mapped[str] = mapped_column(ForeignKey("cities.name"))
    address_line: Mapped[str] = mapped_column(Text)
    lat: Mapped[Decimal | None] = mapped_column(Numeric(10, 7))
    lng: Mapped[Decimal | None] = mapped_column(Numeric(10, 7))


class Cart(Timestamps, Base):
    __tablename__ = "carts"
    __table_args__ = (
        UniqueConstraint("id", "restaurant_id", name="uq_cart_restaurant"),
        UniqueConstraint("id", "user_id", "restaurant_id", name="uq_cart_owner_restaurant"),
        Index("uq_active_cart", "user_id", unique=True, postgresql_where=text("closed_at IS NULL")),
        CheckConstraint("version > 0", name="ck_cart_version"),
        CheckConstraint("closed_at >= created_at", name="ck_cart_closed"),
    )

    id: Mapped[UUIDKey]
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    budget_paise: Mapped[int | None] = mapped_column(BigInteger)
    version: Mapped[int] = mapped_column(BigInteger, server_default="1")
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CartItem(Timestamps, Base):
    __tablename__ = "cart_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["cart_id", "restaurant_id"], ["carts.id", "carts.restaurant_id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(["dish_id", "restaurant_id"], ["dishes.id", "dishes.restaurant_id"]),
        CheckConstraint("quantity > 0", name="ck_cart_item_quantity"),
    )

    cart_id: Mapped[UUID] = mapped_column(primary_key=True)
    dish_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(String(64))
    unit_price_paise: Mapped[int | None] = mapped_column(BigInteger)
    quantity: Mapped[int]


class OrderConfirmation(Timestamps, Base):
    __tablename__ = "order_confirmations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["cart_id", "user_id", "restaurant_id"],
            ["carts.id", "carts.user_id", "carts.restaurant_id"],
        ),
        UniqueConstraint(
            "id", "user_id", "restaurant_id", "total_paise", name="uq_confirmation_terms"
        ),
        CheckConstraint("cart_version > 0 AND total_paise >= 0", name="ck_confirmation_terms"),
        CheckConstraint("expires_at > created_at", name="ck_confirmation_expiry"),
        CheckConstraint(
            "consumed_at >= created_at AND consumed_at < expires_at",
            name="ck_confirmation_consumption",
        ),
        CheckConstraint(
            "invalidated_at IS NULL OR (invalidated_at >= created_at AND consumed_at IS NULL)",
            name="ck_confirmation_invalidation",
        ),
        Index("ix_confirmation_cart_version", "cart_id", "cart_version"),
    )

    id: Mapped[UUIDKey]
    cart_id: Mapped[UUID]
    user_id: Mapped[UUID]
    restaurant_id: Mapped[str] = mapped_column(String(64))
    secret_digest: Mapped[str | None] = mapped_column(String(64), unique=True)
    fingerprint: Mapped[str | None] = mapped_column(String(64))
    constraints: Mapped[dict | None] = mapped_column(JSON)
    second_stage: Mapped[bool] = mapped_column(server_default=text("false"))
    cart_version: Mapped[int] = mapped_column(BigInteger)
    total_paise: Mapped[int] = mapped_column(BigInteger)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    invalidated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Order(Timestamps, Base):
    __tablename__ = "orders"
    __table_args__ = (
        ForeignKeyConstraint(
            ["confirmation_id", "user_id", "restaurant_id", "total_paise"],
            [
                "order_confirmations.id",
                "order_confirmations.user_id",
                "order_confirmations.restaurant_id",
                "order_confirmations.total_paise",
            ],
        ),
        ForeignKeyConstraint(
            ["delivery_address_id", "user_id"],
            ["delivery_addresses.id", "delivery_addresses.user_id"],
        ),
        UniqueConstraint("id", "restaurant_id", name="uq_order_restaurant"),
        Index("ix_orders_user_created", "user_id", "created_at"),
    )

    id: Mapped[UUIDKey]
    confirmation_id: Mapped[UUID] = mapped_column(unique=True)
    user_id: Mapped[UUID]
    restaurant_id: Mapped[str] = mapped_column(String(64))
    delivery_address_id: Mapped[UUID | None]
    total_paise: Mapped[int] = mapped_column(BigInteger)


class OrderItem(Base):
    __tablename__ = "order_items"
    __table_args__ = (
        ForeignKeyConstraint(["order_id", "restaurant_id"], ["orders.id", "orders.restaurant_id"]),
        ForeignKeyConstraint(["dish_id", "restaurant_id"], ["dishes.id", "dishes.restaurant_id"]),
        CheckConstraint("quantity > 0 AND unit_price_paise >= 0", name="ck_order_item_values"),
        CheckConstraint("btrim(dish_name) <> ''", name="ck_order_item_name"),
    )

    order_id: Mapped[UUID] = mapped_column(primary_key=True)
    dish_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(String(64))
    dish_name: Mapped[str] = mapped_column(Text)
    unit_price_paise: Mapped[int] = mapped_column(BigInteger)
    quantity: Mapped[int]


class OrderStatusEvent(Base):
    """The most recent event by id is the current status."""

    __tablename__ = "order_status_events"
    __table_args__ = (
        CheckConstraint(
            "status IN ('placed', 'accepted', 'preparing', "
            "'out_for_delivery', 'delivered', 'cancelled')",
            name="ck_order_event_status",
        ),
        Index("ix_order_events_order_id", "order_id", "id"),
    )

    id: Mapped[EventKey]
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id"))
    status: Mapped[str] = mapped_column(String(24))
    created_at: Mapped[RecordedAt]


class Conversation(Timestamps, Base):
    __tablename__ = "conversations"
    state: Mapped[dict] = mapped_column(JSON, server_default="{}")
    turn_id: Mapped[UUID | None]
    busy_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (Index("ix_conversations_user_created", "user_id", "created_at"),)

    id: Mapped[UUIDKey]
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))


class ConversationMessage(Base):
    __tablename__ = "conversation_messages"
    __table_args__ = (
        CheckConstraint("role IN ('user', 'assistant', 'tool')", name="ck_message_role"),
        CheckConstraint("btrim(content) <> ''", name="ck_message_content"),
        Index("ix_messages_conversation_id", "conversation_id", "id"),
    )

    id: Mapped[EventKey]
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE")
    )
    role: Mapped[str] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[RecordedAt]
