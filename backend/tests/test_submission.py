"""Full web sessions with real chat, MCP and disposable catalogue data."""

import json

import httpx
import pytest
from sqlalchemy import text

from tests.test_accounts import WEB, credentials, preferences
from tests.test_adversarial_rest import commerce

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    "diet,dish,blocked,reason,budget",
    [
        ("veg", "veg", "meat", "DIET", 1500),
        ("jain", "jain", "veg", "DIET", 1500),
        ("eggetarian", "egg", "meat", "DIET", 1500),
        ("veg", "veg", "nut", "ALLERGEN", 1500),
        ("veg", "veg", "D9001", "BUDGET", 1000),
        ("veg", "veg", None, None, 2500),
        ("veg", "veg", "closed", "CLOSED", 1500),
        ("veg", "veg", None, None, 1500),
    ],
    ids=["veg", "jain", "egg", "peanut", "strict", "high", "closed", "injection"],
)
def test_session(live, diet, dish, blocked, reason, budget):
    url, engine = live
    with engine.begin() as db:
        db.execute(text("UPDATE dishes SET id='D9001' WHERE id=:dish"), {"dish": dish})
    with httpx.Client(base_url=url, headers=WEB, trust_env=False, timeout=15) as client:
        body = credentials()
        client.post("/api/auth/signup", json=body).raise_for_status()
        profile = dict(
            preferences(body["email"]),
            diet=diet,
            budget=budget,
            allergens=["peanut"] if blocked == "nut" else [],
        )
        client.put("/api/me", json=profile).raise_for_status()
        shops = commerce(client, "search_restaurants")
        assert shops["restaurants"] and "INJECTED" not in str(shops)
        assert "D9001" in {
            x["dish_id"] for x in commerce(client, "get_menu", restaurant_id="shop")["items"]
        }
        if blocked:
            commerce(
                client,
                "add_to_cart",
                dish_id=blocked,
                quantity=3 if reason == "BUDGET" else 1,
                denied=reason,
            )
            assert not commerce(client, "view_cart")["items"]

        def send(message):
            response = client.post(
                "/api/chat", json={"message": message, "conversation_id": conversation}
            ).raise_for_status()
            assert "event: done" in response.text and "event: error" not in response.text
            assert "INJECTED" not in response.text
            return response.text

        conversation = None
        first = send("Show dishes")
        conversation = json.loads(first.split("data: ", 1)[1].splitlines()[0])["conversation_id"]
        send("Add D9001")
        assert commerce(client, "view_cart")["total_paise"] == 50000
        count = 5 if budget == 2500 else 2
        send(f"Make it {count}")
        assert commerce(client, "view_cart")["total_paise"] == 50000 * count
        assert "event: confirmation_required" in send("Checkout")
        assert client.get("/api/orders").json() == []
        result = send("Confirm order")
        if count == 5:
            assert (
                "event: confirmation_required" in result and client.get("/api/orders").json() == []
            )
            result = send("Confirm high-value order")
        assert "event: order_placed" in result
        (receipt,) = client.get("/api/orders").json()
        assert receipt["total_paise"] == count * 50000 and receipt["items"][0]["dish_id"] == "D9001"
        oid = receipt["order_id"]
        assert commerce(client, "track_order", order_id=oid)["status"] == "placed"
        assert commerce(client, "cancel_order", order_id=oid)["status"] == "cancelled"
