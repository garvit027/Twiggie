"""Authenticated order updates from the same committed event log as receipts."""

import asyncio
from collections.abc import AsyncIterator
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from fastapi.sse import EventSourceResponse, ServerSentEvent
from sqlalchemy import Engine, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.api.commerce import request_user
from app.models.domain import Order, OrderStatusEvent

router = APIRouter()
MAX_CURSOR = 2**63 - 1
PAGE = 100


def subscribe(
    request: Request,
    response: Response,
    after: Annotated[int | None, Query(ge=0, le=MAX_CURSOR)] = None,
    last_event_id: Annotated[int | None, Header(ge=0, le=MAX_CURSOR)] = None,
) -> tuple[UUID, int]:
    """Authenticate and select the initial cursor before sending HTTP headers."""
    uid = request_user(request)
    engine = request.app.state.engine
    if engine is None:
        raise HTTPException(503, "Database unavailable")
    try:
        with Session(engine) as db:
            latest = (
                db.scalar(
                    select(func.max(OrderStatusEvent.id)).join(Order).where(Order.user_id == uid)
                )
                or 0
            )
    except SQLAlchemyError:
        raise HTTPException(503, "Database unavailable") from None
    response.headers["Cache-Control"] = "private, no-store"
    # Native EventSource reconnects take precedence over a URL's initial cursor.
    requested = last_event_id if last_event_id is not None else after
    return uid, latest if requested is None else min(latest, requested)


def read_updates(engine: Engine, uid: UUID, cursor: int) -> list[OrderStatusEvent]:
    with Session(engine) as db:
        return list(
            db.scalars(
                select(OrderStatusEvent)
                .join(Order)
                .where(Order.user_id == uid, OrderStatusEvent.id > cursor)
                .order_by(OrderStatusEvent.id)
                .limit(PAGE)
            )
        )


@router.get("/api/orders/events", response_class=EventSourceResponse)
async def stream(
    request: Request, subscription: Annotated[tuple[UUID, int], Depends(subscribe)]
) -> AsyncIterator[ServerSentEvent]:
    uid, cursor = subscription
    yield ServerSentEvent(
        event="tracking_ready", id=str(cursor), data={"cursor": str(cursor)}, retry=1500
    )
    while True:
        try:
            events = await run_in_threadpool(read_updates, request.app.state.engine, uid, cursor)
        except SQLAlchemyError:
            # End cleanly. EventSource reconnects with the last dispatched ID.
            return
        try:
            if not events:
                request_user(request)
            for event in events:
                # A slow consumer can outlive the token partway through replay.
                request_user(request)
                cursor = event.id
                yield ServerSentEvent(
                    event="order_status",
                    id=str(cursor),
                    data={
                        "event_id": str(cursor),
                        "order_id": str(event.order_id),
                        "status": event.status,
                        "created_at": event.created_at.isoformat(),
                    },
                )
        except HTTPException:
            yield ServerSentEvent(event="session_expired", data={})
            return
        if len(events) < PAGE:
            await asyncio.sleep(1)
