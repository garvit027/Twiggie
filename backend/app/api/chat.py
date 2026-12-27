"""Authenticated POST streaming. The worker owns its MCP task group for the whole turn."""

import asyncio
import json
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from app.agent.client import connect
from app.agent.orchestrator import turn
from app.agent.provider import AgentError
from app.agent.state import Stage, Store
from app.api.commerce import COOKIE, request_user
from app.core.config import public_model

router = APIRouter()


class ProviderInfo(BaseModel):
    provider: Literal["local", "self_hosted", "hybrid"]
    model: str | None
    configured: bool


@router.get("/api/chat/provider")
def active_provider(request: Request, response: Response) -> ProviderInfo:
    request_user(request)
    response.headers["Cache-Control"] = "private, no-store"
    selected = request.app.state.provider
    return ProviderInfo(
        provider=selected.name,
        model=public_model(selected.name, selected.model),
        configured=selected.configured,
    )


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    conversation_id: UUID | None = None
    message: str = Field(min_length=1, max_length=2000, pattern=r"^[^\x00]+$")


type Event = Literal[
    "message_delta",
    "tool_call_started",
    "tool_call_completed",
    "tool_call_failed",
    "recommendation",
    "cart_updated",
    "confirmation_required",
    "order_placed",
    "error",
    "done",
    "model_usage",
]


def failure(exc):
    if isinstance(exc, BaseExceptionGroup):
        return failure(exc.exceptions[0])
    if isinstance(exc, AgentError):
        return exc
    if isinstance(exc, TimeoutError):
        return AgentError("TIMEOUT", "Request timed out. Check current status before retrying.")
    return AgentError(
        "UNAVAILABLE", "The service is unavailable. Check current status before retrying."
    )


@router.post("/api/chat", response_class=StreamingResponse)
async def chat(body: Message, request: Request):
    app = request.app.state
    uid = request_user(request)
    if app.engine is None:
        raise HTTPException(503)
    request_id = uuid4()
    store = Store(app.engine, uid, request_id, app.key)
    try:
        cid, state = await run_in_threadpool(store.begin, body.conversation_id, body.message)
    except AgentError as exc:
        raise HTTPException(
            {"BUSY": 409, "UNAUTHORIZED": 401}.get(exc.code, 404), str(exc)
        ) from None
    queue = asyncio.Queue()
    auth = request.headers.get("authorization") or f"Bearer {request.cookies[COOKIE]}"
    usage = {}
    preview = {}

    def publish(kind: Event, **data):
        if kind == "model_usage":
            usage.update(data["usage"])
        envelope = {"request_id": str(request_id), "conversation_id": str(cid), **data}
        queue.put_nowait(f"event: {kind}\ndata: {json.dumps(envelope, ensure_ascii=False)}\n\n")

    def emit(kind: Event, **data):
        # Only invite a reply once its pending capability has been durably saved.
        if kind == "confirmation_required":
            preview.update(data)
        else:
            publish(kind, **data)

    async def run():
        try:
            # Leave time for MCP after up to 28 seconds of local inference.
            # Persist before the 60s conversation lease expires.
            timeout = 50 if app.provider.name == "self_hosted" else 35
            async with asyncio.timeout(timeout):
                async with connect(app.chat_config.genie_mcp_url, auth, emit) as tools:
                    reply = await turn(body.message, state, store, tools, app.provider, emit)
        except Exception as exc:
            error = failure(exc)
            preview.clear()
            state.pending = None
            state.stage = Stage.CART_EDITING if state.cart_id else Stage.DISCOVERING
            reply = str(error)
            emit("error", code=error.code, message=reply)
        try:
            await run_in_threadpool(store.finish, cid, state, reply)
            if preview:
                publish("confirmation_required", **preview)
            for index in range(0, len(reply), 96):
                emit("message_delta", text=reply[index : index + 96])
        except Exception:
            emit(
                "error", code="PERSISTENCE", message="Could not save the turn. Check order status."
            )
        finally:
            emit("done", stage=state.stage, usage=usage)

    # A dropped stream cannot roll back a committed MCP action. Finish the bounded
    # POST and release its conversation lease even if the reader disconnects.
    task = asyncio.create_task(run())
    app.chat_tasks.add(task)
    task.add_done_callback(app.chat_tasks.discard)
    task.add_done_callback(lambda _: queue.put_nowait(None))

    async def stream():
        while (event := await queue.get()) is not None:
            yield event

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-store",
            "X-Accel-Buffering": "no",
            "X-Request-ID": str(request_id),
        },
    )
