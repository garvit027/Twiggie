# Twiggy Genie

A simulated food delivery app for ordering through chat, the web or an MCP client. Search menus, edit a basket, review the exact total and follow a delivery through each stage. No real payments or deliveries occur.

The same backend checks dietary restrictions, allergens, availability, ownership and spending limits for every client. A checkout preview expires after five minutes. The chat controller waits for a new approval message and requests a second approval above ₹2,000.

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

The [evaluation runner](evals/README.md) requires the private official samples. Run it from a committed checkout to populate the dashboard. Automated tests with synthetic dishes are separate from those evaluations.

### Judge workspace

Open `/judges` for MCP Connect or `/judges/evaluation` for the latest published report.
The workspace has its own navigation and uses the existing account sign-in.
The links are omitted from the ordering interface. Any signed-in user with a
completed profile can follow them, so publish only sanitized reports.
