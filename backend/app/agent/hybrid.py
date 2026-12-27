"""Two optional hosted planners. Only validated proposals can reach the controller."""

import asyncio
import json
import logging
from dataclasses import dataclass
from time import monotonic

import httpx
from pydantic import SecretStr

from app.agent.provider import (
    FUNCTIONS,
    PARAMETERS,
    AgentError,
    Plan,
    checked_plan,
    fields_for,
    planning_input,
)
from app.agent.self_hosted import SYSTEM, _unique_keys
from app.core.config import Settings

logger = logging.getLogger("uvicorn.error")


def schema(field):
    spec = PARAMETERS[field]
    result = {**spec, "type": spec["type"].lower()}
    if "items" in spec:
        result["items"] = {"type": "string"}
    return result


TOOLS = [
    {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": {field: schema(field) for field in fields_for(name)},
            },
        },
    }
    for name, description in FUNCTIONS.items()
]


@dataclass
class Endpoint:
    url: str
    model: str
    key: SecretStr
    retry_at: float = 0


def endpoint(url, model, key):
    if not url or not model.strip() or not key or not key.get_secret_value().strip():
        return None
    parsed = httpx.URL(url)
    if (
        parsed.scheme != "https"
        or not parsed.host
        or parsed.userinfo
        or parsed.query
        or parsed.fragment
        or not parsed.path.endswith("/chat/completions")
    ):
        raise ValueError("Expected a trusted HTTPS chat completions endpoint")
    return Endpoint(url, model, key)


def decode(payload, usage):
    data = json.loads(payload, object_pairs_hook=_unique_keys)
    counts = data.get("usage") or {}
    for source, target in [
        ("prompt_tokens", "prompt_token_count"),
        ("completion_tokens", "candidates_token_count"),
        ("total_tokens", "total_token_count"),
    ]:
        n = counts.get(source)
        if type(n) is int and n >= 0:
            usage[target] = usage.get(target, 0) + n
    (choice,) = data["choices"]
    message = choice["message"]
    if choice["finish_reason"] == "content_filter" or message.get("refusal"):
        return Plan(name="clarify", usage=usage)
    if choice["finish_reason"] not in ("stop", "tool_calls") or message["role"] != "assistant":
        raise ValueError
    (call,) = message["tool_calls"]
    if call["type"] != "function":
        raise ValueError
    fn = call["function"]
    if fn["name"] not in FUNCTIONS:
        raise AgentError(
            "PERMISSION", "That action requires a separate user decision.", usage=usage
        )
    args = json.loads(fn["arguments"], object_pairs_hook=_unique_keys)
    return checked_plan(fn["name"], args, usage)


class Hybrid:
    name = "hybrid"
    model = None

    def __init__(self, config: Settings):
        primary = endpoint(config.primary_url, config.primary_model, config.primary_key)
        backup = endpoint(config.fallback_url, config.fallback_model, config.fallback_key)
        self.endpoints = {"primary": primary, "fallback": backup}
        self.configured = bool(primary)
        self.requests = 0

    async def plan(self, message: str, context: dict) -> Plan | None:
        # Keep profile, account data, history and checkout capabilities on the server.
        state = {
            k: context[k] for k in ("intent", "stage", "focus", "suggestions") if context.get(k)
        }
        messages = [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": planning_input(message, state)},
        ]
        usage = {}
        for slot, entry in self.endpoints.items():
            if entry is None or entry.retry_at > monotonic():
                continue
            try:
                async with (
                    asyncio.timeout(9),
                    httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=8) as client,
                ):
                    self.requests += 1
                    result = await client.post(
                        entry.url,
                        headers={"Authorization": "Bearer " + entry.key.get_secret_value()},
                        json={
                            "model": entry.model,
                            "messages": messages,
                            "tools": TOOLS,
                            "tool_choice": "required",
                            "temperature": 0,
                            "max_tokens": 512,
                        },
                    )
                    if result.status_code in (401, 403, 429):
                        entry.retry_at = monotonic() + 60
                    result.raise_for_status()
                    plan = decode(result.content, usage)
                    logger.info("Planner %s accepted", slot)
                    return plan
            except httpx.HTTPStatusError as exc:
                logger.warning("Planner %s HTTP %d", slot, exc.response.status_code)
            except (
                httpx.HTTPError,
                TimeoutError,
                ValueError,
                TypeError,
                KeyError,
                AttributeError,
                RecursionError,
            ) as exc:
                logger.warning("Planner %s failed (%s)", slot, type(exc).__name__)
        logger.info("Planner local discovery")
        return None
