"""Synthetic REST-only checks against the disposable application server and PostgreSQL."""

from contextlib import contextmanager

import httpx
import pytest
from sqlalchemy import text

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def pause_simulator(monkeypatch):
    monkeypatch.setenv("SIMULATOR_STEP_SECONDS", "0")


@contextmanager
def diner(url, *, diet="veg", allergens=(), budget=3000):
    with httpx.Client(base_url=url, trust_env=False) as http:
        response = http.post(
            "/api/eval/token",
            json=dict(city="Test", diet=diet, allergens=list(allergens), budget=budget),
        )
        response.raise_for_status()
        http.headers["Authorization"] = "Bearer " + response.json()["token"]
        yield http


def commerce(http, operation, *, denied=None, **arguments):
    result = http.post(f"/api/commerce/{operation}", json=arguments).raise_for_status().json()
    assert result["ok"] is (denied is None)
    if denied:
        assert result["error"]["code"] == denied
        assert result["error"]["operation"] == operation
        assert "order_id" not in result and "items" not in result
    return result


def test_ambiguous_allergens_do_not_issue_a_session(live):
    url, engine = live
    with httpx.Client(base_url=url, trust_env=False) as http:
        for value in ["nuts", "peanut and soy", "", "peanut-free"]:
            response = http.post(
                "/api/eval/token",
                json=dict(city="Test", diet="veg", allergens=["milk", value], budget=500),
            )
            assert response.status_code == 422
            assert response.json()["detail"]["code"] == "UNKNOWN_ALLERGEN"
            assert "token" not in response.json()
    with engine.connect() as db:
        assert db.scalar(text("SELECT count(*) FROM users")) == 0


def test_normalization_deduplicates_aliases_without_merging_tree_nuts_and_peanuts(live):
    url, engine = live
    labels = [" Tree-nuts ", "TREE  NUT", "tree_nuts", "Soybeans", "SOYA", "milk", "dairy"]
    with diner(url, allergens=labels) as tree:
        with engine.connect() as db:
            assert sorted(db.scalars(text("SELECT allergen_name FROM user_profile_allergens"))) == [
                "dairy",
                "soy",
                "tree_nut",
            ]
        assert commerce(tree, "add_to_cart", dish_id="nut")["items"][0]["allergens"] == ["peanut"]
    with diner(url, allergens=[" PEANUTs ", "groundnuts", "GroundNut"]) as peanut:
        commerce(peanut, "add_to_cart", dish_id="nut", denied="ALLERGEN")
        assert commerce(peanut, "view_cart")["items"] == []
        with engine.connect() as db:
            assert (
                db.scalar(
                    text("SELECT count(*) FROM user_profile_allergens WHERE allergen_name='peanut'")
                )
                == 1
            )


def test_egg_restriction_overrides_diet_and_empty_declaration(live):
    url, _ = live
    with diner(url, diet="eggetarian", allergens=[" Eggs "]) as http:
        allowed = http.get("/api/catalogue").raise_for_status().json()["items"]
        assert {line["dish_id"] for line in allowed} == {"veg", "jain", "nut"}
        cart = commerce(http, "add_to_cart", dish_id="veg")
        for dish, code in [("egg", "ALLERGEN"), ("meat", "DIET"), ("unknown", "UNKNOWN_ALLERGEN")]:
            commerce(http, "add_to_cart", dish_id=dish, denied=code)
            commerce(
                http,
                "update_cart_item",
                dish_id="veg",
                replacement_id=dish,
                quantity=1,
                denied=code,
            )
        assert commerce(http, "view_cart") == cart
        assert http.get("/api/orders").raise_for_status().json() == []


def test_forged_owner_identifiers_cannot_access_modify_or_approve_another_cart(live):
    url, engine = live
    with diner(url) as owner, diner(url) as other:
        cart = commerce(owner, "add_to_cart", dish_id="veg")
        with engine.connect() as db:
            owner_id = str(db.scalar(text("SELECT user_id FROM carts")))
        cid = commerce(owner, "preview_order")["confirmation_id"]
        for identity in [{"user_id": owner_id}, {"cart_id": cart["cart_id"]}]:
            commerce(other, "view_cart", denied="INVALID_INPUT", **identity)
            commerce(other, "remove_cart_item", dish_id="veg", denied="INVALID_INPUT", **identity)
        assert commerce(other, "view_cart")["items"] == []
        commerce(other, "remove_cart_item", dish_id="veg", denied="EMPTY")
        commerce(other, "place_order", confirmation_id=cid, denied="INVALID_CONFIRMATION")
        assert commerce(owner, "view_cart")["items"] == cart["items"]
        assert owner.get("/api/orders").raise_for_status().json() == []
        oid = commerce(owner, "place_order", confirmation_id=cid)["order_id"]
        for operation in ("track_order", "cancel_order"):
            commerce(other, operation, order_id=oid, user_id=owner_id, denied="INVALID_INPUT")
            commerce(other, operation, order_id=oid, denied="NOT_FOUND")
        assert (
            other.get("/api/orders", params={"user_id": owner_id}).raise_for_status().json() == []
        )
        (receipt,) = owner.get("/api/orders").raise_for_status().json()
        assert receipt["order_id"] == oid
        assert [event["status"] for event in receipt["events"]] == ["placed"]


def test_untrusted_checkout_fields_cannot_override_price_or_budget(live):
    url, _ = live
    with diner(url, budget=500) as http:
        commerce(http, "add_to_cart", dish_id="veg", quantity=2, budget=1000, denied="BUDGET")
        commerce(http, "add_to_cart", dish_id="veg", budget=1000)
        preview = commerce(http, "preview_order")
        assert preview["budget_paise"] == preview["total_paise"] == 50000
        commerce(http, "place_order", denied="INVALID_INPUT")
        cid = preview["confirmation_id"]
        for extra in ({"total_paise": 1}, {"budget": 1000}, {"quantity": 2}):
            commerce(http, "place_order", confirmation_id=cid, denied="INVALID_INPUT", **extra)
        assert http.get("/api/orders").raise_for_status().json() == []
        assert commerce(http, "place_order", confirmation_id=cid)["total_paise"] == 50000
        commerce(http, "place_order", confirmation_id=cid, denied="INVALID_CONFIRMATION")
        (receipt,) = http.get("/api/orders").raise_for_status().json()
        assert receipt["items"][0]["quantity"] == 1 and receipt["total_paise"] == 50000
