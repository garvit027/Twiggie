"""Check the migrated PostgreSQL constraints with synthetic users and menu data."""

from datetime import timedelta

import pytest
from psycopg.errors import CheckViolation, ForeignKeyViolation, UniqueViolation
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.base import Base
from app.models.catalog import Allergen, Restaurant
from app.models.domain import (
    Cart,
    CartItem,
    Conversation,
    ConversationMessage,
    DeliveryAddress,
    Order,
    OrderConfirmation,
    OrderItem,
    OrderStatusEvent,
    User,
    UserProfile,
    UserProfileAllergen,
)

pytestmark = pytest.mark.integration


def save[T: Base](db: Session, row: T) -> T:
    db.add(row)
    db.flush()
    return row


def reject(db: Session, row: Base, violation: type[Exception]) -> None:
    with pytest.raises(IntegrityError) as error, db.begin_nested():
        save(db, row)
    assert isinstance(error.value.orig, violation)


def test_profiles_distinguish_user_diets_from_dish_types(
    db: Session, menu: tuple[str, str]
) -> None:
    user = save(db, User(is_evaluation=True))
    city = db.get(Restaurant, menu[0]).city
    reject(db, UserProfile(user_id=user.id, city=city, diet="egg"), CheckViolation)
    reject(db, UserProfile(user_id=user.id, city=city, diet="veg", budget_paise=-1), CheckViolation)
    save(db, UserProfile(user_id=user.id, city=city, diet="eggetarian"))
    reject(
        db, UserProfileAllergen(user_id=user.id, allergen_name="unknown_test"), ForeignKeyViolation
    )
    allergen = save(db, Allergen(name="synthetic_allergen"))
    save(db, UserProfileAllergen(user_id=user.id, allergen_name=allergen.name))
    address = dict(user_id=user.id, city=city, address_line="Fixture building")
    reject(db, DeliveryAddress(**address, lat=12), CheckViolation)
    reject(db, DeliveryAddress(**address, lat=12, lng=181), CheckViolation)
    save(db, DeliveryAddress(**address, lat=12, lng=77))


def test_cart_items_must_match_restaurant_and_reference_a_dish(
    db: Session, menu: tuple[str, str]
) -> None:
    restaurant, dish = menu
    user = save(db, User(is_evaluation=True))
    cart = save(db, Cart(user_id=user.id, restaurant_id=restaurant))
    reject(db, Cart(user_id=user.id, restaurant_id=restaurant), UniqueViolation)
    item = dict(cart_id=cart.id, dish_id=dish, restaurant_id=restaurant, quantity=1)
    reject(db, CartItem(**(item | {"restaurant_id": "other_test"})), ForeignKeyViolation)
    reject(db, CartItem(**(item | {"dish_id": "missing_test"})), ForeignKeyViolation)
    reject(db, CartItem(**(item | {"quantity": 0})), CheckViolation)
    save(db, CartItem(**item))


def test_confirmation_ownership_expiry_and_order_uniqueness(
    db: Session, menu: tuple[str, str]
) -> None:
    restaurant, dish = menu
    owner = save(db, User(is_evaluation=True))
    other = save(db, User(is_evaluation=True))
    city = db.get(Restaurant, menu[0]).city
    address = save(db, DeliveryAddress(user_id=other.id, city=city, address_line="Fixture address"))
    cart = save(db, Cart(user_id=owner.id, restaurant_id=restaurant))
    terms = dict(user_id=owner.id, restaurant_id=restaurant, total_paise=12345)
    expiry = cart.created_at + timedelta(minutes=5)
    preview = dict(**terms, cart_id=cart.id, cart_version=cart.version, expires_at=expiry)
    reject(db, OrderConfirmation(**(preview | {"user_id": other.id})), ForeignKeyViolation)
    reject(db, OrderConfirmation(**preview, consumed_at=expiry), CheckViolation)
    reject(
        db,
        OrderConfirmation(**preview, consumed_at=cart.created_at, invalidated_at=cart.created_at),
        CheckViolation,
    )
    confirmation = save(db, OrderConfirmation(**preview, consumed_at=cart.created_at))
    order = dict(**terms, confirmation_id=confirmation.id)
    reject(db, Order(**(order | {"user_id": other.id})), ForeignKeyViolation)
    reject(db, Order(**(order | {"total_paise": 1})), ForeignKeyViolation)
    reject(db, Order(**order, delivery_address_id=address.id), ForeignKeyViolation)
    placed = save(db, Order(**order))
    reject(db, Order(**order), UniqueViolation)
    line = dict(order_id=placed.id, restaurant_id=restaurant, dish_id=dish, dish_name="Test dish")
    reject(db, OrderItem(**line, quantity=1, unit_price_paise=-1), CheckViolation)
    save(db, OrderItem(**line, quantity=1, unit_price_paise=12345))
    reject(db, OrderStatusEvent(order_id=placed.id, status="unknown"), CheckViolation)
    save(db, OrderStatusEvent(order_id=placed.id, status="placed"))


def test_messages_require_a_conversation_and_valid_role(db: Session) -> None:
    user = save(db, User(is_evaluation=True))
    message = dict(content="Fixture message", role="user")
    reject(db, ConversationMessage(conversation_id=user.id, **message), ForeignKeyViolation)
    chat = save(db, Conversation(user_id=user.id))
    reject(
        db,
        ConversationMessage(conversation_id=chat.id, role="unknown", content="x"),
        CheckViolation,
    )
    save(db, ConversationMessage(conversation_id=chat.id, **message))
