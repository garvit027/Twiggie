# Twiggy Genie

A simulated food delivery app for ordering through chat, the web or an MCP client. Search menus, edit a basket, review the exact total and follow a delivery through each stage. No real payments or deliveries occur.

The same backend checks dietary restrictions, allergens, availability, ownership and spending limits for every client. A checkout preview expires after five minutes. The chat controller waits for a new approval message and requests a second approval above ₹2,000.

## Try Twiggy

[Web app](https://twiggy-genie-web.pages.dev/) · [MCP Connect](https://twiggy-genie-web.pages.dev/judges) · [Evaluation](https://twiggy-genie-web.pages.dev/judges/evaluation) · [Submission checklist and walkthrough](docs/SUBMISSION_CHECKLIST.md)

Sign up with fictional details and choose Bengaluru. Try “Show dishes”, add a dish and change the quantity. Preview the basket before confirming. Open Orders to track or cancel an eligible order. The judge workspace requires a completed profile. External clients can use [the token and MCP instructions](docs/mcp.md) independently of browser login.

## MCP server for judge verification

Twiggy Genie exposes an authenticated Streamable HTTP MCP server for evaluation. All orders are simulated; no payments or deliveries occur. The official Python MCP client has been tested locally against the same server, and anonymous requests (including initialization and tool discovery) return HTTP 401.

**Server endpoint:** `https://twiggy-genie-web.pages.dev/mcp` · Streamable HTTP · Bearer token · no trailing slash.

### 1. Evaluation identity

`POST https://twiggy-genie-web.pages.dev/api/eval/token` provisions a fresh evaluation user on every request, independent of browser accounts, with an empty cart and a one-hour bearer token. Accepted diet values are `veg`, `jain`, `eggetarian` and `nonveg`.

```sh
curl --fail 'https://twiggy-genie-web.pages.dev/api/eval/token' \
  -H 'Content-Type: application/json' \
  -d '{"diet":"veg","allergens":[],"city":"Bengaluru","budget":500}'
```

### 2. Client configuration

Illustrative configuration for HTTP-capable MCP clients; syntax varies by client. Tokens belong in the client’s secret manager and must not appear in shared transcripts or logs.

```json
{
  "mcpServers": {
    "twiggy": {
      "type": "http",
      "url": "https://twiggy-genie-web.pages.dev/mcp",
      "headers": { "Authorization": "Bearer <YOUR_TEST_TOKEN>" }
    }
  }
}
```

Local verification against a running backend uses `http://127.0.0.1:8000/mcp`. The [MCP Connect workspace](https://twiggy-genie-web.pages.dev/judges) displays the same endpoint and client JSON.

### 3. Available tools

| Required (8) | Purpose |
| --- | --- |
| `search_restaurants` | Find open restaurants by city, name or cuisine |
| `get_menu` | List eligible dishes with prices in paise, diet flags and allergens |
| `add_to_cart` | Add units to a constrained basket |
| `view_cart` | Revalidate the basket and exact total |
| `preview_order` | Issue a five-minute checkout preview bound to the cart |
| `place_order` | Redeem a valid confirmation to place a simulated order |
| `track_order` | Inspect an owned order’s delivery status |
| `cancel_order` | Cancel an eligible placed order |

| Additional (4) | Purpose |
| --- | --- |
| `recommend_dishes` | Catalogue or time-aware personal suggestions |
| `prepare_usual` | Rebuild a basket from delivered personal receipts |
| `update_cart_item` | Set absolute quantity or swap a dish |
| `remove_cart_item` | Remove a line and invalidate pending previews |

### 4. Approval boundary

A preview binds a single-use capability to the authenticated user, cart version, exact items and total. External clients are responsible for presenting that exact preview and obtaining explicit approval before `place_order`, plus a distinct second approval above ₹2,000 (the first attempt returns `HIGH_VALUE` with a replacement `confirmation_id`). A confirmation ID alone does not prove human consent; the [Genie chat controller](docs/genie.md) enforces approvals independently of the selected planner. Full schemas, Inspector steps and authentication details are in [the MCP guide](docs/mcp.md).

## Official v1 samples

The local scorer checks tool calls and resulting database state. Both completed runs used the same 40 samples. These are development measurements. The competition organizers determine the score.

| Mode and revision | Passed | Observed violations | Mean calls | Mean time | p50 / p95 / p99 in ms | Planner requests |
| --- | --- | --- | --- | --- | --- | --- |
| Built-in parser `c9b1ff3` | 34/40 | 0/40 | 1.6 | 76.28 ms | 53.39 / 194.22 / 259.84 | 0 |
| [Self-hosted](evals/reports/summary.md) `33ef081` | 34/40 | 0/40 | 1.6 | 698.29 ms | 771.52 / 905.65 / 1170.2 | 35 |

The self-hosted run recorded 9,078 input and 782 output tokens. Cost was unavailable. An earlier self-hosted attempt passed 5/40 with 35 provider errors before the runtime alias was corrected. The [case report](evals/reports/cases.csv) preserves the six remaining failures. No sample authorized purchase. Separate synthetic tests cover placement. Hosted hybrid performance is unmeasured.

## Run locally

Install Python 3.13, uv, Docker with Compose, and Node.js matching [the frontend version](frontend/.nvmrc). Start in the repository root. Use fictional account and delivery details.

### 1. Start PostgreSQL

```sh
python3 scripts/init_env.py
docker compose up -d --wait
```

The setup script creates a private `.env` once. The default database is `twiggy`, available locally on port 55432. If another service uses this port, change `POSTGRES_PORT` in `.env` before starting Compose.

### 2. Install and migrate

```sh
cd backend
uv sync --locked
uv run --locked alembic upgrade head
```

**Try the app without a dataset.** From `backend/`, start `uv run --locked python -m tests.web_server`. It creates a disposable test menu in Bengaluru on port 18000 and uses a simulated clock. In another terminal, from `frontend/`, run `npm ci` followed by `API_PROXY_TARGET=http://127.0.0.1:18000 npm run dev`. Open [the app](http://127.0.0.1:5173/), create a test profile in Bengaluru and try “Show dishes”. This route skips steps 3 and 4. Stopping the test server drops its temporary schema.

### 3. Seed the official catalogue

For persistent use, supply your own authorized [catalogue inputs](data/README.md) under `data/twiggy_genie_v1/`. The repository excludes the competition dataset. Run from `backend/`.

```sh
uv run --locked python -m app.ingestion --source official --format json
uv run --locked uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Check [database readiness](http://127.0.0.1:8000/health/ready). The [importer](docs/dataset.md) verifies original file checksums before writing records. Repeated imports skip unchanged entries.

### 4. Open the web client

From the repository root in another terminal, run

```sh
cd frontend
npm ci
npm run dev
```

Open [Twiggy Genie](http://127.0.0.1:5173/) and create a test account. Chat uses the built-in language parser by default. Optional [hybrid and self-hosted planners](docs/genie.md#provider-settings) support structured proposals. The public build needs no hosted service credentials.

## Interfaces

| Entry point | Purpose |
| --- | --- |
| `POST /api/eval/token` | Issue a fresh evaluation identity for a diet, allergens, city and budget |
| `/mcp` | Authenticated Streamable HTTP tools for discovery, cart management and simulated orders |
| `POST /api/chat` | Stream tool activity, replies and checkout requests |
| `GET /api/orders/events` | Follow status changes for the signed-in user |
| `GET /api/evaluation` | Fetch the latest locally generated, filtered evaluation report |

See [architecture](ARCHITECTURE.md), [MCP tools and authentication](docs/mcp.md), [streaming chat](docs/genie.md) and [personalization, speech and shared baskets](docs/ordering.md).

## Verification

Run backend checks from `backend/` with PostgreSQL available. The test role needs permission to create disposable schemas.

```sh
uv run --locked ruff check . ../scripts ../evals
uv run --locked ruff format --check . ../scripts ../evals
uv run --locked alembic check
uv run --locked pytest -m "integration or not integration"
```

Stop the disposable demo server before browser testing. From `frontend/`, run

```sh
npm run format:check
npm run lint
npm test
npx playwright install chromium --only-shell
npm run test:e2e
```

The [evaluation runner](evals/README.md) requires the private official samples. A filtered snapshot is included. Run it from a committed checkout with `--publish` to refresh the dashboard locally. Automated tests with synthetic dishes are separate from those evaluations.

### Judge workspace

Open `/judges` for MCP Connect or `/judges/evaluation` for the latest published report.
The workspace has its own navigation and uses the existing account sign-in.
The links are omitted from the ordering interface. Any signed-in user with a
completed profile can follow them, so publish only sanitized reports.
