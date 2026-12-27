"""Serve the real app on loopback. All state belongs to a disposable schema."""

import json
import socket
import threading
from contextlib import contextmanager
from time import perf_counter, sleep
from uuid import uuid4

import httpx
import uvicorn
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateSchema, DropSchema

from app.core.config import ROOT, Settings
from app.ingestion.loader import import_catalogue
from app.main import create_app
from app.models import Base

DATA = ROOT / "data" / "twiggy_genie_v1"
PRIVATE = ROOT / ".local" / "evals"
MODES = ("local", "self_hosted")
DEFAULT_BUDGET = 10**9  # API ceiling for absent budgets, never from the expected outcome.


class SetupError(Exception):
    """Safe for display. Other exception messages may contain environment details."""


def evaluation_settings(mode):
    """The CLI always selects exactly one provider, independent of the web app."""
    if mode not in MODES:
        raise SetupError("Unsupported provider mode")
    return Settings(ai_provider=mode)


@contextmanager
def service(mode):
    config = evaluation_settings(mode)
    if not config.database_url or config.postgres_host not in {
        "localhost",
        "127.0.0.1",
        "::1",
    }:
        raise SetupError("Configure a local PostgreSQL database")
    schema = "eval_" + uuid4().hex
    admin = create_engine(config.database_url)
    isolated = create_engine(
        config.database_url, connect_args={"options": f"-csearch_path={schema}"}
    )
    with admin.begin() as conn:
        conn.execute(CreateSchema(schema))
    try:
        with isolated.connect() as conn:
            if conn.scalar(text("select current_schema()")) != schema:
                raise RuntimeError("Could not isolate evaluation data")
        Base.metadata.create_all(isolated)
        with Session(isolated) as db, db.begin():
            report = import_catalogue(db, DATA, source="official", file_format="json")
            if report.errors or report.intents_verified != 40:
                raise SetupError(
                    "Expected the intact official v1 JSON files in data/twiggy_genie_v1"
                )
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            url = f"http://127.0.0.1:{sock.getsockname()[1]}"
            config.genie_mcp_url = url + "/mcp"
            config.simulator_step_seconds = 0
            config.jwt_secret = None
            app = create_app(config, engine_factory=lambda _: isolated)
            server = uvicorn.Server(uvicorn.Config(app, log_level="error", ws="none"))
            thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
            thread.start()
            try:
                for _ in range(200):
                    if server.started:
                        break
                    sleep(0.05)
                if not server.started:
                    raise RuntimeError("Evaluation server failed to start")
                with httpx.Client(base_url=url, trust_env=False, timeout=60) as client:
                    yield client, app.state
            finally:
                server.should_exit = True
                thread.join(timeout=65)
    finally:
        isolated.dispose()
        with admin.begin() as conn:
            conn.execute(DropSchema(schema, cascade=True))
        admin.dispose()


def authenticate(client, case):
    profile = {"budget": DEFAULT_BUDGET, **case["profile"]}
    token = client.post("/api/eval/token", json=profile).raise_for_status().json()["token"]
    return {"Authorization": "Bearer " + token}


def chat(client, headers, message, cid=None):
    start = perf_counter()
    response = client.post(
        "/api/chat", headers=headers, json={"message": message, "conversation_id": cid}
    )
    elapsed = round((perf_counter() - start) * 1000, 2)
    response.raise_for_status()
    events = []
    for block in response.text.strip().split("\n\n"):
        kind, data = block.splitlines()
        payload = json.loads(data.removeprefix("data: "))
        cid = cid or payload["conversation_id"]
        if (
            payload.pop("conversation_id") != cid
            or payload.pop("request_id") != response.headers["X-Request-ID"]
        ):
            raise ValueError("Mismatched event")
        events.append({"event": kind.removeprefix("event: "), **payload})
    if not events or events[-1]["event"] != "done":
        raise ValueError("Incomplete SSE response")
    return cid, dict(message=message, events=events, latency_ms=elapsed)


def snapshot(client, headers):
    cart = (
        client.post("/api/commerce/view_cart", headers=headers, json={}).raise_for_status().json()
    )
    orders = client.get("/api/orders", headers=headers).raise_for_status().json()
    return dict(cart=cart, orders=orders)
