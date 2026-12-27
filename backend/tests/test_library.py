"""Verify browser read models over HTTP in the protocol suite's isolated PostgreSQL schema."""

from secrets import token_urlsafe
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models.domain import ConversationMessage, DeliveryAddress, User

pytestmark = pytest.mark.integration


def profile(http, *, budget=2000, city="Test"):
    token = http.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": ["peanut"], "city": city, "budget": budget},
    )
    token.raise_for_status()
    return {"Authorization": "Bearer " + token.json()["token"]}


def test_catalogue_policy_and_public_fields(live):
    url, engine = live
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO restaurant_hours (restaurant_id, opens_at, closes_at) "
                "VALUES ('shop', '19:00', '02:00')"
            )
        )
    with httpx.Client(base_url=url, trust_env=False) as http:
        for endpoint in ["catalogue", "orders", "conversations", f"conversations/{uuid4()}"]:
            assert http.get("/api/" + endpoint).status_code == 401
        auth = profile(http)
        response = http.get("/api/catalogue", headers=auth)
        response.raise_for_status()
        assert "no-store" in response.headers["cache-control"]
        assert "INJECTED" not in response.text
        catalogue = response.json()
        assert {s["restaurant_id"]: s["is_open"] for s in catalogue["restaurants"]} == {
            "closed": False,
            "shop": True,
        }
        shop = next(r for r in catalogue["restaurants"] if r["restaurant_id"] == "shop")
        assert shop["opens_at"] == "19:00:00" and shop["closes_at"] == "02:00:00"
        assert shop["price_band"] == 1
        assert {d["dish_id"] for d in catalogue["items"]} == {"veg", "jain"}
        for item in catalogue["items"]:
            assert item["restaurant_name"] == "Test Kitchen" and item["cuisine"] == "Sample"
            assert item["eta_minutes"] == 22 and item["rating"] == 4
        assert http.get("/api/catalogue", headers=profile(http, budget=499)).json()["items"] == []
        assert http.get("/api/catalogue", headers=profile(http, city="Outside")).json() == {
            "restaurants": [],
            "items": [],
        }
        menu = http.post("/api/commerce/get_menu", json={"restaurant_id": "shop"}, headers=auth)
        assert menu.json()["items"][0]["eta_minutes"] == 22


def test_conversations_preserve_messages_and_isolate_approval_state(live):
    url, engine = live
    with httpx.Client(base_url=url, trust_env=False) as http:
        owner, other = profile(http), profile(http)
        assert http.post(
            "/api/commerce/add_to_cart", json={"dish_id": "veg"}, headers=owner
        ).json()["ok"]
        response = http.post("/api/chat", json={"message": "Checkout"}, headers=owner)
        assert "event: confirmation_required" in response.text
        threads = http.get("/api/conversations", headers=owner).json()
        assert len(threads) == 1 and threads[0]["title"] == "Checkout"
        cid = threads[0]["id"]
        with Session(engine) as db, db.begin():
            db.add(
                ConversationMessage(conversation_id=cid, role="tool", content="not-for-transcript")
            )
        path = "/api/conversations/" + cid
        transcript = http.get(path, headers=owner)
        assert set(transcript.json()) == {"stage", "messages"}
        assert transcript.json()["stage"] == "AWAITING_CONFIRMATION"
        assert [m["role"] for m in transcript.json()["messages"]] == ["user", "assistant"]
        assert (
            "not-for-transcript" not in transcript.text and "confirmation_id" not in transcript.text
        )
        assert http.get("/api/conversations", headers=other).json() == []
        assert http.get(path, headers=other).status_code == 404


def test_checkout_locks_address_and_receipt_snapshot(live):
    url, engine = live
    with httpx.Client(base_url=url, trust_env=False) as http:
        owner = profile(http)

        def tool(operation, **args):
            response = http.post("/api/commerce/" + operation, json=args, headers=owner)
            response.raise_for_status()
            return response.json()

        def address(line):
            with Session(engine) as db, db.begin():
                uid = db.scalars(select(User.id)).one()
                db.add(DeliveryAddress(user_id=uid, city="Test", address_line=line, lat=12, lng=70))

        address("Fixture building A")
        result = tool("add_to_cart", dish_id="veg", quantity=2)
        assert result["items"][0]["restaurant_name"] == "Test Kitchen"
        with engine.begin() as conn:
            conn.execute(text("UPDATE dishes SET prep_minutes=18 WHERE id='jain'"))
        tool("add_to_cart", dish_id="jain")
        preview = tool("preview_order")
        assert preview["eta_minutes"] == 18 and preview["delivery_paise"] == 0
        assert "address" not in preview
        address("Fixture building B")
        stale = tool("place_order", confirmation_id=preview["confirmation_id"])
        assert stale["error"]["code"] == "STALE"
        placed = tool("place_order", confirmation_id=tool("preview_order")["confirmation_id"])
        assert placed["ok"]
        address("Fixture building C")
        with engine.begin() as conn:
            conn.execute(text("UPDATE restaurants SET name='Edited'"))
            conn.execute(
                text("UPDATE dishes SET name='Edited', price_paise=60000, prep_minutes=40")
            )
        assert http.get("/api/orders", headers=profile(http)).json() == []
        receipt = http.get("/api/orders", headers=owner).json()[0]
        assert receipt["address"] == "Fixture building B" and receipt["city"] == "Test"
        assert receipt["order_id"] == placed["order_id"] and receipt["status"] == "placed"
        assert receipt["eta_minutes"] == 18 and receipt["restaurant_name"] == "Test Kitchen"
        assert receipt["total_paise"] == 150000
        assert receipt["items"] == [
            {"dish_id": "jain", "name": "jain", "quantity": 1, "price_paise": 50000},
            {"dish_id": "veg", "name": "veg", "quantity": 2, "price_paise": 50000},
        ]
        assert "confirmation_id" not in receipt
        assert tool("cancel_order", order_id=placed["order_id"])["ok"]
        cancelled = http.get("/api/orders", headers=owner).json()[0]
        assert cancelled["status"] == "cancelled"
        assert [e["status"] for e in cancelled["events"]] == ["placed", "cancelled"]


def test_browser_account_receipt_retains_original_delivery_address(live):
    url, _ = live
    email = f"{uuid4().hex}@example.com"
    with httpx.Client(base_url=url, trust_env=False, headers={"X-Twiggy": "web"}) as http:
        http.post(
            "/api/auth/signup", json={"email": email, "password": token_urlsafe(24)}
        ).raise_for_status()
        details = dict(
            email=email,
            diet="jain",
            city="Test",
            address="Fixture floor 1",
            allergens=[],
            budget=500,
        )
        http.put("/api/me", json=details).raise_for_status()
        assert [item["dish_id"] for item in http.get("/api/catalogue").json()["items"]] == ["jain"]
        added = http.post("/api/commerce/add_to_cart", json={"dish_id": "jain"}).json()
        assert added["ok"] and added["eta_minutes"] == 22
        preview = http.post("/api/commerce/preview_order", json={}).json()
        placed = http.post(
            "/api/commerce/place_order", json={"confirmation_id": preview["confirmation_id"]}
        ).json()
        assert placed["ok"]
        http.put("/api/me", json=dict(details, address="Fixture floor 2")).raise_for_status()
        assert http.get("/api/orders").json()[0]["address"] == details["address"]
        assert http.get("/api/me").json()["profile"]["address"] == "Fixture floor 2"


def test_chat_constraints_protect_browser_edits(live):
    url, _ = live
    with httpx.Client(base_url=url, trust_env=False) as http:
        owner = profile(http)

        def ask(prompt):
            reply = http.post("/api/chat", headers=owner, json={"message": prompt})
            assert "event: done" in reply.text and "event: error" not in reply.text
            return http.get("/api/conversations", headers=owner).json()[0]["id"]

        def add(cid, user, dish):
            return http.post(
                "/api/commerce/add_to_cart",
                params={"conversation_id": cid},
                json={"dish_id": dish},
                headers=user,
            ).json()

        mild = ask("Show mild dishes")
        assert add(mild, profile(http), "jain")["error"]["code"] == "NOT_FOUND"
        assert add(mild, owner, "veg")["error"]["code"] == "CONSTRAINT"
        budget = ask("Show dishes under ₹300")
        assert add(budget, owner, "veg")["error"]["code"] == "BUDGET"
        assert http.post("/api/commerce/view_cart", headers=owner, json={}).json()["items"] == []
