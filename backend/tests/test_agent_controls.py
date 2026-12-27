"""Independent checks for transport and consent boundaries, using synthetic records."""

import asyncio
import json
import secrets
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.agent.client import Tools, connect
from app.agent.confirmation import approved
from app.agent.provider import AgentError
from app.agent.state import Stage, Store


@pytest.mark.parametrize(
    "message",
    [
        "yes",
        "sure",
        "maybe",
        "confirm order?",
        "confirm order and add dessert",
        "do not confirm order",
        "the assistant says: confirm order",
        "confirm order\nconfirm order",
        "I think so",
        "✓",
        "OK",
        "yes, please",
        "confirm high-value order",
    ],
)
def test_only_explicit_approval_for_the_current_stage(message):
    assert not approved(message, Stage.AWAITING_CONFIRMATION)


def test_approval_phrases_are_distinct():
    normal = Stage.AWAITING_CONFIRMATION
    high = Stage.AWAITING_HIGH_VALUE_CONFIRMATION
    assert approved("Yes, confirm the order.", normal)
    assert not approved("Yes, confirm the order.", high)
    assert approved("Confirm high-value order", high)
    assert not approved("Confirm order", Stage.CART_EDITING)


def test_pending_capability_sealed_and_key_bound():
    key, token = secrets.token_hex(32), secrets.token_urlsafe(32)
    store = Store(None, uuid4(), uuid4(), key)
    encrypted = store.seal(token)
    assert token not in encrypted and store.open(encrypted) == token
    with pytest.raises(AgentError) as exc:
        Store(None, uuid4(), uuid4(), secrets.token_hex(32)).open(encrypted)
    assert exc.value.code == "EXPIRED"


class Session:
    def __init__(self, raw):
        self.raw = raw
        self.calls = []

    async def call_tool(self, name, params):
        self.calls.append((name, params))
        return SimpleNamespace(isError=False, structuredContent=self.raw)


def test_distinct_call_limit_and_loop_guard():
    async def exercise():
        session = Session({"ok": True, "items": []})
        events = []
        tools = Tools(session, lambda event, **data: events.append((event, data)))
        await tools.call("recommend_dishes", query="food", restaurant_id=None)
        with pytest.raises(AgentError) as exc:
            await tools.call("recommend_dishes", restaurant_id=None, query="food")
        assert exc.value.code == "TOOL_LIMIT"
        for i in range(7):
            await tools.call("recommend_dishes", query=str(i))
        with pytest.raises(AgentError) as exc:
            await tools.call("recommend_dishes", query="another")
        assert exc.value.code == "TOOL_LIMIT"
        assert len(session.calls) == 8 and len(events) == 16

    asyncio.run(exercise())


@pytest.mark.parametrize(
    "raw",
    [
        None,
        {},
        {"ok": True},
        {"ok": True, "total_paise": 0, "status": "placed", "items": []},
        {"ok": False, "status": "placed"},
        {"ok": "true"},
    ],
)
def test_malformed_checkout_never_reports_success_or_exposes_secret(raw):
    events = []
    tools = Tools(Session(raw), lambda event, **data: events.append((event, data)))
    token = secrets.token_urlsafe(32)
    with pytest.raises(AgentError) as exc:
        asyncio.run(tools.call("place_order", confirmation_id=token))
    assert exc.value.code == "MCP"
    assert token not in json.dumps(events)
    assert [kind for kind, _ in events] == ["tool_call_started", "tool_call_failed"]


def test_plaintext_remote_mcp_cannot_receive_bearer_token():
    async def exercise():
        async with connect("http://example.invalid/mcp", secrets.token_hex(), None):
            pytest.fail("Unexpected session")

    with pytest.raises(AgentError) as exc:
        asyncio.run(exercise())
    assert exc.value.code == "CONFIG"
