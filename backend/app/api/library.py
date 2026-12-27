"""Owner-scoped read models used by the browser. All writes stay in the shared services."""

from collections import defaultdict
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.agent.state import Stage
from app.api import commerce
from app.guardrails.policy import Blocked
from app.models.catalog import Dish, Restaurant
from app.models.domain import (
    Conversation,
    ConversationMessage,
    DeliveryAddress,
    Order,
    OrderConfirmation,
    OrderItem,
    OrderStatusEvent,
)
from app.schemas.commerce import Discover, Item, Shop
from app.services import preferences
from app.services.commerce import Commerce
from app.simulator.eta import estimate_eta

router = APIRouter(prefix="/api")


class Catalogue(BaseModel):
    restaurants: list[Shop]
    items: list[Item]


class Thread(BaseModel):
    id: UUID
    title: str


class Message(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class Transcript(BaseModel):
    order_id: UUID | None = None
    stage: Stage
    messages: list[Message]


class Line(BaseModel):
    dish_id: str
    name: str
    quantity: int
    price_paise: int


class Event(BaseModel):
    status: str
    created_at: datetime


class Receipt(BaseModel):
    order_id: UUID
    status: str
    total_paise: int
    created_at: datetime
    restaurant_name: str
    address: str | None
    city: str
    eta_minutes: int
    items: list[Line]
    events: list[Event]


def reader(request: Request, response: Response):
    uid = commerce.request_user(request)
    engine = request.app.state.engine
    if engine is None:
        raise HTTPException(503, "Database unavailable")
    response.headers["Cache-Control"] = "private, no-store"
    try:
        with Session(engine) as db:
            yield db, uid
    except SQLAlchemyError:
        raise HTTPException(503, "Database unavailable") from None


Reader = Annotated[tuple[Session, UUID], Depends(reader)]


@router.get("/me/preferences")
def meal_preferences(reader: Reader) -> preferences.Preferences:
    db, uid = reader
    return preferences.summary(preferences.history(db, uid), preferences.local_now())


@router.get("/catalogue")
def catalogue(reader: Reader) -> Catalogue:
    db, uid = reader
    try:
        service = Commerce(db, uid)
        # Closed restaurants are visible, but only open kitchens offer eligible dishes.
        return Catalogue(
            restaurants=service.restaurants(include_closed=True),
            items=service.discover(Discover()).items,
        )
    except Blocked as exc:
        raise HTTPException(409, exc.details["reason"]) from None


@router.get("/conversations")
def conversations(reader: Reader) -> list[Thread]:
    db, uid = reader
    title = (
        select(func.left(ConversationMessage.content, 80))
        .where(
            ConversationMessage.conversation_id == Conversation.id,
            ConversationMessage.role == "user",
        )
        .order_by(ConversationMessage.id)
        .limit(1)
        .scalar_subquery()
    )
    rows = db.execute(
        select(Conversation.id, title)
        .where(Conversation.user_id == uid)
        .order_by(Conversation.updated_at.desc(), Conversation.id)
    )
    return [Thread(id=cid, title=title) for cid, title in rows if title]


@router.get("/conversations/{conversation_id}", response_model_exclude_none=True)
def conversation(conversation_id: UUID, reader: Reader) -> Transcript:
    db, uid = reader
    # Never serialize raw state, tool messages or sealed approval capabilities.
    row = db.execute(
        select(
            func.coalesce(Conversation.state["stage"].as_string(), Stage.DISCOVERING.value),
            Conversation.state["order_id"].as_string(),
        ).where(Conversation.id == conversation_id, Conversation.user_id == uid)
    ).one_or_none()
    if row is None:
        raise HTTPException(404, "Conversation unavailable")
    rows = db.execute(
        select(ConversationMessage.role, ConversationMessage.content)
        .where(
            ConversationMessage.conversation_id == conversation_id,
            ConversationMessage.role.in_(("user", "assistant")),
        )
        .order_by(ConversationMessage.id)
    )
    return Transcript(
        stage=row[0],
        order_id=row[1],
        messages=[Message(role=role, content=content) for role, content in rows],
    )


@router.get("/orders")
def orders(reader: Reader) -> list[Receipt]:
    db, uid = reader
    terms = OrderConfirmation.constraints
    rows = db.execute(
        select(
            Order,
            func.coalesce(terms["restaurant_name"].as_string(), Restaurant.name),
            DeliveryAddress.address_line,
            func.coalesce(DeliveryAddress.city, terms["city"].as_string(), Restaurant.city),
            terms["eta_minutes"].as_integer(),
        )
        .join(Restaurant, Order.restaurant_id == Restaurant.id)
        .join(OrderConfirmation, Order.confirmation_id == OrderConfirmation.id)
        .outerjoin(DeliveryAddress, Order.delivery_address_id == DeliveryAddress.id)
        .where(Order.user_id == uid)
        .order_by(Order.created_at.desc(), Order.id)
    ).all()
    if not rows:
        return []
    # Bound both child lookups to the authenticated user's order IDs.
    ids = [row[0].id for row in rows]
    events = defaultdict(list)
    for event in db.scalars(
        select(OrderStatusEvent)
        .where(OrderStatusEvent.order_id.in_(ids))
        .order_by(OrderStatusEvent.id)
    ):
        events[event.order_id].append(Event(status=event.status, created_at=event.created_at))

    items = defaultdict(list)
    # Older checkouts did not record an ETA. Only those need the current menu prep time.
    prep = defaultdict(int)
    for line, minutes in db.execute(
        select(OrderItem, Dish.prep_minutes)
        .join(Dish, OrderItem.dish_id == Dish.id)
        .where(OrderItem.order_id.in_(ids))
        .order_by(OrderItem.dish_id)
    ):
        items[line.order_id].append(
            Line(
                dish_id=line.dish_id,
                name=line.dish_name,
                quantity=line.quantity,
                price_paise=line.unit_price_paise,
            )
        )
        prep[line.order_id] = max(prep[line.order_id], minutes)

    if any(not events[oid] or not items[oid] for oid in ids):
        raise HTTPException(503, "Order history is incomplete. Check again later.")

    return [
        Receipt(
            order_id=order.id,
            status=events[order.id][-1].status,
            total_paise=order.total_paise,
            created_at=order.created_at,
            restaurant_name=name,
            address=address,
            city=city,
            eta_minutes=eta or estimate_eta(prep[order.id]).total_minutes,
            items=items[order.id],
            events=events[order.id],
        )
        for order, name, address, city, eta in rows
    ]
