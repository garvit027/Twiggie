"""Real HTTP streams and committed orders in the disposable protocol schema."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import httpx
import pytest
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models.domain import OrderStatusEvent, UserProfile
from app.simulator.delivery import advance
from tests.test_accounts import WEB, credentials, preferences

pytestmark = pytest.mark.integration
PATH = "/api/orders/events"


@pytest.fixture
def paused(monkeypatch, request):
    monkeypatch.setenv("SIMULATOR_STEP_SECONDS", "0")
    return request.getfixturevalue("live")


def authorize(http):
    token = http.post(
        "/api/eval/token", json={"diet": "veg", "city": "Test", "allergens": [], "budget": 800}
    ).json()["token"]
    http.headers["Authorization"] = "Bearer " + token


def place(http):
    assert http.post("/api/commerce/add_to_cart", json={"dish_id": "veg"}).json()["ok"]
    preview = http.post("/api/commerce/preview_order", json={}).json()
    order = http.post(
        "/api/commerce/place_order", json={"confirmation_id": preview["confirmation_id"]}
    ).json()
    assert order["status"] == "placed"
    return order["order_id"]


def frames(response):
    response.raise_for_status()
    assert response.headers["content-type"].startswith("text/event-stream")
    assert "no-store" in response.headers["cache-control"]
    fields = {}
    for line in response.iter_lines():
        if line and not line.startswith(":"):
            name, value = line.split(": ", 1)
            fields[name] = value if name != "data" else json.loads(value)
        elif not line and fields:
            yield fields
            fields = {}


def advance_clock(engine):
    # Make these disposable orders eligible for a one-minute stage without sleeping.
    with engine.begin() as conn:
        conn.execute(update(OrderStatusEvent).values(created_at=func.now() - timedelta(minutes=2)))


def test_live_progression_browser_session(monkeypatch, request):
    monkeypatch.setenv("SIMULATOR_STEP_SECONDS", "0.1")
    url, _ = request.getfixturevalue("live")
    with httpx.Client(base_url=url, trust_env=False, headers=WEB) as http:
        assert http.get(PATH).status_code == 401
        body = credentials()
        http.post("/api/auth/signup", json=body).raise_for_status()
        http.put("/api/me", json=preferences(body["email"])).raise_for_status()
        assert http.get(PATH, headers={"Authorization": "Bearer invalid"}).status_code == 401
        assert http.get(PATH + "?after=-1").status_code == 422
        assert http.get(PATH, headers={"Last-Event-ID": "bad"}).status_code == 422
        with http.stream("GET", PATH) as response:
            stream = frames(response)
            ready = next(stream)
            assert ready["event"] == "tracking_ready" and ready["id"] == "0"
            oid = place(http)
            timeline = [next(stream) for _ in range(5)]
            ids = [int(e["id"]) for e in timeline]
            assert ids == sorted(set(ids))
            for e in timeline:
                assert e["event"] == "order_status"
                assert e["id"] == e["data"]["event_id"]
                assert oid == e["data"]["order_id"]
                assert datetime.fromisoformat(e["data"]["created_at"]).tzinfo
            expected = ["placed", "accepted", "preparing", "out_for_delivery", "delivered"]
            assert [e["data"]["status"] for e in timeline] == expected
            receipt = http.get("/api/orders").json()[0]
            assert [e["status"] for e in receipt["events"]] == expected
            cancel = http.post("/api/commerce/cancel_order", json={"order_id": oid})
            assert cancel.json()["error"]["code"] == "CANNOT_CANCEL"
        with http.stream("GET", PATH) as response:
            ready = next(frames(response))
            assert ready["data"]["cursor"] == timeline[-1]["id"]


def test_replay_is_owner_scoped_and_excludes_cursor(paused):
    url, engine = paused
    with (
        httpx.Client(base_url=url, trust_env=False) as owner,
        httpx.Client(base_url=url, trust_env=False) as other,
    ):
        authorize(owner)
        authorize(other)
        oid = place(owner)
        place(other)
        with owner.stream("GET", PATH + "?after=0") as response:
            stream = frames(response)
            assert next(stream)["id"] == "0"
            placed = next(stream)
            assert placed["data"]["order_id"] == oid
        cancel = owner.post("/api/commerce/cancel_order", json={"order_id": oid})
        assert cancel.json()["status"] == "cancelled"
        headers = {"Last-Event-ID": placed["id"]}
        with owner.stream("GET", PATH + "?after=0", headers=headers) as response:
            stream = frames(response)
            assert next(stream)["id"] == placed["id"]
            cancelled = next(stream)
            assert cancelled["data"]["status"] == "cancelled"
            assert cancelled["data"]["order_id"] == oid
            assert int(cancelled["id"]) > int(placed["id"])
        advance_clock(engine)
        assert advance(engine, 60) == 1  # Only the other user's order can advance.
        assert owner.get("/api/orders").json()[0]["status"] == "cancelled"


def test_expired_session_closes_connected_stream(paused, monkeypatch):
    url, _ = paused
    monkeypatch.setattr("app.api.commerce.LIFETIME", timedelta(seconds=2))
    with httpx.Client(base_url=url, trust_env=False) as http:
        authorize(http)
        with http.stream("GET", PATH) as response:
            assert [e["event"] for e in frames(response)] == ["tracking_ready", "session_expired"]
        assert http.get(PATH).status_code == 401


def test_parallel_simulators_skip_busy_orders_and_do_not_double_advance(paused):
    url, engine = paused
    with httpx.Client(base_url=url, trust_env=False) as http:
        authorize(http)
        place(http)
        assert advance(engine, 60) == 0
        advance_clock(engine)
        with Session(engine) as db, db.begin():
            db.scalar(select(UserProfile).with_for_update())
            assert advance(engine, 60) == 0
        with ThreadPoolExecutor(max_workers=4) as workers:
            assert sum(workers.map(lambda _: advance(engine, 60), range(4))) == 1
        receipt = http.get("/api/orders").json()[0]
        assert [e["status"] for e in receipt["events"]] == ["placed", "accepted"]
