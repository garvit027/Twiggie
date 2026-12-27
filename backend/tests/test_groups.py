"""Real HTTP requests with separate browser sessions and an isolated PostgreSQL schema."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import datetime
from secrets import token_hex, token_urlsafe

import httpx
import pytest
from sqlalchemy import text

pytestmark = pytest.mark.integration


@pytest.fixture
def diner(live):
    with ExitStack() as clients:

        def register(**overrides):
            session = clients.enter_context(
                httpx.Client(
                    base_url=live[0], trust_env=False, headers={"X-Twiggy": "web"}, timeout=10
                )
            )
            email = token_hex(10) + "@example.com"
            session.post(
                "/api/auth/signup", json={"email": email, "password": token_urlsafe(24)}
            ).raise_for_status()
            profile = dict(
                email=email,
                address="Test address",
                diet="veg",
                allergens=[],
                city="Test",
                budget=3000,
            )
            session.put("/api/me", json=profile | overrides).raise_for_status()
            return session

        yield register


def success(response):
    response.raise_for_status()
    return response.json()


def refused(response):
    assert 400 <= response.status_code < 500, response.status_code


def create(host):
    group = success(host.post("/api/groups", json={"restaurant_id": "shop"}))
    assert group["host"] and group["member_count"] == 1
    assert group["lines"] == [] and group["total_paise"] == 0
    return "/api/groups/" + group["id"]


def invite(host, path):
    return success(host.post(path + "/invite", json={}))["token"]


def join(guest, secret):
    return guest.post("/api/groups/join", json={"token": secret})


def edit(user, path, dish, quantity, **extra):
    return user.put(path + "/items", json=dict(dish_id=dish, quantity=quantity, **extra))


def commerce(user, operation, **args):
    return success(user.post("/api/commerce/" + operation, json=args))


def test_private_groups_and_expiring_rotating_invitations(diner, live):
    url, engine = live
    with httpx.Client(base_url=url, trust_env=False) as public:
        assert public.get("/api/groups").status_code == 401
        assert public.post("/api/groups", json={"restaurant_id": "shop"}).status_code == 401

    host, guest, outsider = diner(), diner(), diner(city="Elsewhere")
    refused(host.post("/api/groups", json={"restaurant_id": "closed"}))
    refused(outsider.post("/api/groups", json={"restaurant_id": "shop"}))
    path = create(host)
    assert success(guest.get("/api/groups")) == []
    refused(guest.get(path))
    refused(edit(guest, path, "veg", 1))
    refused(host.post(path + "/invite", json={}, headers={"Sec-Fetch-Site": "cross-site"}))

    first = success(host.post(path + "/invite", json={}))
    with engine.begin() as db:
        digest, deadline, now = db.execute(
            text("SELECT invite_digest, invite_expires_at, clock_timestamp() FROM dining_groups")
        ).one()
        assert digest and digest != first["token"]
        assert datetime.fromisoformat(first["expires_at"]) == deadline
        assert 870 < (deadline - now).total_seconds() <= 900
    for response in [host.get(path), host.get("/api/groups")]:
        assert first["token"] not in response.text and digest not in response.text
    truncated = first["token"][:-1]
    invalid = join(guest, truncated)
    assert invalid.status_code == 422 and truncated not in invalid.text
    assert invalid.headers["cache-control"] == "no-store"
    replacement = invite(host, path)
    refused(join(guest, first["token"]))
    with engine.begin() as db:
        db.execute(text("UPDATE dining_groups SET invite_expires_at=now()-interval '1 second'"))
    refused(join(guest, replacement))
    refused(join(outsider, invite(host, path)))
    member = success(join(guest, invite(host, path)))
    assert not member["host"] and member["member_count"] == 2
    assert [g["id"] for g in success(guest.get("/api/groups"))] == [member["id"]]
    for action in ["invite", "stage", "release", "close"]:
        refused(guest.post(path + "/" + action, json={}))
    refused(host.post(path + "/leave", json={}))
    pending = invite(host, path)
    assert host.post(path + "/close", json={}).status_code == 204
    for user in [host, guest]:
        refused(user.get(path))
        assert success(user.get("/api/groups")) == []
    refused(join(diner(), pending))


def test_concurrent_single_use_join_and_independent_ownership(diner):
    host = diner()
    path = create(host)
    secret = invite(host, path)
    guests = [diner(), diner()]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda user: join(user, secret), guests))
    assert sum(r.is_success for r in results) == 1
    winner = 0 if results[0].is_success else 1
    guest, outsider = guests[winner], guests[1 - winner]
    refused(results[1 - winner])
    refused(outsider.get(path))
    refused(join(outsider, secret))

    success(edit(host, path, "veg", 2))
    success(edit(guest, path, "veg", 2))
    updated = success(edit(guest, path, "veg", 1))
    assert updated["total_paise"] == 150000
    assert {line["mine"]: line["quantity"] for line in updated["lines"]} == {True: 1, False: 2}
    assert len({line["owner"] for line in updated["lines"]}) == 2
    assert "@example.com" not in str(updated) and "Test address" not in str(updated)
    other = next(line["owner"] for line in updated["lines"] if not line["mine"])
    refused(edit(guest, path, "veg", 0, owner=other))
    assert success(edit(guest, path, "veg", 0))["total_paise"] == 100000
    success(edit(guest, path, "jain", 1))
    assert guest.post(path + "/leave", json={}).status_code == 204
    refused(guest.get(path))
    refused(edit(guest, path, "veg", 0))
    remaining = success(host.get(path))
    assert remaining["member_count"] == 1 and remaining["total_paise"] == 100000
    assert remaining["lines"][0]["mine"] and remaining["lines"][0]["quantity"] == 2


def test_member_and_host_limits_apply_to_their_respective_totals(diner):
    host = diner(diet="nonveg", budget=1500)
    guest = diner(allergens=["groundnuts"], budget=700)
    path = create(host)
    success(join(guest, invite(host, path)))
    for dish in ["nut", "egg", "meat", "unavailable", "unknown", "closed"]:
        refused(edit(guest, path, dish, 1))
    for quantity in [True, -1, 100, 1.5]:
        refused(edit(guest, path, "veg", quantity))
    refused(edit(guest, path, "veg", 1, price_paise=1))
    success(edit(guest, path, "veg", 1))
    refused(edit(guest, path, "jain", 1))
    success(edit(host, path, "veg", 2))
    refused(edit(host, path, "veg", 3))
    assert success(host.get(path))["total_paise"] == 150000

    # A less restrictive guest cannot bypass the host's diet or allergies.
    other = create(guest)
    success(join(host, invite(guest, other)))
    refused(edit(host, other, "meat", 1))
    refused(edit(host, other, "nut", 1))
    assert success(guest.get(other))["total_paise"] == 0


def test_combined_quantity_cap_and_changed_prices_before_staging(diner, live):
    host, guest = diner(budget=100000), diner(budget=100000)
    path = create(host)
    success(join(guest, invite(host, path)))
    success(edit(host, path, "veg", 50))
    refused(edit(guest, path, "veg", 50))
    assert success(edit(guest, path, "veg", 49))["total_paise"] == 99 * 50000
    with live[1].begin() as db:
        db.execute(text("UPDATE dishes SET price_paise=50100 WHERE id='veg'"))
    refused(host.post(path + "/stage", json={}))
    assert commerce(host, "view_cart")["items"] == []
    assert not success(host.get(path))["staged"]
    success(edit(host, path, "veg", 0))
    success(edit(guest, path, "veg", 0))
    assert success(edit(guest, path, "veg", 1))["total_paise"] == 50100


def test_host_staging_release_and_high_value_checkout(diner, live):
    host, guest = diner(), diner()
    path = create(host)
    success(join(guest, invite(host, path)))
    success(edit(host, path, "veg", 2))
    success(edit(guest, path, "veg", 3))
    # Never silently replace a personal cart with the shared basket.
    assert commerce(host, "add_to_cart", dish_id="jain")["ok"]
    refused(host.post(path + "/stage", json={}))
    assert commerce(host, "view_cart")["items"][0]["dish_id"] == "jain"
    assert commerce(host, "remove_cart_item", dish_id="jain")["ok"]
    refused(guest.post(path + "/stage", json={}))
    pending = invite(host, path)
    assert success(host.post(path + "/stage", json={}))["staged"]
    cart = commerce(host, "view_cart")
    assert len(cart["items"]) == 1 and cart["items"][0]["quantity"] == 5
    assert cart["total_paise"] == 250000
    assert commerce(guest, "view_cart")["items"] == []
    refused(edit(guest, path, "veg", 0))
    refused(edit(host, path, "veg", 1))
    refused(guest.post(path + "/leave", json={}))
    refused(guest.post(path + "/release", json={}))
    assert not commerce(host, "add_to_cart", dish_id="jain")["ok"]
    assert not commerce(host, "remove_cart_item", dish_id="veg")["ok"]
    assert not commerce(host, "update_cart_item", dish_id="veg", quantity=1)["ok"]

    old = commerce(host, "preview_order")["confirmation_id"]
    assert not commerce(guest, "place_order", confirmation_id=old)["ok"]
    assert not success(host.post(path + "/release", json={}))["staged"]
    refused(join(diner(), pending))
    assert commerce(host, "view_cart")["items"] == []
    assert success(host.post(path + "/stage", json={}))["total_paise"] == 250000
    assert not commerce(host, "place_order", confirmation_id=old)["ok"]
    preview = commerce(host, "preview_order")
    assert preview["high_value"]
    challenge = commerce(host, "place_order", confirmation_id=preview["confirmation_id"])
    assert not challenge["ok"] and challenge["error"]["code"] == "HIGH_VALUE"
    with live[1].connect() as db:
        assert db.scalar(text("SELECT count(*) FROM orders")) == 0
    approval = dict(confirmation_id=challenge["confirmation_id"], confirm_high_value=True)
    assert not commerce(guest, "place_order", **approval)["ok"]
    order = commerce(host, "place_order", **approval)
    assert order["ok"] and order["total_paise"] == 250000
    assert not commerce(host, "place_order", **approval)["ok"]
    with live[1].connect() as db:
        assert db.scalar(text("SELECT count(*) FROM orders")) == 1
    for user in [host, guest]:
        refused(user.get(path))
        assert success(user.get("/api/groups")) == []


def test_changed_member_allergies_block_placement_after_preview(diner, live):
    host, guest = diner(), diner()
    path = create(host)
    success(join(guest, invite(host, path)))
    success(edit(host, path, "veg", 1))
    success(edit(guest, path, "nut", 1))
    success(host.post(path + "/stage", json={}))
    preview = commerce(host, "preview_order")
    account = success(guest.get("/api/me"))
    new_limits = dict(account["profile"], email=account["email"], allergens=["peanut"])
    success(guest.put("/api/me", json=new_limits))
    denied = commerce(host, "place_order", confirmation_id=preview["confirmation_id"])
    assert not denied["ok"] and denied["error"]["code"] != "DATABASE"
    with live[1].connect() as db:
        assert db.scalar(text("SELECT count(*) FROM orders")) == 0
    assert not success(host.post(path + "/release", json={}))["staged"]
    assert success(edit(guest, path, "nut", 0))["total_paise"] == 50000


def test_guest_egg_exclusion_and_group_is_not_personal_history(diner, live):
    from app.simulator.delivery import advance

    host = diner(diet="nonveg")
    guest = diner(diet="eggetarian", allergens=["egg"])
    path = create(host)
    success(join(guest, invite(host, path)))
    # Fixture egg has an empty declaration, but its category still establishes a conflict.
    refused(edit(guest, path, "egg", 1))
    assert commerce(guest, "add_to_cart", dish_id="egg")["error"]["code"] == "ALLERGEN"
    success(edit(guest, path, "veg", 1))
    success(host.post(path + "/stage", json={}))
    cid = commerce(host, "preview_order")["confirmation_id"]
    assert commerce(host, "place_order", confirmation_id=cid)["ok"]
    for _ in range(4):
        assert advance(live[1], 0.000001) == 1
    assert success(host.get("/api/me/preferences"))["delivered_orders"] == 0
    assert commerce(host, "prepare_usual")["error"]["code"] == "NO_HISTORY"
