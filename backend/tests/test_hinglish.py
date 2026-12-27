"""Roman Hindi requests share the standard constraint, cart and confirmation path."""

import json

import httpx
import pytest
from sqlalchemy import text

from app.agent.constraints import ConstraintQuestion, tighten
from app.agent.hinglish import normalize_request
from app.agent.provider import Arguments
from app.agent.state import Limits


@pytest.mark.parametrize(
    ("message", "command"),
    [
        ("Isko do kar do.", "make it 2"),
        ("Ise 3 kar do!", "make it 3"),
        ("Pehla wala cart mein daal do.", "add first"),
        ("D0123 add kar do.", "add d0123"),
        ("Bhai, kuch spicy chahiye", "show dishes"),
        ("Thoda kam spicy option dikhao.", "show dishes"),
        ("Cart dikhao", "view cart"),
        ("Bhai, dosa chahiye", "bhai, dosa chahiye"),
        ("Add D0123 mat karna", "not add d0123 mat karna"),
        ("How much does it cost now?", "how much does it cost now"),
    ],
)
def test_only_bounded_commands_are_rewritten(message, command):
    assert normalize_request(message) == command


def test_mixed_constraints_and_provider_cannot_relax_profile():
    limits = Limits(diet="jain", allergens=["soy"], budget=500)
    tighten(
        limits,
        "Bhai teekha veg chahiye teen sau ke andar, moongphali aur doodh bilkul nahi chahiye.",
        Arguments(diet="nonveg", allergens=[], spice="mild", budget=2000),
    )
    assert limits.diet == "jain"
    assert limits.budget == 299
    assert limits.allergens == ["dairy", "peanut", "soy"]
    assert (limits.min_spice, limits.max_spice) == (4, 5)
    tighten(limits, "Bina ande ke, 250 rupaye tak, 35 minutes se kam", Arguments())
    assert (limits.budget, limits.minutes) == (250, 34)
    assert limits.allergens == ["dairy", "egg", "peanut", "soy"]
    tighten(limits, "Thoda kam spicy option dikhao.", Arguments())
    assert (limits.min_spice, limits.max_spice) == (1, 2)


@pytest.mark.parametrize(
    ("message", "field"),
    [
        ("Peanuts aur sesame bilkul nahi hone chahiye.", "allergens"),
        ("Nuts nahi chahiye.", "allergens"),
        ("Bhai kuch ₹299.50 ke andar", "budget"),
    ],
)
def test_ambiguous_limits_fail_closed(message, field):
    limits = Limits(diet="nonveg", allergens=[], budget=500)
    with pytest.raises(ConstraintQuestion) as caught:
        tighten(limits, message, Arguments())
    assert caught.value.field == field


@pytest.mark.integration
def test_hinglish_real_chat_and_mcp(live, monkeypatch):
    """Walk the actual SSE route with a profile that initially permits meat and peanuts."""
    url, engine = live
    with engine.begin() as db:
        db.execute(text("UPDATE dishes SET price_paise=14900"))
        db.execute(text("UPDATE dishes SET spice_level=5 WHERE id IN ('nut','meat')"))

    async def unexpected_provider(*args, **kwargs):
        pytest.fail("A local command called the provider")

    monkeypatch.setattr("app.agent.provider.Local.plan", unexpected_provider)
    with httpx.Client(base_url=url, trust_env=False, timeout=15) as http:
        login = http.post(
            "/api/eval/token", json=dict(city="Test", allergens=[], diet="nonveg", budget=3000)
        ).json()
        http.headers["Authorization"] = "Bearer " + login["token"]
        cid = None

        def chat(message):
            nonlocal cid
            response = http.post("/api/chat", json={"message": message, "conversation_id": cid})
            response.raise_for_status()
            events = []
            for block in response.text.strip().split("\n\n"):
                name, payload = block.splitlines()
                data = json.loads(payload.removeprefix("data: "))
                cid = cid or data["conversation_id"]
                assert cid == data["conversation_id"]
                events.append((name.removeprefix("event: "), data))
            assert events[-1][0] == "done"
            assert "error" not in dict(events), events
            return events

        def options(message):
            events = chat(message)
            assert dict(events)["tool_call_completed"]["tool"] == "recommend_dishes"
            return {d["item"]["dish_id"] for k, d in events if k == "recommendation"}

        assert "nut" not in options("Peanuts bilkul nahi hone chahiye.")
        assert options("Bhai kuch spicy veg chahiye 300 ke andar.") == {"veg"}
        assert dict(chat("Pehla wala add kar do."))["cart_updated"]["cart"]["total_paise"] == 14900
        changed = dict(chat("Isko do kar do."))["cart_updated"]["cart"]
        assert changed["items"][0]["quantity"] == 2
        preview = dict(chat("Preview dikhao."))["confirmation_required"]
        assert preview["total_paise"] == 29800
        assert preview["constraints"]["budget"] == 299
        assert preview["constraints"]["allergens"] == ["peanut"]
        for ambiguous in ("Haan", "Theek hai", "Haan, confirm kar do?", "Shayad"):
            events = dict(chat(ambiguous))
            assert events["done"]["stage"] == "AWAITING_CONFIRMATION"
            assert "tool_call_started" not in events and "order_placed" not in events
        assert dict(chat("Nahi."))["done"]["stage"] == "CART_EDITING"
        assert "order_placed" not in dict(chat("Confirm order"))
        assert options("Thoda kam spicy option dikhao.") == {"jain"}
        with engine.connect() as db:
            assert db.scalar(text("SELECT count(*) FROM orders")) == 0

        # A new thread keeps the account budget. Raise it only via a separate test identity.
        cid = None
        login = http.post(
            "/api/eval/token", json=dict(city="Test", allergens=[], diet="veg", budget=3000)
        ).json()
        http.headers["Authorization"] = "Bearer " + login["token"]
        assert "recommendation" in dict(chat("Bhai spicy veg chahiye"))
        chat("Pehla wala add kar do.")
        chat("Isko 15 kar do.")
        assert dict(chat("Checkout"))["confirmation_required"]["high_value"]
        assert dict(chat("Confirm order"))["done"]["stage"] == "AWAITING_HIGH_VALUE_CONFIRMATION"
        ambiguous = dict(chat("Haan, order kar do."))
        assert "tool_call_started" not in ambiguous and "order_placed" not in ambiguous
        assert ambiguous["done"]["stage"] == "AWAITING_HIGH_VALUE_CONFIRMATION"
        assert "order_placed" in dict(chat("Confirm high-value order"))
