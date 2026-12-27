"""Loopback planning contracts. Only the explicit smoke test needs a local model."""

import asyncio
import json
import os

import httpx
import pytest

from app.agent.provider import FUNCTIONS, AgentError, fields_for
from app.agent.self_hosted import SelfHosted
from app.core.loopback import validate_base_url

BASE = "http://127.0.0.1:11434"
MODEL = "meal-planner:local"


@pytest.mark.parametrize(
    "url",
    [
        "https://example.org",
        "http://127.0.0.1.example.com",
        "http://127.0.0.1:11434@example.com",
        "http://localhost:0",
        "http://localhost:65536",
        "http://localhost/api",
        "http://user@localhost",
        "http://localhost?token=private",
        "http://[::1]#private",
    ],
)
def test_only_bare_http_loopback_urls(url):
    with pytest.raises(ValueError):
        SelfHosted(MODEL, url)


def test_loopback_validation_and_cloud_models():
    assert validate_base_url("http://localhost:11434/") == BASE
    assert validate_base_url("http://[::1]:9000") == "http://[::1]:9000"
    assert SelfHosted("meal-planner:local", BASE).configured
    with pytest.raises(ValueError):
        SelfHosted("meal-planner:cloud", BASE)


def reply(name="recommend_dishes", *, args=None, content=None, **kwargs):
    return httpx.Response(
        200,
        json={
            "done": True,
            "done_reason": "stop",
            "prompt_eval_count": 12,
            "prompt_eval_cached_count": 5,
            "eval_count": 4,
            "message": {
                "role": "assistant",
                "thinking": "private",
                "content": content or json.dumps({"name": name, "arguments": args or {}}),
            },
            **kwargs,
        },
    )


@pytest.fixture
def invoke(monkeypatch):
    planner = SelfHosted(MODEL, BASE)
    client = httpx.AsyncClient
    bodies = []
    responses = []

    def handle(request):
        assert request.method == "POST" and str(request.url) == BASE + "/api/chat"
        assert "authorization" not in request.headers and "cookie" not in request.headers
        bodies.append(json.loads(request.content))
        result = responses.pop()
        if isinstance(result, Exception):
            raise result
        return result

    def transport(**kwargs):
        assert not kwargs["follow_redirects"] and not kwargs["trust_env"]
        assert kwargs["timeout"].read == 28
        return client(transport=httpx.MockTransport(handle), **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", transport)

    def send(result):
        responses.append(result)
        context = dict(city="Test", stage="DISCOVERING", pending="private", token="private")
        try:
            return asyncio.run(planner.plan("Find rice dishes", context))
        finally:
            assert planner.requests == len(bodies) == 1

    send.bodies = bodies
    return send


def test_structured_output_single_proposal_and_minimal_context(invoke):
    plan = invoke(reply(args={"query": "rice"}))
    assert plan.name == "recommend_dishes" and plan.args.query == "rice"
    assert "private" not in plan.model_dump_json()
    assert plan.usage == {
        "prompt_token_count": 12,
        "cached_content_token_count": 5,
        "candidates_token_count": 4,
        "total_token_count": 16,
    }
    [body] = invoke.bodies
    assert body["model"] == MODEL and body["stream"] is False
    assert "private" not in str(body) and "place_order" not in str(body)
    instructions, data = body["messages"]
    assert instructions["role"] == "system" and "Find rice" not in instructions["content"]
    assert data["role"] == "user"
    assert json.loads(data["content"]) == {
        "context": {"city": "Test", "stage": "DISCOVERING"},
        "user_message": "Find rice dishes",
    }
    schemas = body["format"]["oneOf"]
    assert {s["properties"]["name"]["const"] for s in schemas} == set(FUNCTIONS)
    for schema in schemas:
        assert schema["additionalProperties"] is False
        name = schema["properties"]["name"]["const"]
        arguments = schema["properties"]["arguments"]
        assert arguments["additionalProperties"] is False
        assert arguments["properties"].keys() == set(fields_for(name)) & {
            "query",
            "position",
            "dish_id",
            "replacement_id",
            "quantity",
        }


def test_missing_or_corrupt_usage_stays_unavailable(invoke):
    plan = invoke(reply("view_cart", eval_count=-1, prompt_eval_cached_count=True))
    assert plan.usage == {"prompt_token_count": 12}


@pytest.mark.parametrize(
    "response",
    [
        reply("place_order"),
        reply("view_cart", args={"user_id": "other"}),
        reply("add_to_cart", args={"quantity": True}),
        reply("add_to_cart", args={"quantity": "3"}),
        reply("add_to_cart", args={"quantity": 0}),
        reply("add_to_cart", args={"quantity": None}),
        reply("view_cart", args={"query": "rice"}),
        reply(args={"budget": 400}),
        reply(args={"allergens": []}),
        reply(args={"diet": "veg"}),
        reply(done=False),
        reply(done_reason="length"),
        reply(error="private"),
        reply(content="I have placed your order."),
        reply(content='{"name":"clarify","arguments":{},"note":"private"}'),
        reply(content='{"name":"clarify","name":"view_cart","arguments":{}}'),
        reply(content='[{"name":"clarify","arguments":{}},{"name":"view_cart","arguments":{}}]'),
        reply(message={"role": "assistant", "tool_calls": [{}], "content": "{}"}),
    ],
)
def test_untrusted_response_cannot_change_rules_or_execute(invoke, response):
    with pytest.raises(AgentError) as exc:
        invoke(response)
    assert exc.value.code == "PROVIDER" and exc.value.usage["total_token_count"] == 16
    assert "private" not in str(exc.value)


@pytest.mark.parametrize(
    ("result", "code"),
    [
        (httpx.Response(200, content=b"private"), "PROVIDER"),
        (httpx.Response(307, headers={"location": "http://external.example"}), "PROVIDER"),
        (httpx.Response(404, json={"error": "private"}), "PROVIDER"),
        (httpx.ConnectError("private"), "PROVIDER"),
        (httpx.ReadTimeout("private"), "TIMEOUT"),
    ],
)
def test_unreachable_or_invalid_server_no_leak_or_retry(invoke, result, code):
    with pytest.raises(AgentError) as exc:
        invoke(result)
    assert exc.value.code == code and "private" not in str(exc.value)


@pytest.mark.skipif(os.getenv("RUN_PLANNER_SMOKE") != "1", reason="Opt in to local model inference")
def test_live_self_hosted():
    planner = SelfHosted(MODEL, os.getenv("PLANNER_BASE_URL", BASE))
    plan = asyncio.run(planner.plan("Show me chicken curry", {"stage": "DISCOVERING"}))
    assert plan.name == "recommend_dishes"
    assert plan.usage["total_token_count"] > 0
