"""Read-only signals from delivered orders. All local meal periods are simulated in IST."""

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from statistics import median_low
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.guardrails.policy import Blocked
from app.models.catalog import Restaurant, RestaurantHours
from app.models.domain import Order, OrderConfirmation, OrderItem, OrderStatusEvent
from app.models.group import DiningGroup
from app.schemas.commerce import Item

IST = ZoneInfo("Asia/Kolkata")


def local_now() -> datetime:
    return datetime.now(IST)


def meal_period(hour: int) -> str:
    if 5 <= hour < 11:
        return "breakfast"
    if 11 <= hour < 16:
        return "lunch"
    if 16 <= hour < 19:
        return "evening snacks"
    if 19 <= hour < 23:
        return "dinner"
    return "late night"


# Ranking hints only. Never use names to determine ingredients, allergens or diet.
MEALS = {
    "breakfast": r"idli|dosa|upma|paratha|medu vada|chole bhature",
    "lunch": r"rice|biryani|thali|bowl|dal|khichdi|salad",
    "evening snacks": r"chaat|puri|vada pav|dabeli|roll|chikki|brownie|pav bhaji",
    "dinner": r"paneer|dal|biryani|curry|chicken|thali|noodles|masala",
    "late night": r"roll|noodles|rice|khichdi|bowl",
}


def within_hours(hours: RestaurantHours | None, clock: time) -> bool:
    if not hours:
        return False
    start, end = hours.opens_at, hours.closes_at
    if start > end:
        return clock >= start or clock < end
    return start <= clock < end


def family(name: str) -> str:
    return re.sub(r" \((combo|large|regular|special)\)$", "", " ".join(name.casefold().split()))


class Preferences(BaseModel):
    delivered_orders: int
    favourite_dishes: list[str]
    preferred_cuisines: list[str]
    frequent_restaurants: list[str]
    typical_total_paise: int | None
    orders_last_30_days: int
    usual_hours_ist: list[int]


@dataclass
class Meal:
    created_at: datetime
    restaurant_id: str
    restaurant_name: str
    cuisine: str
    total: int
    lines: dict[str, tuple[str, int, int]] = field(default_factory=dict)


def history(db: Session, uid: UUID) -> list[Meal]:
    latest = (
        select(OrderStatusEvent.status)
        .where(OrderStatusEvent.order_id == Order.id)
        .order_by(OrderStatusEvent.id.desc())
        .limit(1)
        .correlate(Order)
        .scalar_subquery()
    )
    # One statement gives a consistent snapshot even as the simulator appends events.
    rows = db.execute(
        select(Order, Restaurant.name, Restaurant.cuisine, OrderItem)
        .join(Restaurant, Restaurant.id == Order.restaurant_id)
        .join(OrderItem, OrderItem.order_id == Order.id)
        # Do not learn other diners' choices from a group receipt.
        .join(OrderConfirmation, OrderConfirmation.id == Order.confirmation_id)
        .outerjoin(DiningGroup, DiningGroup.staged_cart_id == OrderConfirmation.cart_id)
        .where(Order.user_id == uid, latest == "delivered", DiningGroup.id.is_(None))
        .order_by(Order.created_at.desc(), Order.id, OrderItem.dish_id)
    )
    meals = {}
    for order, name, cuisine, item in rows:
        if order.id not in meals:
            meals[order.id] = Meal(
                order.created_at.astimezone(IST),
                order.restaurant_id,
                name,
                cuisine,
                order.total_paise,
            )
        meals[order.id].lines[item.dish_id] = (item.dish_name, item.quantity, item.unit_price_paise)
    return list(meals.values())


def summary(meals: list[Meal], now: datetime) -> Preferences:
    # Each receipt gets one vote per dish, independent of quantity. Recent orders win ties.
    dishes = Counter(did for meal in meals for did in meal.lines)
    shops = Counter(meal.restaurant_id for meal in meals)
    names = {did: line[0] for meal in reversed(meals) for did, line in meal.lines.items()}
    restaurants = {meal.restaurant_id: meal.restaurant_name for meal in meals}
    cuisines = Counter(meal.cuisine for meal in meals)
    hours = Counter(meal.created_at.hour for meal in meals)
    return Preferences(
        delivered_orders=len(meals),
        favourite_dishes=[names[did] for did, _ in dishes.most_common(3)],
        preferred_cuisines=[key for key, _ in cuisines.most_common(3)],
        frequent_restaurants=[restaurants[rid] for rid, _ in shops.most_common(3)],
        typical_total_paise=median_low(m.total for m in meals) if meals else None,
        orders_last_30_days=sum(now - timedelta(days=30) <= m.created_at <= now for m in meals),
        usual_hours_ist=[hour for hour, _ in hours.most_common(3)],
    )


def usual(meals: list[Meal]) -> Meal:
    if not meals:
        raise Blocked("NO_HISTORY", "No delivered orders yet.", action="Try “Show dishes”.")

    def basket_key(meal):
        return tuple(sorted((did, line[1]) for did, line in meal.lines.items()))

    baskets = Counter(basket_key(meal) for meal in meals)
    top = baskets.most_common(2)
    if len(top) > 1 and top[0][1] == top[1][1]:
        raise Blocked(
            "AMBIGUOUS", "Several meals are equally common.", action="Which dish would you like?"
        )
    return next(m for m in meals if basket_key(m) == top[0][0])


def rank(items: list[Item], meals: list[Meal], mode: str, period: str) -> list[Item]:
    """Only reorder or remove candidates already filtered by the commerce policy."""
    if mode == "similar" and not meals:
        raise Blocked("NO_HISTORY", "No delivered orders yet.", action="Try “Show dishes”.")
    if mode in {"similar", "untried"}:
        past = meals[:1] if mode == "similar" else meals
        seen = {did for m in past for did in m.lines}
        names = {family(line[0]) for m in past for line in m.lines.values()}
        items = [d for d in items if d.dish_id not in seen and family(d.name) not in names]
    if mode == "similar":
        last = meals[0]
        items = [d for d in items if d.cuisine == last.cuisine]
        return sorted(
            items,
            key=lambda d: (
                d.restaurant_id != last.restaurant_id,
                min(abs(d.price_paise - line[2]) for line in last.lines.values()),
            ),
        )
    cuisines = Counter(m.cuisine for m in meals)
    shops = Counter(m.restaurant_id for m in meals)
    return sorted(
        items,
        key=lambda d: (
            not re.search(r"\b(?:" + MEALS[period] + r")\b", d.name, re.I),
            -cuisines[d.cuisine],
            -shops[d.restaurant_id],
        ),
    )
