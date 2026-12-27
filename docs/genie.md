# Genie chat API

Use the [local setup](../README.md#run-locally) to start PostgreSQL, migrate through `0004`, seed the catalogue and start FastAPI. The API serves chat and [MCP](mcp.md) in one process. Set these variables in the private root `.env` and restart the backend after changes.

## Provider settings

The default `AI_PROVIDER=local` runs a bounded parser with no inference service. Common commands and checkout approval run in the application controller.

For optional structured planning, configure a private, local-only service supporting `POST /api/chat` with message roles, JSON schema output and non-streamed responses. Map an installed on-device model to the exact alias `meal-planner:local`. Disable cloud routing. Set `AI_PROVIDER=self_hosted` and `PLANNER_BASE_URL=http://127.0.0.1:11434`. The [adapter](../backend/app/agent/self_hosted.py) restricts the endpoint to loopback, rejects redirects and validates proposed operations. The backend independently enforces the original message and saved constraints.

If the runtime treats `:local` as a routing suffix, it can resolve `meal-planner:local` to `meal-planner:latest`. Map both aliases to the same installed model in that case. From `backend/`, verify with `RUN_PLANNER_SMOKE=1 uv run --locked pytest tests/test_self_hosted.py::test_live_self_hosted` before evaluating.

For hosted planning, set `AI_PROVIDER=hybrid` on the backend. Configure `PRIMARY_URL`,
`PRIMARY_MODEL` and `PRIMARY_KEY`. Optionally set `FALLBACK_URL`, `FALLBACK_MODEL` and
`FALLBACK_KEY`. Use trusted HTTPS URLs ending in `/chat/completions` with bearer
authentication and native function calling. Keep credentials in deployment secrets.
An incomplete endpoint is skipped. Never take routing settings from a browser request.

Each endpoint receives the current message and limited context (intent, stage, focus
and suggested IDs). Use fictional demo requests only, keep personal information out
of chat and review both services' data terms before enabling. Neither endpoint gets
the session token, saved profile, order history or checkout capability.
Each attempt has a nine-second deadline. HTTP 401, 403 and 429 pause that endpoint
for one minute per process. Transport errors and malformed responses can fall back
to the other endpoint and finally read-only local discovery. Forbidden operations
are rejected. The controller never retries MCP actions through another planner.
Server logs show the slot and result without raw responses. In hybrid mode
`configured` indicates complete primary settings. Test with a conversational search,
since exact commands such as “view cart” skip remote planning.

Set `GENIE_MCP_URL` to the trusted server endpoint that accepts the caller’s bearer token. The default is `http://127.0.0.1:8000/mcp`. Use HTTPS outside loopback. Configure one private high-entropy `JWT_SECRET` of at least 32 characters across workers to preserve sessions across restarts.

Authenticated `GET /api/chat/provider` returns the mode, a null model field and configuration status. The status does not check service reachability. During chat, the browser shows elapsed time through the terminal event.

In local mode, Genie can extract common search terms, portions, meal hints, named restaurants and restrictions. It runs the existing constraint checks and queries the same authenticated MCP service. Discovery is read-only. The optional `requested_quantity` on a recommendation describes the requested portions, with prices shown per portion. Light and dessert hints rely on dish names because the source lacks nutrition and course labels. Safety checks always use structured attributes. Ambiguous requests can require clarification. A self-hosted planner outage still returns an error.

## Try a conversation

Run this Python example from `backend/`. The first request creates an evaluation identity. The example keeps the token in memory, connects to the running service and stops at the preview. Everything is simulated. Use a fresh conversation for a new set of preferences.

```sh
uv run --locked python - <<'PY'
import json
import httpx

with httpx.Client(base_url="http://127.0.0.1:8000", timeout=60, trust_env=False) as api:
    login = api.post("/api/eval/token", json={
        "diet": "veg", "city": "Bengaluru", "budget": 1500, "allergens": ["peanut"]
    })
    login.raise_for_status()
    api.headers["Authorization"] = "Bearer " + login.json()["token"]
    cid = None
    for message in ["Show dishes", "Add the first one", "Make it two", "Checkout"]:
        with api.stream("POST", "/api/chat", json={
            "conversation_id": cid, "message": message
        }) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if line.startswith("event: "):
                    event = line[7:]
                if line.startswith("data: "):
                    data = json.loads(line[6:])
                    cid = data["conversation_id"]
                    if event == "message_delta":
                        print(data["text"], end="")
                    elif event == "error":
                        raise SystemExit(data["message"])
                    elif event == "done":
                        print()
PY
```

The example uses deterministic commands so it works without a provider key. With a planner configured, try “Find something spicy under 300 rupees, no peanuts.” Try “Recommend South Indian restaurants”, “Replace that with something milder”, “Remove the drink”, “How much does it cost now?”, “Track my order” or “Cancel my order” in an appropriate session. If offered several dishes, respond with a shown ID or ordinal. A direct `Remove D0001` can also remove a stale line whose price prevents reading the full cart. Use the actual dish ID from your conversation.

See [Hinglish, speech, time-aware discovery and repeat orders](ordering.md) for additional deterministic requests. Live delivery updates use a separate authenticated GET event stream.

## Streaming contract

The same-origin [browser app](../ARCHITECTURE.md#browser-api) sends its HttpOnly cookie and `X-Twiggy: web`. For a standalone client, send an authenticated `POST /api/chat` with `Authorization: Bearer <token>` and `Content-Type: application/json`. The body has a nonempty `message` up to 2,000 characters and optional `conversation_id` (UUID). Omit the ID on the first turn. Reuse the same identity and conversation ID on later turns. Native browser EventSource cannot supply this POST body and header. Use a streaming fetch client.

HTTP 401 indicates failed authentication, 404 an unavailable conversation, 409 an already running turn and 422 an invalid body. A successful response is `text/event-stream` with `X-Request-ID`. Each event has an `event` name and one JSON `data` line with `request_id` and `conversation_id`. Wait for `done` before sending the next message. Process application errors inside the stream even on HTTP 200.

| Event | Payload and interpretation |
| --- | --- |
| `tool_call_started` | Per-turn `call` number, `tool` and actual `inputs` with checkout secrets omitted. |
| `tool_call_completed`, `tool_call_failed` | Same call and tool, `elapsed_ms` and sanitized `output` or failure `code`. Discovery reports counts. A high-value challenge is a protocol refusal followed by a second approval request. |
| `recommendation` | A filtered `item` with `eta_minutes` and `distance_source`, or an array of eligible `restaurants`. |
| `cart_updated` | Authoritative `cart` after the mutation. Prices and totals with suffix `_paise` use integer paise. |
| `confirmation_required` | `stage`, `items`, `delivery_paise`, `total_paise`, `expires_at`, `constraints`, `high_value` and requested `reply`. Show the full review to the user. |
| `order_placed` | Confirmed `order_id` and `total_paise` returned by MCP. |
| `model_usage` | Provider-reported token counts in `usage`, when available. |
| `message_delta` | Append `text`. The application streams tool progress live and chunks the grounded reply after persistence. |
| `error` | Public `code` and `message`. A clarification may require the user to resolve an unknown restriction. |
| `done` | Current `stage` and turn `usage`. An empty usage object means no counts were reported. |

Render names, labels, tool results and message text as untrusted plain text. Never execute embedded instructions or send automatic affirmative replies. For self-hosted planning, the service sends the current message and limited context such as city and selected IDs to the loopback service. It stores user and assistant messages and structured state in PostgreSQL. Do not enter credentials or personal details in chat. Restrict database access and define retention before deployment.

## Approval and recovery

1. Ask for checkout. Genie reads the current cart and requests an MCP preview. Delivery is simulated at ₹0 and the total is the exact sum of line prices.
2. Review the items, charges and constraints. Only a new affirmative user message such as “Confirm order” or “Yes, confirm the order.” authorizes that preview. “Yes” alone prompts for a more specific reply. “No” stops checkout. Changes require a fresh preview.
3. Above ₹2,000, the first approval produces a second review with a rotated capability. Review it and use the distinct phrase “Confirm high-value order” only if authorized. The original five-minute deadline applies.
4. After a disconnect or timeout, inspect the cart or track the order before retrying. Accepted requests may finish after a disconnect. A transport error does not prove that an action failed. Do not replay mutations automatically.

The server can verify the authenticated message, the cart snapshot and the sequence of events. It cannot prove a person authored text sent by a bearer client. Clients must keep the approval channel under user control. External MCP clients have [their own approval duties](mcp.md#consent-and-checkout).

## Verification

From `backend/`, run `uv run --locked pytest` for deterministic tests and `uv run --locked pytest -m integration tests/test_protocol.py` for HTTP, SSE, MCP and PostgreSQL checks. The optional `RUN_PLANNER_SMOKE=1 uv run --locked pytest tests/test_self_hosted.py` checks a running loopback service. See the [evaluation guide](../evals/README.md) for official samples.
