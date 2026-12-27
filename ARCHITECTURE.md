# Twiggy Genie architecture

## Browser API

The React and TypeScript web app talks to FastAPI through same-origin routes. Browser sessions use HttpOnly cookies. A dedicated request header protects state-changing browser operations. External clients send a bearer token to the [Streamable HTTP MCP server](docs/mcp.md). The authenticated identity owns its cart, confirmations, orders and chat history.

## Request lifecycle

1. The chat controller loads the user’s conversation and active constraints. The built-in parser recognizes common commands, English and supported Hinglish patterns. An optional self-hosted planner can propose a single operation. The server validates each proposal.
2. An authenticated MCP client invokes the same tools used by external assistants. Proposals cannot grant checkout consent. Catalogue text and tool output are treated as data.
3. [Commerce services](backend/app/services/commerce.py) and [guardrails](backend/app/guardrails/policy.py) enforce access, item availability, city, diet, allergens, prices and budget. The server computes totals in integer paise.
4. A preview binds a short-lived, single-use capability to the user, cart version, exact contents, total and constraints. Edits require a fresh preview. Placement rechecks the cart and consumes the capability in the same database transaction as order creation. External clients must obtain human consent themselves.
5. PostgreSQL stores delivery progress. Authenticated event streams update the web order view and conversation. The client reconciles against current receipts on reconnection.

## Delivery estimates

The simulator adds preparation minutes to estimated travel time. With both endpoints available it uses Haversine distance and a speed of 20 km/h, rounding travel up to whole minutes. A city-only profile or missing endpoint uses a simulated 4 km trip, adding 12 minutes. These estimates do not use live road data.

## Data and operations

SQLAlchemy maps the relational schema. Alembic manages database upgrades. The [catalogue importer](docs/dataset.md) checks original inputs and rejects inconsistent submissions before committing. The [evaluation runner](evals/README.md) isolates runs in disposable schemas and stores detailed traces locally.

The [web proxy](deploy/twiggy.nginx.conf) is a loopback preview configuration. It serves compiled web assets and disables buffering for streaming requests. For external access use TLS, restrict allowed origins, protect public token issuance and rate-limit requests. Keep the database, model service, environment files and raw evaluation evidence private.
