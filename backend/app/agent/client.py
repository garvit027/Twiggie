import asyncio
import json
from contextlib import asynccontextmanager
from time import monotonic
from urllib.parse import urlsplit

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from app.agent.provider import AgentError
from app.schemas.commerce import TOOLS, Result


@asynccontextmanager
async def connect(url, authorization, emit):
    endpoint = urlsplit(url)
    if endpoint.scheme != "https" and not (
        endpoint.scheme == "http" and endpoint.hostname in {"127.0.0.1", "localhost", "::1"}
    ):
        raise AgentError("CONFIG", "MCP requires HTTPS outside loopback.")
    async with httpx.AsyncClient(
        headers={"Authorization": authorization}, trust_env=False, follow_redirects=False, timeout=8
    ) as http:
        async with (
            streamable_http_client(url, http_client=http) as (read, write, _),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            yield Tools(session, emit)


DISCOVERY = {"recommend_dishes", "get_menu", "search_restaurants"}


def validate_response(name, response):
    """Require affirmative, operation-specific evidence before reporting success."""
    raw = response.structuredContent
    if not isinstance(raw, dict) or type(raw.get("ok")) is not bool:
        raise ValueError
    result = Result.model_validate(raw)
    if response.isError == result.ok or result.ok == (result.error is not None):
        raise ValueError
    if not result.ok:
        if name != "place_order" or result.status != "additional_approval_required":
            return result
        if result.error.code != "HIGH_VALUE" or not result.high_value:
            raise ValueError
    if name == "search_restaurants":
        if result.restaurants is None:
            raise ValueError
    elif name in {"get_menu", "recommend_dishes"}:
        if result.items is None:
            raise ValueError
    elif name in {"cancel_order", "track_order"}:
        if not result.order_id or not result.status:
            raise ValueError
    else:
        if result.items is None or any(
            not i.quantity or i.quantity < 1 or i.price_paise <= 0 for i in result.items
        ):
            raise ValueError
        if sum(i.quantity * i.price_paise for i in result.items) != result.total_paise:
            raise ValueError
        if result.items and (not result.cart_id or not result.cart_version):
            raise ValueError
        if not result.items and name not in {"view_cart", "remove_cart_item"}:
            raise ValueError
        if name == "preview_order" or not result.ok:
            if not result.confirmation_id or not result.expires_at:
                raise ValueError
        elif name == "place_order" and (not result.order_id or result.status != "placed"):
            raise ValueError
    return result


class Tools:
    def __init__(self, session, emit):
        self.session, self.emit = session, emit
        self.seen = set()

    async def call(self, name, **params):
        key = (name, json.dumps(params, sort_keys=True))
        if key in self.seen or len(self.seen) >= 8:
            raise AgentError("TOOL_LIMIT", "Please clarify your request.")
        self.seen.add(key)
        TOOLS[name][0].model_validate(params)
        meta = {"tool": name, "call": len(self.seen)}
        self.emit(
            "tool_call_started",
            **meta,
            inputs={k: v for k, v in params.items() if k != "confirmation_id"},
        )
        start = monotonic()
        try:
            async with asyncio.timeout(8):
                response = await self.session.call_tool(name, params)
            result = validate_response(name, response)
            if result.ok and name in {"track_order", "cancel_order"}:
                if str(result.order_id) != params["order_id"]:
                    raise ValueError
                if name == "cancel_order" and result.status != "cancelled":
                    raise ValueError
        except Exception:
            self.emit(
                "tool_call_failed", **meta, elapsed_ms=int((monotonic() - start) * 1000), code="MCP"
            )
            raise AgentError(
                "MCP", "Could not verify the result. Check the cart or order before retrying."
            ) from None
        output = result.model_dump(mode="json", exclude_none=True, exclude={"confirmation_id"})
        for field in ("items", "restaurants"):
            if field in output and name in DISCOVERY:
                # Only emit individual recommendations after conversation-level filtering.
                output[field + "_count"] = len(output.pop(field))
        self.emit(
            "tool_call_completed" if result.ok else "tool_call_failed",
            **meta,
            elapsed_ms=int((monotonic() - start) * 1000),
            output=output,
        )
        if not result.ok and not (
            name == "place_order"
            and result.confirmation_id
            and result.status == "additional_approval_required"
        ):
            raise AgentError(result.error.code, result.error.reason + " " + result.error.action)
        return result
