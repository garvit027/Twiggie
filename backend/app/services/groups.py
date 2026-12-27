"""Group drafts are mutable only before staging. Host checkout still uses Commerce."""

import hashlib
import json
from collections import Counter, defaultdict
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.guardrails.policy import Blocked, Policy
from app.models.catalog import Dish, DishAllergen, Restaurant
from app.models.domain import UserProfile, UserProfileAllergen
from app.models.group import DiningGroup, GroupLine


def staged_group(db: Session, cart_id: UUID):
    return db.scalar(select(DiningGroup).where(DiningGroup.staged_cart_id == cart_id))


def validate_group(db: Session, group: DiningGroup, host: Policy):
    """Check guest portions individually and the host's full basket under profile locks."""
    restaurant = db.get(Restaurant, group.restaurant_id)
    host.restaurant(restaurant)
    lines = db.scalars(
        select(GroupLine)
        .where(GroupLine.group_id == group.id)
        .order_by(GroupLine.user_id, GroupLine.dish_id)
    ).all()
    policies = {group.host_id: host}
    # A member can also host another group. Fail and retry instead of waiting in a lock cycle.
    members = {line.user_id for line in lines} - {group.host_id}
    if members:
        profiles = db.scalars(
            select(UserProfile)
            .where(UserProfile.user_id.in_(members))
            .order_by(UserProfile.user_id)
            .with_for_update(read=True, nowait=True)
        ).all()
        exclusions = defaultdict(list)
        for uid, label in db.execute(
            select(UserProfileAllergen.user_id, UserProfileAllergen.allergen_name).where(
                UserProfileAllergen.user_id.in_(members)
            )
        ):
            exclusions[uid].append(label)
        for profile in profiles:
            policies[profile.user_id] = Policy(profile, exclusions[profile.user_id])

    dish_ids = {line.dish_id for line in lines}
    dishes = {d.id: d for d in db.scalars(select(Dish).where(Dish.id.in_(dish_ids)))}
    allergens = defaultdict(list)
    for did, label in db.execute(
        select(DishAllergen.dish_id, DishAllergen.allergen_name).where(
            DishAllergen.dish_id.in_(dish_ids)
        )
    ):
        allergens[did].append(label)

    quantities = Counter()
    totals = Counter()
    prices = {}
    signature = []
    for line in lines:
        uid, did = line.user_id, line.dish_id
        dish = dishes.get(did)
        if not dish or dish.price_paise != line.unit_price_paise:
            raise Blocked("PRICE_CHANGED", "A price changed. Remove and add that dish again.")
        labels = allergens[did]
        quantities[did] += line.quantity
        totals[uid] += line.quantity * dish.price_paise
        prices[did] = dish.price_paise
        host.dish(dish, labels, quantities[did])
        member = policies[uid]
        member.restaurant(restaurant)
        member.dish(dish, labels, line.quantity)
        member.budget(totals[uid], member.profile.budget_paise)
        signature.append(
            (
                str(uid),
                did,
                line.quantity,
                member.profile.diet,
                member.excluded,
                member.profile.budget_paise,
                member.profile.city,
            )
        )
    host.budget(sum(totals.values()), host.profile.budget_paise)
    # Bind approvals to the same member allocations and limits, without exposing profiles.
    digest = hashlib.sha256(json.dumps(signature).encode()).hexdigest()
    return {did: (qty, prices[did]) for did, qty in quantities.items()}, digest
