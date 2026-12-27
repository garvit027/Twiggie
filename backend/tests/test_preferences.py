"""Exercise delivered history through actual checkout, the simulator, MCP and SSE chat."""

import json
from datetime import datetime, time, timedelta

import httpx
import pytest
from sqlalchemy import text

from app.models.catalog import RestaurantHours
from app.services import preferences
from app.simulator.delivery import advance


@pytest.mark.parametrize(
    "opens, closes, clock, expected",
    [
        (10, 23, 10, True),
        (10, 23, 23, False),
        (18, 2, 1, True),
        (18, 2, 2, False),
        (18, 2, 12, False),
        (18, 2, 23, True),
    ],
)
def test_local_opening_hours(opens, closes, clock, expected):
    hours = RestaurantHours(opens_at=time(opens), closes_at=time(closes))
    assert preferences.within_hours(hours, time(clock)) is expected
    assert not preferences.within_hours(None, time(clock))


def test_summary_counts_meals_once_and_declines_ties():
    now = datetime(2026, 1, 31, 14, tzinfo=preferences.IST)
    lines = {"x": ("Rice", 2, 20001), "y": ("Dal", 1, 5000)}
    meals = [
        preferences.Meal(now, "r", "First", "South", 45002, lines),
        preferences.Meal(
            now - timedelta(days=4), "s", "Second", "North", 7000, {"z": ("Roll", 1, 7000)}
        ),
        preferences.Meal(now - timedelta(days=40, hours=2), "r", "First", "South", 45002, lines),
    ]
    signals = preferences.summary(meals, now)
    assert signals.favourite_dishes == ["Rice", "Dal", "Roll"]
    assert signals.frequent_restaurants == ["First", "Second"]
    assert signals.preferred_cuisines == ["South", "North"]
    assert signals.typical_total_paise == 45002
    assert signals.orders_last_30_days == 2 and signals.usual_hours_ist == [14, 12]
    assert preferences.usual(meals) == meals[0]
    with pytest.raises(preferences.Blocked) as exc:
        preferences.usual(meals[:2])
    assert exc.value.details["code"] == "AMBIGUOUS"
    assert preferences.family("Idli (Combo)") == preferences.family("IDLI (Regular)")


@pytest.fixture
def diner(live, monkeypatch):
    url, engine = live
    now = datetime.now(preferences.IST).replace(hour=13, minute=0)
    monkeypatch.setattr(preferences, "local_now", lambda: now)
    with engine.begin() as db:
        db.execute(text("INSERT INTO restaurant_hours VALUES ('shop','08:00','23:00',now(),now())"))
    with httpx.Client(base_url=url, trust_env=False, timeout=12) as http:
        assert http.get("/api/me/preferences").status_code == 401
        auth = http.post(
            "/api/eval/token", json=dict(diet="veg", allergens=["peanut"], city="Test", budget=5000)
        ).json()
        http.headers["Authorization"] = "Bearer " + auth["token"]
        yield http, engine


def tool(http, op, **args):
    response = http.post("/api/commerce/" + op, json=args)
    response.raise_for_status()
    return response.json()


def chat(http, message, cid=None):
    response = http.post("/api/chat", json={"message": message, "conversation_id": cid})
    response.raise_for_status()
    assert "confirmation_id" not in response.text
    return {
        kind[7:]: json.loads(line[6:])
        for kind, line in (block.splitlines() for block in response.text.strip().split("\n\n"))
    }


def place(http, **lines):
    for did, quantity in lines.items():
        assert tool(http, "add_to_cart", dish_id=did, quantity=quantity)["ok"]
    token = tool(http, "preview_order")["confirmation_id"]
    return tool(http, "place_order", confirmation_id=token)["order_id"]


def deliver(engine):
    # Only advance confirmed orders in the isolated test schema.
    for _ in range(4):
        assert advance(engine, 0.000001) == 1


@pytest.mark.integration
def test_preference_memory_full_protocol(diner):
    http, engine = diner
    assert chat(http, "Order my usual.")["error"]["code"] == "NO_HISTORY"
    assert chat(http, "Find something similar to my last order.")["error"]["code"] == "NO_HISTORY"
    cancelled = place(http, jain=1)
    assert tool(http, "cancel_order", order_id=cancelled)["ok"]
    place(http, veg=2)
    assert http.get("/api/me/preferences").json()["delivered_orders"] == 0
    deliver(engine)
    summary = http.get("/api/me/preferences").json()
    assert summary["delivered_orders"] == 1 and summary["typical_total_paise"] == 100000
    assert summary["favourite_dishes"] == ["veg"]
    assert summary["frequent_restaurants"] == ["Test Kitchen"]
    for question in [
        "Find something similar to my last order.",
        "Recommend something I haven't tried.",
    ]:
        reply = chat(http, question)
        assert reply["recommendation"]["item"]["dish_id"] == "jain", reply
        assert "cart_updated" not in reply
    assert not tool(http, "view_cart")["items"]
    response = chat(http, "Order my usual.")
    assert "order_placed" not in response and "cart_updated" in response, response
    assert response["confirmation_required"]["total_paise"] == 100000
    cid = response["done"]["conversation_id"]
    assert "order_placed" not in chat(http, "haan", cid)
    assert len(http.get("/api/orders").json()) == 2
    assert chat(http, "Confirm order", cid)["order_placed"]["total_paise"] == 100000
    fresh = http.post(
        "/api/eval/token", json={"diet": "veg", "allergens": [], "budget": 3000, "city": "Test"}
    ).json()
    http.headers["Authorization"] = "Bearer " + fresh["token"]
    assert http.get("/api/me/preferences").json()["delivered_orders"] == 0
    assert tool(http, "prepare_usual")["error"]["code"] == "NO_HISTORY"


@pytest.mark.integration
def test_usual_rechecks_entire_basket_and_never_overwrites_existing_cart(diner):
    http, engine = diner
    place(http, jain=1, veg=1)
    deliver(engine)
    cid = chat(http, "Show mild dishes")["done"]["conversation_id"]
    assert chat(http, "Order my usual", cid)["error"]["code"] == "CONSTRAINT"
    assert tool(http, "prepare_usual", diet="jain")["error"]["code"] == "CONSTRAINT"
    assert tool(http, "prepare_usual", cuisine="Other")["error"]["code"] == "CONSTRAINT"
    with engine.begin() as db:
        db.execute(text("INSERT INTO dish_allergens VALUES ('veg','peanut')"))
        db.execute(text("UPDATE dishes SET allergen_count=1 WHERE id='veg'"))
    assert chat(http, "Order my usual")["error"]["code"] == "ALLERGEN"
    assert not tool(http, "view_cart")["items"]
    with engine.begin() as db:
        db.execute(text("DELETE FROM dish_allergens WHERE dish_id='veg'"))
        db.execute(text("UPDATE dishes SET allergen_count=0, price_paise=50123 WHERE id='veg'"))
    assert tool(http, "prepare_usual", budget=1000)["error"]["code"] == "BUDGET"
    assert not tool(http, "view_cart")["items"]
    tool(http, "add_to_cart", dish_id="jain")
    assert chat(http, "Order my usual")["error"]["code"] == "CART_NOT_EMPTY"
    assert tool(http, "view_cart")["total_paise"] == 50000


@pytest.mark.integration
def test_time_ranking_respects_constraints_and_hours(diner, monkeypatch):
    http, engine = diner
    with engine.begin() as db:
        db.execute(text("UPDATE dishes SET name='Masala Dosa' WHERE id='jain'"))
        db.execute(text("UPDATE dishes SET name='Jeera Rice' WHERE id='veg'"))
    for hour, period, first in [
        (8, "breakfast", "jain"),
        (13, "lunch", "veg"),
        (23, "late night", None),
    ]:
        now = datetime(2026, 1, 1, hour, tzinfo=preferences.IST)
        monkeypatch.setattr(preferences, "local_now", lambda instant=now: instant)
        result = tool(http, "recommend_dishes", mode="now")
        assert result["meal_period"] == period
        if first:
            assert result["items"][0]["dish_id"] == first
            assert {i["dish_id"] for i in result["items"]} == {"jain", "veg"}
            assert (
                tool(http, "recommend_dishes", mode="now", query="Dosa")["items"][0]["dish_id"]
                == "jain"
            )
            cid = chat(http, "Show mild dishes")["done"]["conversation_id"]
            assert (
                chat(http, "What should I eat now?", cid)["recommendation"]["item"]["dish_id"]
                == "jain"
            )
        else:
            assert not result["items"]
            assert "recommendation" not in chat(http, "What should I eat now?")


@pytest.mark.integration
def test_usual_uses_live_prices_and_separate_high_value_approval(diner):
    http, engine = diner
    place(http, jain=1, veg=3)
    deliver(engine)
    with engine.begin() as db:
        db.execute(text("UPDATE dishes SET price_paise=50001 WHERE id='veg'"))
    response = chat(http, "Order my usual.")
    preview = response["confirmation_required"]
    assert preview["total_paise"] == 200003 and preview["high_value"]
    cid = response["done"]["conversation_id"]
    first = chat(http, "Confirm order", cid)
    assert "order_placed" not in first
    assert first["done"]["stage"] == "AWAITING_HIGH_VALUE_CONFIRMATION"
    assert "order_placed" not in chat(http, "Haan, confirm kar do?", cid)
    assert chat(http, "Confirm high-value order", cid)["order_placed"]["total_paise"] == 200003
    assert len(http.get("/api/orders").json()) == 2
