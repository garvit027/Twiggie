from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import jwt
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.guardrails.policy import Blocked, aliases
from app.models.catalog import Allergen, City
from app.models.domain import User, UserProfile, UserProfileAllergen
from app.schemas.commerce import TOOLS, Profile, Result
from app.services.commerce import invoke

router = APIRouter()


COOKIE = "twiggy_session"
LIFETIME = timedelta(hours=1)


def sign_token(uid, state, issuer):
    now = datetime.now(UTC)
    return jwt.encode(
        dict(sub=str(uid), jti=str(uuid4()), iat=now, exp=now + LIFETIME, aud="twiggy", iss=issuer),
        state.key,
        algorithm="HS256",
    )


def _subject(token, state, issuer):
    try:
        claims = jwt.decode(
            token,
            state.key,
            algorithms=["HS256"],
            audience="twiggy",
            issuer=issuer,
            options={"require": ["sub", "exp", "iat"]},
        )
        return UUID(claims["sub"])
    except (jwt.InvalidTokenError, ValueError):
        raise HTTPException(
            401,
            "Your session expired. Please sign in again.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None


def authenticate(headers, state):
    """MCP only accepts an explicit bearer header. Never fall back to a cookie."""
    values = headers.getlist("authorization")
    if len(values) == 1:
        scheme, _, token = values[0].partition(" ")
        if scheme.lower() == "bearer":
            return _subject(token, state, ("twiggy-eval", "twiggy-web"))
    raise HTTPException(401, "Valid bearer token required", headers={"WWW-Authenticate": "Bearer"})


def require_web_request(request):
    # This non-simple header requires preflight and we allow no cross-origin credentials.
    if request.headers.getlist("x-twiggy") != ["web"] or request.headers.get(
        "sec-fetch-site", "same-origin"
    ) not in {"same-origin", "none"}:
        raise HTTPException(403, "Use the Twiggy Genie web app for this request.")


def session_user(request: Request):
    token = request.cookies.get(COOKIE)
    if not token:
        raise HTTPException(401, "Please sign in.")
    if request.method not in {"GET", "HEAD"}:
        require_web_request(request)
    return _subject(token, request.app.state, "twiggy-web")


def request_user(request: Request):
    if "authorization" in request.headers:
        return authenticate(request.headers, request.app.state)
    return session_user(request)


@router.post("/api/eval/token")
def issue(profile: Profile, request: Request):
    state = request.app.state
    try:
        labels = aliases(profile.allergens)
    except Blocked as exc:
        raise HTTPException(422, exc.details) from None
    city = " ".join(profile.city.split()).title()
    if not city or "\x00" in city or len(city) > 100:
        raise HTTPException(422, "Invalid city")
    if state.engine is None:
        raise HTTPException(503, "Database unavailable")
    with Session(state.engine) as db, db.begin():
        db.execute(insert(City).values(name=city).on_conflict_do_nothing())
        user = User(is_evaluation=True)
        db.add(user)
        db.flush()
        uid = user.id
        db.add(
            UserProfile(
                user_id=uid, city=city, diet=profile.diet, budget_paise=profile.budget * 100
            )
        )
        db.flush()
        for label in labels:
            db.execute(insert(Allergen).values(name=label).on_conflict_do_nothing())
            db.add(UserProfileAllergen(user_id=uid, allergen_name=label))
    token = sign_token(uid, state, "twiggy-eval")
    return JSONResponse({"token": token}, headers={"Cache-Control": "no-store"})


@router.post("/api/commerce/{operation}", response_model=Result, response_model_exclude_none=True)
def commerce(
    operation: str, arguments: dict, request: Request, conversation_id: UUID | None = None
):
    state = request.app.state
    uid = request_user(request)
    if operation not in TOOLS:
        raise HTTPException(404)
    if state.engine is None:
        raise HTTPException(503)
    return invoke(state.engine, uid, operation, arguments, conversation_id=conversation_id)
