# Commerce and MCP

The service uses [the official Python SDK](https://github.com/modelcontextprotocol/python-sdk) with a stateless Streamable HTTP session manager. Connect directly to `http://127.0.0.1:8000/mcp` without a trailing slash. The [web application](../README.md) proxies this endpoint and provides connection examples at [MCP Connect](https://twiggy-genie-web.pages.dev/judges).

For the public simulation use `https://twiggy-genie-web.pages.dev/api/eval/token` in the example below and `https://twiggy-genie-web.pages.dev/mcp` in the client. The one-hour test identity is separate from a signed-in browser account. Each token request starts a new session with an empty basket.

## Start and inspect

Start PostgreSQL as described in the [README](../README.md). From the backend directory use the following commands. Re-import after upgrading from 0001 so that each verified dish has an explicit allergen count.

```sh
uv sync --locked
uv run --locked alembic upgrade head
uv run --locked python -m app.ingestion --source official
uv run --locked uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In another terminal, request an evaluation token. Every successful call creates a new user and returns only the token. Keep the token private.

```sh
curl --fail-with-body http://127.0.0.1:8000/api/eval/token \
  -H 'Content-Type: application/json' \
  -d '{"diet":"veg","allergens":[],"city":"Bengaluru","budget":500}'
```

1. Run `npx @modelcontextprotocol/inspector` and open the local URL printed by the [Inspector](https://modelcontextprotocol.io/docs/tools/inspector).
2. Select **Streamable HTTP**. Enter the exact endpoint above. Set custom header `Authorization` to `Bearer <token>`, replacing the placeholder with the issued value. If using the Bearer token field, enter the token alone.
3. Connect, open **Tools**, list tools and invoke `search_restaurants` with `{}`. Try `get_menu` with `{"restaurant_id":"R001"}`. Pick an eligible dish from that response.
4. Add the selected dish, inspect the cart and preview. Inspect the exact items, quantities and total before deciding whether to approve. This is simulated commerce. No payment is taken.

Every MCP request, including initialization and discovery, requires the bearer header. The token is a one-hour HS256 JWT with issuer, audience, subject, issue time and expiry checks. The subject determines ownership. Tool arguments cannot supply user IDs. Without `JWT_SECRET`, a random in-memory key changes on process startup. Set an independent high-entropy secret of at least 32 characters in the root environment for stable tokens across workers. Never share it with clients. Browser Origin values must exactly match a comma-separated entry in `MCP_ORIGINS`. The defaults allow the local Inspector on port 6274. Native clients can omit Origin. For remote use configure TLS, an exact origin allowlist and deployment-level access controls and rate limits, especially on anonymous evaluation-user creation.

## Tool contracts

Use the same inputs with `POST /api/commerce/{tool_name}` and the same authorization header. Supply a JSON object even for empty inputs. Each MCP tool advertises strict Pydantic input and structured result schemas. Unknown keys are rejected. Responses have `ok`, applicable fields below and optionally `error` with `code`, `reason`, `operation`, optional `dish_id` and `action`. MCP uses `isError` for refusals. REST clients must check `ok` even after HTTP 200. HTTP authentication failures use 401. Amounts ending in `_paise` are integer paise. Optional input budgets and the evaluation budget are whole rupees.

| Tool | Arguments | Success fields and behavior |
| --- | --- | --- |
| search_restaurants | Optional query and city | restaurants with restaurant_id, name, city, cuisine, rating and is_open. Name or cuisine substring within the authenticated city. No descriptions. |
| get_menu | restaurant_id | restaurant_id and eligible items including dish_id, name, price_paise, veg_type, jain_friendly, allergens and prep_minutes. |
| prepare_usual | Optional budget, diet, allergens, cuisine, minutes, min_spice and max_spice | Build an empty cart from the caller’s most frequent delivered personal basket at current prices. Ties or conflicts fail without a partial basket. Requires preview and separate approval. |
| recommend_dishes | Optional query, restaurant_id, dish_id, mode | The default catalogue mode orders eligible items by rating and ID. The additional [personal modes](ordering.md#memory-language-and-time) now, similar and untried require current hours and return meal_period. Query matches a dish name, restaurant name or cuisine. Exact ID filters can narrow the result. Includes restaurant_name, cuisine, restaurant_id and spice_level. |
| update_cart_item | dish_id, quantity, optional replacement_id and budget | Sets absolute quantity from 1 to 99. An optional replacement must be eligible, from the same restaurant and absent from the cart. Replacement and quantity change commit together. |
| add_to_cart | dish_id, optional quantity (default 1), optional budget | Current cart items with quantities, cart_id, cart_version, restaurant_id, total_paise and budget_paise. Adds units. Maximum 99 per dish. |
| remove_cart_item | dish_id | Removes the whole line and invalidates previews. Removing the last item closes the cart. |
| view_cart | Empty object | Revalidated cart or empty items and zero total. |
| preview_order | Optional budget | Revalidated cart, confirmation_id, expires_at and high_value. Replaces earlier previews. |
| place_order | confirmation_id, optional confirm_high_value (default false) | Order ID in order_id, status and exact purchase details, or a refusal or second-stage challenge. |
| track_order | order_id (UUID string) | Caller-owned order_id, status and total_paise. |
| cancel_order | order_id (UUID string) | Only placed orders may transition to cancelled. Returns the updated status. |

A staged group cart also returns `group_id`. Only its host may proceed with standard checkout. Use [group controls](ordering.md#group-orders) to resume editing.

## Consent and checkout

A preview issues a random 256-bit bearer capability. The commerce confirmation table stores its SHA-256 digest alongside a separate internal UUID. Genie seals its own transient copy in conversation state. Do not log or persist raw capabilities in chat history. A capability proves access to a preview, **never human consent**.

- At or below ₹2,000, show the user the current preview. After explicit approval submit `{"confirmation_id":"<preview ID>"}`.
- Above ₹2,000, the first placement attempt always returns `ok=false`, code `HIGH_VALUE`, status `additional_approval_required`, the full total and a **replacement** confirmation_id. Even an early true flag cannot skip this stage. No order exists yet. Read structuredContent even on this error. Discard the old ID.
- Display the exact amount again and obtain a distinct second approval. Submit the replacement ID with `"confirm_high_value":true`. The original five-minute expiry still applies. Re-preview after expiry or changes.
- External assistants must capture and verify each approval themselves. A client controlling the token can make both calls programmatically. The server cannot distinguish that from human interaction. The [Genie chat application](genie.md) checks approvals independently of the selected model. Its protections apply to requests through its own chat API.

Run `uv run --locked pytest -m integration tests/test_protocol.py` from backend. The tests open real TCP connections with the SDK client and use a disposable PostgreSQL schema. The test database role needs schema creation privileges. No Inspector UI automation or external assistant account is required.
