# Twiggy Genie architecture

## Browser API

The React and TypeScript web app talks to FastAPI through same-origin routes. Browser sessions use HttpOnly cookies. A dedicated request header protects state-changing browser operations. External clients send a bearer token to the [Streamable HTTP MCP server](docs/mcp.md). The authenticated identity owns its cart, confirmations, orders and chat history.

## Request lifecycle

1. The chat controller loads the user’s conversation and active constraints. The built-in parser recognizes common commands, English and supported Hinglish patterns. Optional self-hosted or [hybrid planning](docs/genie.md#provider-settings) can propose a single operation. Hybrid tries at most two configured endpoints before local discovery on recoverable failures. The server validates each proposal.
2. An authenticated MCP client invokes the same tools used by external assistants. Proposals cannot grant checkout consent. Catalogue text and tool output are treated as data. The [client](backend/app/agent/client.py) rejects duplicate calls within a turn and caps distinct calls at eight.
3. [Commerce services](backend/app/services/commerce.py) and [guardrails](backend/app/guardrails/policy.py) enforce access, item availability, city, diet, allergens, prices and budget. The server computes totals in integer paise.
4. A preview binds a short-lived, single-use capability to the user, cart version, exact contents, total and constraints. Edits require a fresh preview. Placement rechecks the cart and consumes the capability in the same database transaction as order creation. External clients must obtain human consent themselves.
5. PostgreSQL stores delivery progress. Authenticated event streams update the web order view and conversation. The client reconciles against current receipts on reconnection.

## Deployment and recovery

The Pages site serves static assets. A same-origin proxy forwards API, health and MCP requests to the Render service. FastAPI connects to hosted PostgreSQL. Browser cookies and external bearer tokens travel on separate authentication paths. The proxy target is fixed at packaging time. Frontend releases use manual uploads. Backend revisions and static assets can change independently.

The customer shell and judge workspace use separate navigation. The two judge routes load their code independently. Both require a completed profile in the UI. Any authenticated user can read the filtered evaluation API. The server validates a bounded snapshot from `evals/reports/latest.json`. Only sanitized reports belong there. Full evidence stays outside the deployment.

Orders load receipts, events and items in three batched reads for a nonempty history. A per-user creation index supports order retrieval. Cart and order queries reconcile every 30 seconds. Streaming handles immediate updates. Each planner attempt has its own timeout, so a fallback can delay free-form replies.

## Delivery estimates

The simulator adds preparation minutes to estimated travel time. With both endpoints available it uses Haversine distance and a speed of 20 km/h, rounding travel up to whole minutes. A city-only profile or missing endpoint uses a simulated 4 km trip, adding 12 minutes. These estimates do not use live road data.

## Data and operations

SQLAlchemy maps the relational schema. Alembic manages database upgrades. The [catalogue importer](docs/dataset.md) checks original inputs and rejects inconsistent submissions before committing. The [evaluation runner](evals/README.md) isolates runs in disposable schemas and stores detailed traces locally.

The [web proxy](deploy/twiggy.nginx.conf) is a loopback preview configuration. It serves compiled web assets and disables buffering for streaming requests. For external access use TLS, restrict allowed origins, protect public token issuance and rate-limit requests. Keep the database, model service, environment files and raw evaluation evidence private.
