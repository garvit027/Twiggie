"""Group baskets retain line ownership before a host stages a single restaurant cart."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.domain import RecordedAt, UUIDKey


class DiningGroup(Base):
    __tablename__ = "dining_groups"
    __table_args__ = (
        UniqueConstraint("id", "restaurant_id", name="uq_group_restaurant"),
        ForeignKeyConstraint(
            ["staged_cart_id", "host_id", "restaurant_id"],
            ["carts.id", "carts.user_id", "carts.restaurant_id"],
        ),
        CheckConstraint("closed_at >= created_at", name="ck_group_closure"),
        CheckConstraint(
            "(invite_digest IS NULL) = (invite_expires_at IS NULL)", name="ck_group_invitation"
        ),
    )

    id: Mapped[UUIDKey]
    host_id: Mapped[UUID] = mapped_column(ForeignKey("user_profiles.user_id"), index=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"), index=True)
    created_at: Mapped[RecordedAt]
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    staged_cart_id: Mapped[UUID | None] = mapped_column(unique=True)
    invite_digest: Mapped[str | None] = mapped_column(String(64), unique=True)
    invite_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class GroupMember(Base):
    __tablename__ = "group_members"

    group_id: Mapped[UUID] = mapped_column(
        ForeignKey("dining_groups.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("user_profiles.user_id"), primary_key=True, index=True
    )
    joined_at: Mapped[RecordedAt]


class GroupLine(Base):
    __tablename__ = "group_lines"
    __table_args__ = (
        ForeignKeyConstraint(
            ["group_id", "user_id"],
            ["group_members.group_id", "group_members.user_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(["dish_id", "restaurant_id"], ["dishes.id", "dishes.restaurant_id"]),
        ForeignKeyConstraint(
            ["group_id", "restaurant_id"], ["dining_groups.id", "dining_groups.restaurant_id"]
        ),
        CheckConstraint("unit_price_paise > 0", name="ck_group_line_price"),
        CheckConstraint("quantity BETWEEN 1 AND 99", name="ck_group_line_quantity"),
    )

    group_id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(primary_key=True)
    dish_id: Mapped[str] = mapped_column(String(64), primary_key=True, index=True)
    restaurant_id: Mapped[str] = mapped_column(String(64))
    unit_price_paise: Mapped[int] = mapped_column(BigInteger)
    quantity: Mapped[int]
