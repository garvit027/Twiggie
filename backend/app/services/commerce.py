"""One transaction per authenticated tool invocation, shared by HTTP and MCP."""

import hashlib
import json
import secrets
from datetime import timedelta
from functools import cached_property
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.agent.constraints import check_cart
from app.agent.provider import AgentError
from app.agent.state import Limits, State
from app.guardrails.policy import Blocked, Policy, aliases
from app.models.catalog import Dish, DishAllergen, Restaurant, RestaurantHours
from app.models.domain import (
    Cart,
    CartItem,
    Conversation,
    DeliveryAddress,
    Order,
    OrderConfirmation,
    OrderItem,
    OrderStatusEvent,
    UserProfile,
    UserProfileAllergen,
)
from app.schemas.commerce import TOOLS, Discover, Item, Result, Shop
from app.services import preferences
from app.services.groups import staged_group, validate_group
from app.simulator.eta import estimate_eta

HIGH_VALUE = 200_000


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def now(db):
    return db.scalar(select(func.clock_timestamp()))


def latest_address(db: Session, uid: UUID) -> DeliveryAddress | None:
    """Profile edits append addresses so earlier orders retain their original destination."""
    return db.scalar(
        select(DeliveryAddress)
        .where(DeliveryAddress.user_id == uid)
        .order_by(DeliveryAddress.created_at.desc(), DeliveryAddress.id.desc())
        .limit(1)
    )


def edit_limits(db, uid, cid):
    """Apply the active chat's extra restrictions to web cart button clicks."""
    conversation = db.scalar(
        select(Conversation)
        .where(Conversation.id == cid, Conversation.user_id == uid)
        .with_for_update()
    )
    if not conversation:
        raise Blocked("NOT_FOUND", "Conversation unavailable.", action="Start a new chat.")
    if conversation.busy_until and conversation.busy_until > now(db):
        raise Blocked("BUSY", "Genie is working.", action="Wait for the current reply.")
    state = State.model_validate(conversation.state)
    if state.questions:
        raise Blocked("CLARIFY", "Unresolved food restrictions.", action="Answer Genie first.")
    return state.limits


def invoke(engine, user_id, operation, arguments, *, conversation_id=None):
    try:
        schema, _ = TOOLS[operation]
        args = schema.model_validate(arguments)
        with Session(engine) as db, db.begin():
            service = Commerce(db, user_id)
            limits = None
            if conversation_id and operation in {"add_to_cart", "update_cart_item"}:
                limits = edit_limits(db, user_id, conversation_id)
                if limits.budget is not None:
                    args.budget = min(
                        limits.budget, args.budget if args.budget is not None else limits.budget
                    )

            def execute():
                result = service.run(operation, args)
                if limits is not None:
                    try:
                        check_cart(limits, result)
                    except AgentError as exc:
                        raise Blocked(
                            exc.code,
                            "This change conflicts with your chat preferences.",
                            action="Choose another dish.",
                        ) from None
                return result

            # A stricter user ceiling survives even a rejected edit or an emptied cart.
            requested = getattr(args, "budget", None)
            profile = service.policy.profile
            if requested is not None and (
                profile.budget_paise is None or requested * 100 < profile.budget_paise
            ):
                profile.budget_paise = requested * 100
                db.execute(
                    update(OrderConfirmation)
                    .where(
                        OrderConfirmation.user_id == user_id,
                        OrderConfirmation.consumed_at.is_(None),
                        OrderConfirmation.invalidated_at.is_(None),
                    )
                    .values(invalidated_at=func.clock_timestamp())
                )
                try:
                    with db.begin_nested():
                        return execute()
                except Blocked as exc:
                    return exc.result(operation)
            return execute()
    except ValidationError:
        return Blocked(
            "INVALID_INPUT",
            "Missing or invalid fields.",
            action="Follow the published input schema.",
        ).result(operation)
    except Blocked as exc:
        return exc.result(operation)
    except SQLAlchemyError:
        return Blocked(
            "DATABASE", "Transaction could not complete.", action="Check status before retrying."
        ).result(operation)


class Commerce:
    def __init__(self, db, uid):
        self.db = db
        self.uid = uid
        # One lock order for mutations, previews and placements, including empty carts.
        db.execute(text("SELECT pg_advisory_xact_lock_shared(hashtext('twiggy.catalogue'))"))
        profile = db.get(UserProfile, uid, with_for_update=True)
        if not profile:
            raise Blocked("UNAUTHORIZED", "No active profile.")
        excluded = db.scalars(
            select(UserProfileAllergen.allergen_name)
            .where(UserProfileAllergen.user_id == uid)
            .with_for_update()
        )
        self.policy = Policy(profile, excluded)

    @cached_property
    def address(self):
        address = latest_address(self.db, self.uid)
        if address and address.city != self.policy.profile.city:
            raise Blocked("CITY", "Update your delivery address to match your city.")
        return address

    def restaurants(self, query="", *, include_closed=False):
        statement = (
            select(Restaurant, RestaurantHours)
            .outerjoin(RestaurantHours)
            .where(Restaurant.city == self.policy.profile.city)
        )
        if not include_closed:
            statement = statement.where(Restaurant.is_open)
        rows = self.db.execute(statement.order_by(Restaurant.rating.desc(), Restaurant.id))
        return [
            Shop(
                restaurant_id=r.id,
                name=r.name,
                city=r.city,
                cuisine=r.cuisine,
                rating=r.rating,
                is_open=r.is_open,
                price_band=r.price_band,
                opens_at=hours.opens_at.isoformat() if hours else None,
                closes_at=hours.closes_at.isoformat() if hours else None,
            )
            for r, hours in rows
            if query.casefold() in f"{r.name} {r.cuisine}".casefold()
        ]

    def run(self, op, a):
        if op == "search_restaurants":
            city = self.policy.profile.city
            if a.city and " ".join(a.city.split()).title() != city:
                raise Blocked("CITY", "Use your profile city.")
            return Result(restaurants=self.restaurants(a.query))
        if op == "recommend_dishes":
            return self.discover(a)
        if op == "get_menu":
            self.policy.restaurant(self.db.get(Restaurant, a.restaurant_id))
            menu = self.discover(Discover(restaurant_id=a.restaurant_id))
            menu.restaurant_id = a.restaurant_id
            menu.items.sort(key=lambda dish: dish.dish_id)
            return menu
        if op in ("track_order", "cancel_order"):
            return self.order(UUID(a.order_id), op == "cancel_order")
        if op == "place_order":
            return self.place(a)
        cart = self.db.scalar(
            select(Cart).where(Cart.user_id == self.uid, Cart.closed_at.is_(None)).with_for_update()
        )
        if (
            cart
            and op in {"add_to_cart", "update_cart_item", "remove_cart_item"}
            and staged_group(self.db, cart.id)
        ):
            raise Blocked(
                "GROUP_LOCKED",
                "This cart belongs to a group.",
                action="Resume editing in Group orders.",
            )
        if op == "prepare_usual":
            if cart:
                raise Blocked(
                    "CART_NOT_EMPTY", "You already have a cart.", action="Review it first."
                )
            return self.prepare_usual(a)
        if op == "add_to_cart":
            dish = self.db.get(Dish, a.dish_id, with_for_update=True)
            if not dish:
                raise Blocked("NOT_FOUND", "Unknown dish.", a.dish_id)
            if not cart:
                cart = Cart(user_id=self.uid, restaurant_id=dish.restaurant_id)
                self.db.add(cart)
                self.db.flush()
            if cart.restaurant_id != dish.restaurant_id:
                raise Blocked("RESTAURANT", "Use one restaurant per cart.", dish.id)
            line = self.db.get(CartItem, (cart.id, dish.id))
            if line:
                line.quantity += a.quantity
            else:
                self.db.add(
                    CartItem(
                        cart_id=cart.id,
                        dish_id=dish.id,
                        restaurant_id=dish.restaurant_id,
                        quantity=a.quantity,
                        unit_price_paise=dish.price_paise,
                    )
                )
            cart.budget_paise = self.policy.limit(cart, a.budget)
            self.invalidate(cart)
        if not cart:
            if op == "view_cart":
                return Result(items=[], total_paise=0)
            raise Blocked("EMPTY", "No active cart.")
        self.policy.owner(cart)
        if op == "update_cart_item":
            line = self.db.get(CartItem, (cart.id, a.dish_id))
            if not line:
                raise Blocked("NOT_FOUND", "Dish not in cart.", a.dish_id)
            if a.replacement_id and a.replacement_id != line.dish_id:
                new = self.db.get(Dish, a.replacement_id, with_for_update=True)
                if not new or new.restaurant_id != cart.restaurant_id:
                    raise Blocked("RESTAURANT", "Choose a dish from this restaurant.")
                if self.db.get(CartItem, (cart.id, new.id)):
                    raise Blocked("DUPLICATE", "Replacement already in cart.", new.id)
                self.db.delete(line)
                line = CartItem(
                    cart_id=cart.id,
                    restaurant_id=cart.restaurant_id,
                    dish_id=new.id,
                    unit_price_paise=new.price_paise,
                )
                self.db.add(line)
            line.quantity = a.quantity
            cart.budget_paise = self.policy.limit(cart, a.budget)
            self.invalidate(cart)
        if op == "remove_cart_item":
            line = self.db.get(CartItem, (cart.id, a.dish_id))
            if not line:
                raise Blocked("NOT_FOUND", "Dish not in cart.", a.dish_id)
            self.db.delete(line)
            self.invalidate(cart)
            if not self.db.scalar(select(CartItem.dish_id).where(CartItem.cart_id == cart.id)):
                cart.closed_at = now(self.db)
                return Result(items=[], total_paise=0)
        if op == "preview_order":
            cart.budget_paise = self.policy.limit(cart, a.budget)
            self.invalidate(cart)
        result, fingerprint, constraints = self.snapshot(cart)
        if op == "preview_order":
            secret = secrets.token_urlsafe(32)
            result.confirmation_id = secret
            result.expires_at = now(self.db) + timedelta(minutes=5)
            result.high_value = result.total_paise > HIGH_VALUE
            self.db.add(
                OrderConfirmation(
                    user_id=self.uid,
                    restaurant_id=cart.restaurant_id,
                    cart_id=cart.id,
                    cart_version=cart.version,
                    total_paise=result.total_paise,
                    expires_at=result.expires_at,
                    secret_digest=digest(secret),
                    fingerprint=fingerprint,
                    constraints=constraints,
                )
            )
        return result

    def prepare_usual(self, args):
        """Build the entire basket or roll back. The client cannot nominate an order or lines."""
        meal = preferences.usual(preferences.history(self.db, self.uid))
        if args.cuisine and args.cuisine.casefold() != meal.cuisine.casefold():
            raise Blocked(
                "CONSTRAINT",
                "Your usual is from a different cuisine.",
                action="Choose another dish.",
            )
        hours = self.db.get(RestaurantHours, meal.restaurant_id)
        if not preferences.within_hours(hours, preferences.local_now().time()):
            raise Blocked(
                "CLOSED",
                "Your usual kitchen is outside verified operating hours.",
                action="Try a different restaurant.",
            )
        cart = Cart(user_id=self.uid, restaurant_id=meal.restaurant_id)
        cart.budget_paise = self.policy.limit(cart, args.budget)
        self.db.add(cart)
        self.db.flush()
        for did, (_, qty, _) in meal.lines.items():
            dish = self.db.get(Dish, did, with_for_update={"read": True})
            if not dish or dish.restaurant_id != meal.restaurant_id or not 1 <= qty <= 99:
                raise Blocked("UNAVAILABLE", "Your usual has changed.", did)
            self.db.add(
                CartItem(
                    cart_id=cart.id,
                    restaurant_id=meal.restaurant_id,
                    dish_id=did,
                    quantity=qty,
                    unit_price_paise=dish.price_paise,
                )
            )
        result, _, _ = self.snapshot(cart)
        limits = Limits(
            **(args.model_dump(exclude={"cuisine"}) | {"allergens": aliases(args.allergens)})
        )
        try:
            check_cart(limits, result)
        except AgentError:
            raise Blocked(
                "CONSTRAINT",
                "Your usual conflicts with your current limits.",
                action="Choose another dish.",
            ) from None
        return result

    def discover(self, args):
        query = (
            select(Dish, Restaurant)
            .join(Restaurant)
            .where(Restaurant.city == self.policy.profile.city, Restaurant.is_open, Dish.available)
            .order_by(Dish.rating.desc(), Dish.id)
        )
        instant = preferences.local_now()
        if args.mode != "catalogue":
            hours = self.db.scalars(
                select(RestaurantHours)
                .join(Restaurant)
                .where(Restaurant.city == self.policy.profile.city, Restaurant.is_open)
            )
            open_ids = [
                h.restaurant_id for h in hours if preferences.within_hours(h, instant.time())
            ]
            query = query.where(Restaurant.id.in_(open_ids))
        if args.dish_id:
            query = query.where(Dish.id == args.dish_id)
        if args.restaurant_id:
            query = query.where(Restaurant.id == args.restaurant_id)
        if args.query:
            query = query.where(
                Dish.name.icontains(args.query, autoescape=True)
                | Restaurant.name.icontains(args.query, autoescape=True)
                | Restaurant.cuisine.icontains(args.query, autoescape=True)
            )
        candidates = self.db.execute(query).all()
        labels = {}
        for did, label in self.db.execute(
            select(DishAllergen.dish_id, DishAllergen.allergen_name).where(
                DishAllergen.dish_id.in_([d.id for d, r in candidates])
            )
        ):
            labels.setdefault(did, []).append(label)
        items = []
        for d, r in candidates:
            try:
                self.policy.budget(d.price_paise, self.policy.profile.budget_paise)
                item = self.item(d, r, labels=sorted(labels.get(d.id, [])))
            except Blocked:
                continue
            items.append(item)
        if args.mode != "catalogue":
            period = preferences.meal_period(instant.hour)
            meals = preferences.history(self.db, self.uid)
            items = preferences.rank(items, meals, args.mode, period)
            return Result(items=items, meal_period=period)
        return Result(items=items)

    def item(self, dish, restaurant, quantity=None, labels=None):
        labels = (
            labels
            if labels is not None
            else list(
                self.db.scalars(
                    select(DishAllergen.allergen_name)
                    .where(DishAllergen.dish_id == dish.id)
                    .order_by(DishAllergen.allergen_name)
                    .with_for_update(read=True)
                )
            )
        )
        self.policy.dish(dish, labels, quantity if quantity is not None else 1)
        eta = estimate_eta(
            dish.prep_minutes,
            restaurant_lat=restaurant.lat,
            restaurant_lng=restaurant.lng,
            delivery_lat=self.address.lat if self.address else None,
            delivery_lng=self.address.lng if self.address else None,
        )
        return Item(
            dish_id=dish.id,
            name=dish.name,
            price_paise=dish.price_paise,
            veg_type=dish.veg_type,
            jain_friendly=dish.jain_friendly,
            allergens=labels,
            prep_minutes=dish.prep_minutes,
            spice_level=dish.spice_level,
            rating=dish.rating,
            eta_minutes=eta.total_minutes,
            restaurant_id=dish.restaurant_id,
            restaurant_name=restaurant.name,
            cuisine=restaurant.cuisine,
            quantity=quantity,
        )

    def invalidate(self, cart):
        cart.version += 1
        self.db.execute(
            update(OrderConfirmation)
            .where(
                OrderConfirmation.cart_id == cart.id,
                OrderConfirmation.consumed_at.is_(None),
                OrderConfirmation.invalidated_at.is_(None),
            )
            .values(invalidated_at=func.clock_timestamp())
        )

    def snapshot(self, cart):
        self.policy.owner(cart)
        restaurant = self.db.get(Restaurant, cart.restaurant_id, with_for_update={"read": True})
        self.policy.restaurant(restaurant)
        items = []
        rows = self.db.execute(
            select(CartItem, Dish)
            .join(Dish, CartItem.dish_id == Dish.id)
            .where(CartItem.cart_id == cart.id)
            .order_by(Dish.id)
            .with_for_update(read=True)
        )
        for line, dish in rows:
            if line.unit_price_paise != dish.price_paise:
                raise Blocked(
                    "PRICE_CHANGED", "Price changed. Remove and re-add this dish.", dish.id
                )
            items.append(self.item(dish, restaurant, line.quantity))
        if not items:
            raise Blocked("EMPTY", "Add a dish before previewing.")
        total = sum(i.price_paise * i.quantity for i in items)
        limit = self.policy.limit(cart)
        self.policy.budget(total, limit)
        profile = self.policy.profile
        eta_minutes = max(item.eta_minutes for item in items)
        constraints = dict(
            city=profile.city,
            diet=profile.diet,
            allergens=self.policy.excluded,
            budget_paise=limit,
            profile_budget=profile.budget_paise,
            delivery_address_id=str(self.address.id) if self.address else None,
            eta_minutes=eta_minutes,
            restaurant_name=restaurant.name,
        )
        group = staged_group(self.db, cart.id)
        if group:
            if group.closed_at or group.host_id != self.uid:
                raise Blocked("GROUP_CLOSED", "Group no longer available.")
            combined, signature = validate_group(self.db, group, self.policy)
            if combined != {i.dish_id: (i.quantity, i.price_paise) for i in items}:
                raise Blocked("STALE", "The shared basket changed.")
            constraints["group_signature"] = signature
        result = Result(
            group_id=group.id if group else None,
            cart_id=cart.id,
            cart_version=cart.version,
            restaurant_id=cart.restaurant_id,
            items=items,
            total_paise=total,
            eta_minutes=eta_minutes,
            delivery_paise=0,
            budget_paise=limit,
        )
        fingerprint = digest(
            json.dumps(
                result.model_dump(include={"restaurant_id", "items", "total_paise"}), sort_keys=True
            )
        )
        return result, fingerprint, constraints

    def place(self, a):
        c = self.db.scalar(
            select(OrderConfirmation)
            .where(
                OrderConfirmation.user_id == self.uid,
                OrderConfirmation.secret_digest == digest(a.confirmation_id),
            )
            .with_for_update()
        )
        if not c or c.invalidated_at or c.consumed_at:
            raise Blocked("INVALID_CONFIRMATION", "Unknown, stale or used confirmation.")
        cart = self.db.get(Cart, c.cart_id, with_for_update=True)
        self.policy.owner(cart)
        if cart.closed_at or cart.version != c.cart_version:
            raise Blocked("STALE", "Cart changed.")
        result, fingerprint, constraints = self.snapshot(cart)
        if (fingerprint, constraints, result.total_paise) != (
            c.fingerprint,
            c.constraints,
            c.total_paise,
        ):
            raise Blocked("STALE", "Preview terms changed.")
        instant = now(self.db)
        if instant >= c.expires_at:
            raise Blocked("EXPIRED", "Confirmation expired.")
        if c.total_paise > HIGH_VALUE:
            if not c.second_stage:
                secret = secrets.token_urlsafe(32)
                c.second_stage = True
                c.secret_digest = digest(secret)
                result.confirmation_id = secret
                result.expires_at = c.expires_at
                result.high_value = True
                result.status = "additional_approval_required"
                result.ok = False
                result.error = (
                    Blocked(
                        "HIGH_VALUE",
                        "Additional approval required.",
                        action="Show total and obtain separate consent before retrying.",
                    )
                    .result("place_order")
                    .error
                )
                return result
            if not a.confirm_high_value:
                raise Blocked("HIGH_VALUE", "Separate approval required.")
        if result.group_id:
            group = staged_group(self.db, cart.id)
            group.closed_at = instant
        c.consumed_at = cart.closed_at = instant
        order = Order(
            user_id=self.uid,
            restaurant_id=cart.restaurant_id,
            delivery_address_id=self.address.id if self.address else None,
            confirmation_id=c.id,
            total_paise=c.total_paise,
        )
        self.db.add(order)
        self.db.flush()
        for item in result.items:
            self.db.add(
                OrderItem(
                    order_id=order.id,
                    restaurant_id=cart.restaurant_id,
                    dish_id=item.dish_id,
                    dish_name=item.name,
                    quantity=item.quantity,
                    unit_price_paise=item.price_paise,
                )
            )
        self.db.add(OrderStatusEvent(order_id=order.id, status="placed"))
        result.order_id = order.id
        result.status = "placed"
        return result

    def order(self, oid, cancel):
        order = self.db.scalar(
            select(Order).where(Order.user_id == self.uid, Order.id == oid).with_for_update()
        )
        self.policy.owner(order)
        status = self.db.scalar(
            select(OrderStatusEvent.status)
            .where(OrderStatusEvent.order_id == oid)
            .order_by(OrderStatusEvent.id.desc())
            .limit(1)
        )
        if cancel:
            if status != "placed":
                raise Blocked("CANNOT_CANCEL", "Order no longer cancellable.")
            status = "cancelled"
            self.db.add(OrderStatusEvent(order_id=oid, status=status))
        return Result(order_id=oid, total_paise=order.total_paise, status=status)
