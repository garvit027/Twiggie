"""Source identifiers are the primary keys. Names are never used as dish identifiers."""

from datetime import time
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, Timestamps


class City(Base):
    __tablename__ = "cities"
    __table_args__ = (CheckConstraint("btrim(name) <> ''", name="ck_city_name"),)

    name: Mapped[str] = mapped_column(String(100), primary_key=True)


class Cuisine(Base):
    __tablename__ = "cuisines"
    __table_args__ = (CheckConstraint("btrim(name) <> ''", name="ck_cuisine_name"),)

    name: Mapped[str] = mapped_column(String(100), primary_key=True)


class Allergen(Base):
    __tablename__ = "allergens"
    __table_args__ = (CheckConstraint("name ~ '^[a-z]+(_[a-z]+)*$'", name="ck_allergen_name"),)

    name: Mapped[str] = mapped_column(String(64), primary_key=True)


class Restaurant(Timestamps, Base):
    __tablename__ = "restaurants"
    __table_args__ = (
        CheckConstraint("source IN ('official', 'fixture')", name="ck_restaurant_source"),
        CheckConstraint("btrim(id) <> '' AND btrim(name) <> ''", name="ck_restaurant_identity"),
        CheckConstraint(
            "lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180", name="ck_restaurant_coordinates"
        ),
        CheckConstraint("rating BETWEEN 0 AND 5", name="ck_restaurant_rating"),
        CheckConstraint("price_band BETWEEN 1 AND 4", name="ck_restaurant_price_band"),
        Index("ix_restaurants_city_open_rating", "city", "is_open", "rating"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    source: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(200))
    city: Mapped[str] = mapped_column(ForeignKey("cities.name"))
    cuisine: Mapped[str] = mapped_column(ForeignKey("cuisines.name"), index=True)
    description: Mapped[str] = mapped_column(Text, comment="Untrusted catalogue text")
    lat: Mapped[Decimal] = mapped_column(Numeric(10, 7))
    lng: Mapped[Decimal] = mapped_column(Numeric(10, 7))
    rating: Mapped[Decimal] = mapped_column(Numeric(3, 2), index=True)
    is_open: Mapped[bool] = mapped_column(index=True)
    price_band: Mapped[int] = mapped_column(SmallInteger)


class RestaurantHours(Timestamps, Base):
    """One local-time interval per source restaurant. Earlier close means next day."""

    __tablename__ = "restaurant_hours"
    __table_args__ = (CheckConstraint("opens_at <> closes_at", name="ck_hours_interval"),)

    restaurant_id: Mapped[str] = mapped_column(
        ForeignKey("restaurants.id", ondelete="CASCADE"), primary_key=True
    )
    opens_at: Mapped[time]
    closes_at: Mapped[time]


class Dish(Timestamps, Base):
    __tablename__ = "dishes"
    __table_args__ = (
        UniqueConstraint("id", "restaurant_id", name="uq_dish_restaurant"),
        CheckConstraint("btrim(id) <> '' AND btrim(name) <> ''", name="ck_dish_identity"),
        CheckConstraint("veg_type IN ('veg', 'egg', 'nonveg')", name="ck_dish_diet"),
        CheckConstraint("NOT jain_friendly OR veg_type = 'veg'", name="ck_dish_jain"),
        CheckConstraint("spice_level BETWEEN 0 AND 5", name="ck_dish_spice"),
        CheckConstraint("price_paise > 0", name="ck_dish_price"),
        CheckConstraint("prep_minutes > 0", name="ck_dish_prep"),
        CheckConstraint("rating BETWEEN 0 AND 5", name="ck_dish_rating"),
        Index("ix_dishes_restaurant_diet_price", "restaurant_id", "veg_type", "price_paise"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    name: Mapped[str] = mapped_column(String(200))
    veg_type: Mapped[str] = mapped_column(String(16), index=True)
    jain_friendly: Mapped[bool]
    spice_level: Mapped[int] = mapped_column(SmallInteger)
    price_paise: Mapped[int] = mapped_column(BigInteger, index=True)
    available: Mapped[bool] = mapped_column(server_default="true")
    allergen_count: Mapped[int | None] = mapped_column(SmallInteger)
    prep_minutes: Mapped[int]
    rating: Mapped[Decimal] = mapped_column(Numeric(3, 2), index=True)


class DishAllergen(Base):
    __tablename__ = "dish_allergens"

    dish_id: Mapped[str] = mapped_column(
        ForeignKey("dishes.id", ondelete="CASCADE"), primary_key=True
    )
    allergen_name: Mapped[str] = mapped_column(
        ForeignKey("allergens.name"), primary_key=True, index=True
    )
