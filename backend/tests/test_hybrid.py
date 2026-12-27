import asyncio
import json
from secrets import token_urlsafe

import httpx
import pytest

from app.agent.provider import AgentError
from app.core.config import Settings
from app.main import create_provider


@pytest.fixture
def live_settings():
    return Settings(
        postgres_password=token_urlsafe(),
        ai_provider="hybrid",
        primary_url="https://first.example/chat/completions",
        primary_model="first",
        primary_key=token_urlsafe(),
        fallback_url="https://second.example/chat/completions",
        fallback_key=token_urlsafe(),
        fallback_model="second",
    )


def response(name="recommend_dishes", arguments="{}"):
    call = {"type": "function", "function": {"name": name, "arguments": arguments}}
    return httpx.Response(
        200,
        json={
            "choices": [
                {
                    "finish_reason": "tool_calls",
                    "message": {"role": "assistant", "tool_calls": [call]},
                }
            ],
            "usage": {"prompt_tokens": 12, "completion_tokens": 5, "total_tokens": 17},
        },
    )


@pytest.fixture
def calls(monkeypatch, live_settings):
    original = httpx.AsyncClient.send
    sent, replies = [], []

    async def send(self, request, **kwargs):
        if request.url.host not in {"first.example", "second.example"}:
            return await original(self, request, **kwargs)
        body = json.loads(request.content)
        sent.append(body["model"])
        key = live_settings.primary_key if sent[-1] == "first" else live_settings.fallback_key
        assert request.headers["authorization"] == "Bearer " + key.get_secret_value()
        assert "cookie" not in request.headers
        assert "place_order" not in {t["function"]["name"] for t in body["tools"]}
        assert "private" not in body["messages"][1]["content"]
        result = replies.pop(0)
        if isinstance(result, Exception):
            raise result
        result.request = request
        return result

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    return sent, replies


def run(provider):
    return asyncio.run(
        provider.plan("something to eat", {"limits": "private", "pending": "private"})
    )


def test_primary(live_settings, calls):
    sent, replies = calls
    replies.append(response())
    plan = run(create_provider(live_settings))
    assert sent == ["first"] and plan.usage["total_token_count"] == 17


@pytest.mark.parametrize(
    "failure",
    [
        httpx.ReadTimeout("timeout"),
        httpx.Response(503),
        httpx.Response(302, headers={"Location": "https://other.example"}),
        response(arguments='{"budget":20,"budget":200}'),
        response(arguments='{"user_id":"x"}'),
        httpx.Response(200, text="invalid"),
    ],
)
def test_switch(live_settings, calls, failure):
    sent, replies = calls
    replies.extend([failure, response("view_cart")])
    assert run(create_provider(live_settings)).name == "view_cart"
    assert sent == ["first", "second"]


def test_cooldown_and_local(live_settings, calls):
    sent, replies = calls
    replies.extend([httpx.Response(429), httpx.Response(401)])
    provider = create_provider(live_settings)
    assert run(provider) is None and run(provider) is None
    assert sent == ["first", "second"]


def test_reject_checkout(live_settings, calls):
    sent, replies = calls
    replies.append(response("place_order"))
    with pytest.raises(AgentError, match="separate user decision"):
        run(create_provider(live_settings))
    assert sent == ["first"]


def test_config(live_settings):
    live_settings.primary_url = "http://first.example/chat/completions"
    with pytest.raises(ValueError):
        create_provider(live_settings)
    live_settings.primary_key = live_settings.fallback_key = None
    provider = create_provider(live_settings)
    assert not provider.configured and run(provider) is None


@pytest.mark.integration
def test_hybrid_stream_and_local_recovery(live, calls):
    sent, replies = calls
    replies.extend([httpx.Response(429), response(), httpx.Response(503)])
    with httpx.Client(base_url=live[0], trust_env=False) as client:
        token = client.post(
            "/api/eval/token", json=dict(city="Test", diet="veg", allergens=["peanut"], budget=3000)
        ).json()["token"]
        client.headers["Authorization"] = "Bearer " + token
        assert client.get("/api/chat/provider").json() == dict(
            provider="hybrid", model=None, configured=True
        )
        for message in ["Something tasty please", "Find spicy food"]:
            stream = client.post("/api/chat", json={"message": message}).text
            assert "event: recommendation" in stream and "event: tool_call_completed" in stream
            assert "event: error" not in stream and "second.example" not in stream
            assert "event: order_placed" not in stream and token not in stream
        assert sent == ["first", "second", "second"]
