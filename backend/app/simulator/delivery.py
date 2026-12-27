"""Advance existing simulated orders, even when nobody has the browser open."""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta

from sqlalchemy import Engine, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.models.domain import Order, UserProfile
from app.models.domain import OrderStatusEvent as Event

NEXT_STATUS = {
    "placed": "accepted",
    "accepted": "preparing",
    "preparing": "out_for_delivery",
    "out_for_delivery": "delivered",
}
logger = logging.getLogger(__name__)


def advance(engine: Engine, step_seconds: float) -> int:
    """Write at most one due transition per order, using PostgreSQL time."""
    if step_seconds <= 0:
        return 0
    latest_id = (
        select(Event.id)
        .where(Event.order_id == Order.id)
        .order_by(Event.id.desc())
        .limit(1)
        .correlate(Order)
        .scalar_subquery()
    )
    due = (
        select(Order.id, Event.status)
        .join(Event, Event.id == latest_id)
        .where(
            Event.status.in_(NEXT_STATUS),
            Event.created_at <= func.statement_timestamp() - timedelta(seconds=step_seconds),
        )
        .order_by(Event.created_at, Event.id)
    )
    with Session(engine) as db, db.begin():
        # Commerce acquires these same locks for cancellation. The profile lock
        # also serializes event ID allocation and commit order for each owner's SSE cursor.
        ids = db.scalars(
            due.join(UserProfile, UserProfile.user_id == Order.user_id)
            .limit(100)
            .with_for_update(of=(UserProfile, Order), skip_locked=True)
        ).all()
        if not ids:
            return 0
        # READ COMMITTED uses a fresh snapshot here. Cancellation or another
        # simulator could have committed after the first query started.
        rows = db.execute(due.where(Order.id.in_(ids))).all()
        for oid, status in rows:
            db.add(
                Event(order_id=oid, status=NEXT_STATUS[status], created_at=func.clock_timestamp())
            )
        return len(rows)


@asynccontextmanager
async def simulate_deliveries(engine: Engine | None, step_seconds: float) -> AsyncIterator[None]:
    if engine is None or step_seconds <= 0:
        yield
        return

    stop = asyncio.Event()

    async def run():
        interval = max(0.1, min(step_seconds, 1.0))
        delay = interval
        while not stop.is_set():
            try:
                await asyncio.wait_for(stop.wait(), timeout=delay)
                return
            except TimeoutError:
                pass
            try:
                await run_in_threadpool(advance, engine, step_seconds)
                delay = interval
            except SQLAlchemyError:
                # Do not log exceptions that can include connection or account details.
                logger.warning("Delivery simulation unavailable. Retrying after a delay.")
                delay = min(30, delay * 2)

    task = asyncio.create_task(run())
    try:
        yield
    finally:
        stop.set()
        await task
