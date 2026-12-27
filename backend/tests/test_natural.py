"""Keyless Genie discovery. Synthetic food data, live HTTP and MCP, no provider substitute."""

import json

import httpx
import pytest
from sqlalchemy import text

from app.agent.natural import parse_search, refine_search
from app.agent.provider import AgentError


@pytest.mark.parametrize(
    ("message", "query", "count"),
    [
        ("Could I have three dosas for the team?", "dosa", 3),
        ("Please suggest a Thai meal for 4 people", "thai", 4),
        ("Find a gluten-free egg sandwich below ₹220", "egg sandwich", 1),
        ("Bhai masala dosa chahiye 200 ke andar", "masala dosa", 1),
        ("Show meals from Cafe 42, please", "cafe 42", 1),
        ("Get me 2 biryanis please", "biryani", 2),
    ],
)
def test_search_terms_and_quantity(message, query, count):
    search = parse_search(message)
    assert search and (search.query, search.quantity) == (query, count)


@pytest.mark.parametrize("message", ["0 wraps", "101 salads", "-5 pizzas", "1.5 rice bowls"])
def test_invalid_quantity(message):
    with pytest.raises(AgentError) as exc:
        parse_search(message)
    assert exc.value.code == "QUANTITY"


def test_model_search_separates_restrictions_and_keeps_specific_queries():
    search = refine_search("Find something spicy under 550 rupees, no peanuts.", "spicy under 550")
    assert search and search.query == ""
    search = refine_search("Two Jain dosas without milk under 300", "Jain dosas under 300")
    assert search and search.query == "dosa" and search.quantity == 2
    search = refine_search("A dessert under 200", "dessert under 200")
    assert search and search.dessert and not search.query
    assert refine_search("I'm craving a dosa", "dosa") is None


@pytest.mark.integration
def test_keyless_discovery_uses_live_catalogue_and_respects_limits(request, monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "local")
    url, engine = request.getfixturevalue("live")
    with engine.begin() as db:
        db.execute(text("UPDATE dishes SET price_paise = 12500"))
        db.execute(text("UPDATE dishes SET name='Spinach Wrap' WHERE id='veg'"))
        db.execute(text("UPDATE dishes SET name='Fruit Custard' WHERE id='jain'"))
        db.execute(text("UPDATE dishes SET name='Nut Cake' WHERE id='nut'"))
        db.execute(text("UPDATE dishes SET name='Rice Cake' WHERE id='unknown'"))
        db.execute(text("UPDATE dishes SET name='Spicy Wrap' WHERE id='closed'"))
        db.execute(text("UPDATE dishes SET name='Egg Wrap' WHERE id='egg'"))

    with httpx.Client(base_url=url, trust_env=False, timeout=15) as http:
        login = http.post(
            "/api/eval/token", json=dict(city="Test", allergens=[], diet="veg", budget=300)
        ).json()
        http.headers["Authorization"] = "Bearer " + login["token"]

        def chat(message, cid=None):
            response = http.post("/api/chat", json={"message": message, "conversation_id": cid})
            response.raise_for_status()
            events = []
            for block in response.text.strip().split("\n\n"):
                name, payload = block.splitlines()
                events.append((name.removeprefix("event: "), json.loads(payload[6:])))
            assert events[-1][0] == "done"
            assert "error" not in dict(events), events
            assert all(
                e["tool"] in {"recommend_dishes", "search_restaurants"}
                for name, e in events
                if name == "tool_call_started"
            )
            return events

        def suggestions(events):
            assert dict(events)["tool_call_completed"]["tool"] == "recommend_dishes"
            return [d["item"]["dish_id"] for k, d in events if k == "recommendation"]

        options = chat("Order two spicy wraps that arrive in 24 minutes")
        assert suggestions(options) == ["veg"]
        assert dict(options)["recommendation"]["requested_quantity"] == 2
        assert not suggestions(chat("Find wraps in 20 minutes"))
        assert not suggestions(chat("Order three spinach wraps"))
        assert not suggestions(chat("Find an egg wrap"))
        assert not suggestions(chat("Find meals from Test Kitchen 12"))
        assert suggestions(chat("Find a Jain meal from Test Kitchen")) == ["jain"]
        assert suggestions(chat("Order dessert without groundnuts, please")) == ["jain"]
        assert suggestions(chat("Find wraps within an hour, no milk or soy")) == ["veg"]
        assert suggestions(chat("Suggest a light meal"))[0] == "jain"
        assert suggestions(chat("Find a light spicy meal")) == ["veg"]
        assert not suggestions(chat("Get a rice cake"))  # undeclared allergens
        query = chat("Show Sample restaurants")
        assert dict(query)["recommendation"]["restaurants"][0]["restaurant_id"] == "shop"
        vague = chat("Get me something tasty")
        assert "tool_call_started" not in dict(vague)
        assert "?" in "".join(e["text"] for k, e in vague if k == "message_delta")
        assert "recommendation" not in dict(chat("Remove the salad"))
        cid = dict(options)["done"]["conversation_id"]
        assert not suggestions(chat("Find a cake", cid))  # prior spicy preference persists
        with engine.connect() as db:
            assert db.scalar(text("SELECT count(*) FROM carts")) == 0
            assert db.scalar(text("SELECT count(*) FROM orders")) == 0
