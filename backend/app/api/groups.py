"""Authenticated, one-restaurant shared drafts with one-use, revocable invitations."""

import secrets
from datetime import datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.commerce import request_user
from app.guardrails.policy import Blocked
from app.models.catalog import Dish, Restaurant
from app.models.domain import Cart, CartItem, UserProfile
from app.models.group import DiningGroup, GroupLine, GroupMember
from app.schemas.commerce import Id, Input, Menu
from app.services.commerce import Commerce, digest, now
from app.services.groups import validate_group

router = APIRouter(prefix="/api/groups")


class Join(Input):
    token: SecretStr = Field(min_length=43, max_length=43)


class Invite(BaseModel):
    token: str
    expires_at: datetime


class Change(Input):
    dish_id: Id
    quantity: int = Field(ge=0, le=99)


class Line(BaseModel):
    owner: str
    mine: bool
    dish_id: str
    name: str
    quantity: int
    price_paise: int


class Group(BaseModel):
    id: UUID
    restaurant_id: str
    restaurant_name: str
    host: bool
    staged: bool
    member_count: int
    total_paise: int
    lines: list[Line]


def session(request: Request, response: Response):
    uid = request_user(request)
    engine = request.app.state.engine
    response.headers["Cache-Control"] = "private, no-store"
    if engine is None:
        raise HTTPException(503, "Database unavailable.")
    try:
        with Session(engine) as db, db.begin():
            if not db.get(UserProfile, uid):
                raise HTTPException(403, "Complete your profile first.")
            yield db, uid
    except Blocked as exc:
        # Do not disclose which participant has which dietary restriction.
        raise HTTPException(409, exc.details["reason"]) from None
    except SQLAlchemyError:
        raise HTTPException(
            503, "Unable to save the group. Check its status before retrying."
        ) from None


Context = Annotated[tuple[Session, UUID], Depends(session, scope="function")]


def accessible(uid):
    return (
        select(DiningGroup)
        .join(GroupMember)
        .where(GroupMember.user_id == uid, DiningGroup.closed_at.is_(None))
    )


def locked(db, uid, gid, *, host_only=False):
    statement = accessible(uid).where(DiningGroup.id == gid)
    host = db.scalar(statement.with_only_columns(DiningGroup.host_id))
    if not host:
        raise HTTPException(404, "Group unavailable.")
    if host_only and uid != host:
        raise HTTPException(403, "Only the group host can do that.")
    # The same profile-first lock order is used during normal checkout.
    service = Commerce(db, host)
    group = db.scalar(statement.with_for_update(of=DiningGroup))
    if not group:
        raise HTTPException(404, "Group unavailable.")
    return group, service


def draft(group):
    if group.staged_cart_id:
        raise HTTPException(409, "The host is reviewing this order. Editing is paused.")


def view(db, group, uid):
    members = db.scalars(
        select(GroupMember.user_id)
        .where(GroupMember.group_id == group.id)
        .order_by(GroupMember.joined_at, GroupMember.user_id)
    )
    guests = [user for user in members if user != group.host_id]
    owners = {user: f"Guest {i}" for i, user in enumerate(guests, 1)}
    owners[group.host_id] = "Host"
    rows = db.execute(
        select(GroupLine, Dish.name)
        .join(Dish, Dish.id == GroupLine.dish_id)
        .where(GroupLine.group_id == group.id)
        .order_by(GroupLine.user_id, GroupLine.dish_id)
    )
    lines = [
        Line(
            owner=owners[line.user_id],
            mine=line.user_id == uid,
            dish_id=line.dish_id,
            name=name,
            quantity=line.quantity,
            price_paise=line.unit_price_paise,
        )
        for line, name in rows
    ]
    return Group(
        id=group.id,
        restaurant_id=group.restaurant_id,
        restaurant_name=db.get(Restaurant, group.restaurant_id).name,
        host=uid == group.host_id,
        staged=group.staged_cart_id is not None,
        member_count=len(owners),
        total_paise=sum(line.quantity * line.price_paise for line in lines),
        lines=lines,
    )


@router.get("")
def active_groups(ctx: Context) -> list[Group]:
    db, uid = ctx
    groups = db.scalars(
        accessible(uid)
        .order_by(DiningGroup.created_at.desc(), DiningGroup.id)
        .with_for_update(read=True, of=DiningGroup)
    )
    return [view(db, group, uid) for group in groups]


@router.get("/{gid}")
def details(gid: UUID, ctx: Context) -> Group:
    db, uid = ctx
    group = db.scalar(
        accessible(uid).where(DiningGroup.id == gid).with_for_update(read=True, of=DiningGroup)
    )
    if not group:
        raise HTTPException(404, "Group unavailable.")
    return view(db, group, uid)


@router.post("")
def create(body: Menu, ctx: Context) -> Group:
    db, uid = ctx
    service = Commerce(db, uid)
    service.policy.restaurant(db.get(Restaurant, body.restaurant_id))
    group = DiningGroup(host_id=uid, restaurant_id=body.restaurant_id)
    db.add(group)
    db.flush()
    db.add(GroupMember(group_id=group.id, user_id=uid))
    return view(db, group, uid)


@router.post("/{gid}/invite")
def invite(gid: UUID, ctx: Context) -> Invite:
    db, uid = ctx
    group, _ = locked(db, uid, gid, host_only=True)
    draft(group)
    token = secrets.token_urlsafe(32)
    group.invite_expires_at = now(db) + timedelta(minutes=15)
    group.invite_digest = digest(token)
    return Invite(token=token, expires_at=group.invite_expires_at)


@router.post("/join")
def join(body: Join, ctx: Context) -> Group:
    db, uid = ctx
    service = Commerce(db, uid)
    group = db.scalar(
        select(DiningGroup)
        .where(
            DiningGroup.invite_digest == digest(body.token.get_secret_value()),
            DiningGroup.closed_at.is_(None),
            DiningGroup.staged_cart_id.is_(None),
        )
        .with_for_update()
    )
    if not group or not group.invite_expires_at or group.invite_expires_at <= now(db):
        raise HTTPException(404, "Invitation invalid or expired. Ask the host for a new link.")
    service.policy.restaurant(db.get(Restaurant, group.restaurant_id))
    if db.get(GroupMember, (group.id, uid)):
        raise HTTPException(409, "You are already in this group.")
    db.add(GroupMember(group_id=group.id, user_id=uid))
    group.invite_digest = group.invite_expires_at = None
    return view(db, group, uid)


@router.put("/{gid}/items")
def change(gid: UUID, body: Change, ctx: Context) -> Group:
    db, uid = ctx
    group, service = locked(db, uid, gid)
    draft(group)
    line = db.get(GroupLine, (gid, uid, body.dish_id))
    if not body.quantity:
        if not line:
            raise HTTPException(404, "Item unavailable.")
        db.delete(line)
    else:
        if not line:
            dish = db.get(Dish, body.dish_id)
            if not dish or dish.restaurant_id != group.restaurant_id:
                raise HTTPException(409, "Choose a dish from this restaurant.")
            line = GroupLine(
                group_id=gid,
                user_id=uid,
                dish_id=dish.id,
                restaurant_id=dish.restaurant_id,
                unit_price_paise=dish.price_paise,
            )
            db.add(line)
        line.quantity = body.quantity
        validate_group(db, group, service.policy)
    return view(db, group, uid)


@router.post("/{gid}/stage")
def stage(gid: UUID, ctx: Context) -> Group:
    db, uid = ctx
    group, service = locked(db, uid, gid, host_only=True)
    draft(group)
    if db.scalar(select(Cart.id).where(Cart.user_id == uid, Cart.closed_at.is_(None))):
        raise HTTPException(409, "Finish or empty your current cart before group checkout.")
    items, _ = validate_group(db, group, service.policy)
    if not items:
        raise HTTPException(409, "Add a dish first.")
    cart = Cart(user_id=uid, restaurant_id=group.restaurant_id)
    db.add(cart)
    db.flush()
    for did, (quantity, price) in items.items():
        db.add(
            CartItem(
                cart_id=cart.id,
                dish_id=did,
                restaurant_id=cart.restaurant_id,
                quantity=quantity,
                unit_price_paise=price,
            )
        )
    group.staged_cart_id = cart.id
    group.invite_digest = group.invite_expires_at = None
    service.snapshot(cart)
    return view(db, group, uid)


@router.post("/{gid}/{action}", response_model=Group)
def manage(
    gid: UUID, action: Literal["close", "release", "leave"], ctx: Context
) -> Group | Response:
    db, uid = ctx
    group, service = locked(db, uid, gid, host_only=action != "leave")
    if action == "leave":
        draft(group)
        if group.host_id == uid:
            raise HTTPException(409, "Close the group instead.")
        db.delete(db.get(GroupMember, (gid, uid)))
        return Response(status_code=204)
    if group.staged_cart_id:
        cart = db.get(Cart, group.staged_cart_id, with_for_update=True)
        service.policy.owner(cart)
        if cart.closed_at:
            raise HTTPException(409, "This cart has already closed.")
        service.invalidate(cart)
        cart.closed_at = now(db)
        group.staged_cart_id = None
    elif action == "release":
        raise HTTPException(409, "This group is already editable.")
    if action == "close":
        group.closed_at = now(db)
        group.invite_digest = group.invite_expires_at = None
        return Response(status_code=204)
    return view(db, group, uid)
