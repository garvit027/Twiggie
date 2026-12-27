"""Browser login, account updates and cookie-bound chat against the shared HTTP fixture."""

from secrets import token_hex, token_urlsafe

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.api.commerce import COOKIE
from app.core.config import Settings
from app.main import create_app

WEB = {"X-Twiggy": "web"}


def credentials():
    return {"email": token_hex(8) + "@example.com", "password": token_urlsafe(25)}


def preferences(email):
    return {
        "email": email,
        "address": "Test address",
        "city": "Test",
        "allergens": ["peanut"],
        "diet": "veg",
        "budget": 800,
    }


def test_credential_validation_and_missing_database():
    body = credentials()
    with TestClient(create_app(Settings(_env_file=None, postgres_password=None))) as http:
        assert http.get("/api/me").status_code == 401
        for path in ("/api/auth/signup", "/api/auth/login"):
            assert http.post(path, json=body).status_code == 403
            assert http.post(path, headers=WEB, json=body).status_code == 503
            invalid = http.post(path, headers=WEB, json=dict(body, password=body["password"][:6]))
            assert invalid.status_code == 422 and body["password"][:6] not in invalid.text
            invalid = http.post(path, headers=WEB, json=dict(body, email="bad"))
            assert invalid.status_code == 422 and body["password"] not in invalid.text
        bad_origin = http.post("/api/auth/logout", headers={**WEB, "Sec-Fetch-Site": "cross-site"})
        assert bad_origin.status_code == 403


@pytest.mark.integration
def test_browser_session_lifecycle(live):
    url, engine = live
    body = credentials()
    with httpx.Client(base_url=url, trust_env=False) as http:
        response = http.post("/api/auth/signup", headers=WEB, json=body)
        assert response.json() == {"email": body["email"], "profile": None}
        cookie = response.headers["set-cookie"].lower()
        assert "httponly" in cookie and "samesite=strict" in cookie and "path=/api" in cookie
        assert response.headers["cache-control"] == "no-store"
        with engine.connect() as db:
            encoded = db.scalar(text("SELECT password_hash FROM users"))
            assert encoded.startswith("$argon2id$") and body["password"] not in encoded
        assert http.get("/api/me").json() == response.json()
        assert http.post("/api/auth/signup", headers=WEB, json=body).status_code == 409
        data = preferences(body["email"])
        assert http.put("/api/me", json=data).status_code == 403
        assert http.post("/api/commerce/view_cart", json={}).status_code == 403
        assert http.post("/api/chat", json={"message": "cart"}).status_code == 403
        assert http.post("/api/auth/logout").status_code == 403
        bad = http.put("/api/me", headers=WEB, json=dict(data, allergens=["unknown"]))
        assert bad.status_code == 422 and http.get("/api/me").json()["profile"] is None
        saved = http.put("/api/me", headers=WEB, json=dict(data, allergens=["groundnut"]))
        assert saved.status_code == 200
        assert saved.json()["profile"] == {k: v for k, v in data.items() if k != "email"}
        changed = dict(data, email=credentials()["email"], budget=950, address="Updated address")
        assert http.put("/api/me", headers=WEB, json=changed).status_code == 200
        with engine.connect() as db:
            assert db.scalar(text("SELECT count(*) FROM delivery_addresses")) == 2
            assert db.scalar(text("SELECT budget_paise FROM user_profiles")) == 95000
        assert http.post("/api/auth/logout", headers=WEB).status_code == 204
        assert COOKIE not in http.cookies and http.get("/api/me").status_code == 401
        unknown = http.post("/api/auth/login", headers=WEB, json=body)
        bad_password = http.post(
            "/api/auth/login",
            headers=WEB,
            json=dict(email=changed["email"], password=token_urlsafe(25)),
        )
        assert unknown.status_code == bad_password.status_code == 401
        assert unknown.text == bad_password.text
        login = http.post(
            "/api/auth/login", headers=WEB, json=dict(body, email=changed["email"].upper())
        )
        assert login.status_code == 200 and login.json()["email"] == changed["email"]
        assert login.json()["profile"]["address"] == changed["address"]


@pytest.mark.integration
def test_cookie_session_secures_commerce_and_streaming(live):
    url, _ = live
    body = credentials()
    with httpx.Client(base_url=url, headers=WEB, trust_env=False) as http:
        http.post("/api/auth/signup", json=body).raise_for_status()
        data = preferences(body["email"])
        http.put("/api/me", json=data).raise_for_status()
        assert (
            http.post("/mcp", headers={"Cookie": f"{COOKIE}={http.cookies[COOKIE]}"}).status_code
            == 401
        )
        bad = http.post(
            "/api/commerce/view_cart", headers={"Authorization": "Bearer unknown"}, json={}
        )
        assert bad.status_code == 401
        added = http.post("/api/commerce/add_to_cart", json={"dish_id": "veg"})
        assert added.json()["ok"]
        stream = http.post("/api/chat", json={"message": "cart"})
        assert "event: tool_call_completed" in stream.text
        assert "₹500.00" in stream.text and http.cookies[COOKIE] not in stream.text
        preview = http.post("/api/commerce/preview_order", json={}).json()
        changed = http.put("/api/me", json=dict(data, address="Another address"))
        assert changed.status_code == 200
        result = http.post(
            "/api/commerce/place_order", json={"confirmation_id": preview["confirmation_id"]}
        )
        assert result.json()["error"]["code"] == "INVALID_CONFIRMATION"
        assert http.put("/api/me", json=dict(data, budget=300)).status_code == 409
        assert http.get("/api/me").json()["profile"]["budget"] == 800
        assert http.post("/api/commerce/view_cart", json={}).json()["total_paise"] == 50000
