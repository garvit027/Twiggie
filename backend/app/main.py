import asyncio
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from starlette.routing import Route

from app.agent.hybrid import Hybrid
from app.agent.provider import Local, Provider
from app.agent.self_hosted import SelfHosted
from app.api import accounts, chat, commerce, evaluation, groups, health, library, tracking
from app.core.config import Settings
from app.core.loopback import LOCAL_ALIAS
from app.db.engine import create_app_engine
from app.mcp.server import Endpoint
from app.simulator.delivery import simulate_deliveries


def create_provider(config: Settings) -> Provider:
    if config.selected_provider == "hybrid":
        return Hybrid(config)
    if config.selected_provider == "self_hosted":
        return SelfHosted(LOCAL_ALIAS, config.planner_base_url)
    return Local()


def create_app(settings: Settings | None = None, *, engine_factory=None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        config = settings or Settings()
        app.state.chat_config = config
        app.state.provider = create_provider(config)
        app.state.chat_tasks = set()
        app.state.key = (
            config.jwt_secret.get_secret_value() if config.jwt_secret else secrets.token_urlsafe(48)
        )
        app.state.origins = config.mcp_origins.split(",")
        url = config.database_url
        engine = (engine_factory or create_app_engine)(url) if url else None
        app.state.engine = engine
        try:
            async with (
                endpoint.manager(),
                simulate_deliveries(engine, config.simulator_step_seconds),
            ):
                try:
                    yield
                finally:
                    await asyncio.gather(*app.state.chat_tasks, return_exceptions=True)
        finally:
            if engine is not None:
                engine.dispose()

    app = FastAPI(title="Twiggy Genie API", version="0.1.0", lifespan=lifespan)
    app.add_exception_handler(RequestValidationError, accounts.validation_error)
    app.include_router(accounts.router)
    app.include_router(library.router)
    app.include_router(evaluation.router)
    app.include_router(groups.router)
    app.include_router(tracking.router)
    app.include_router(health.router)
    app.include_router(chat.router)
    app.include_router(commerce.router)
    endpoint = Endpoint(app.state)
    app.router.routes.append(Route("/mcp", endpoint))
    return app


app = create_app()
