"""Browser accounts use the same user, profile and policy tables as evaluation identities."""

from contextlib import contextmanager

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import EmailStr, Field, SecretStr, field_validator
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.commerce import COOKIE, LIFETIME, require_web_request, session_user, sign_token
from app.guardrails.policy import Blocked, aliases
from app.models.catalog import Allergen, City
from app.models.domain import (
    DeliveryAddress,
    OrderConfirmation,
    User,
    UserProfile,
    UserProfileAllergen,
)
from app.schemas.commerce import Input, Profile
from app.services.commerce import Commerce, latest_address

router = APIRouter()
passwords = PasswordHasher()
PRIVATE = {"Cache-Control": "no-store"}


class Credentials(Input):
    email: EmailStr
    password: SecretStr = Field(min_length=8, max_length=128)

    @field_validator("password")
    @classmethod
    def nonempty(cls, password):
        if not password.get_secret_value().strip():
            raise ValueError("Choose a password containing non-space characters")
        return password


class Preferences(Profile):
    email: EmailStr
    address: str = Field(min_length=1, max_length=500)

    @field_validator("city", "address")
    @classmethod
    def required_text(cls, value):
        value = " ".join(value.split())
        if not value or "\x00" in value:
            raise ValueError("Enter a nonempty address and city")
        return value


async def validation_error(request: Request, exc: RequestValidationError):
    """Never echo passwords, address text or raw credential bodies in validation errors."""
    if request.url.path == "/api/groups/join":
        return JSONResponse(
            {"detail": "Check your invitation link."}, status_code=422, headers=PRIVATE
        )
    if request.url.path not in {"/api/me", "/api/auth/login", "/api/auth/signup"}:
        return await request_validation_exception_handler(request, exc)
    field = exc.errors()[0]["loc"][-1]
    message = {
        "email": "Enter a valid email address.",
        "password": "Use a password of 8 to 128 characters, including a non-space character.",
        "address": "Enter a delivery address up to 500 characters.",
        "city": "Enter a valid delivery city.",
        "budget": "Enter a whole-rupee budget of zero or more.",
    }.get(field, "Check your account details and try again.")
    return JSONResponse({"detail": message}, status_code=422, headers=PRIVATE)


@contextmanager
def transaction(request):
    engine = request.app.state.engine
    if engine is None:
        raise HTTPException(503, "Account service unavailable.")
    try:
        with Session(engine) as db, db.begin():
            yield db
    except IntegrityError as exc:
        if exc.orig.sqlstate == "23505":
            raise HTTPException(409, "That email is already registered.") from None
        raise HTTPException(422, "Check your account details and try again.") from None
    except SQLAlchemyError:
        raise HTTPException(503, "Account service unavailable.") from None


def account(db, user):
    profile = db.get(UserProfile, user.id)
    data = {"email": user.email, "profile": None}
    if profile:
        address = latest_address(db, user.id)
        labels = db.scalars(
            select(UserProfileAllergen.allergen_name)
            .where(UserProfileAllergen.user_id == user.id)
            .order_by(UserProfileAllergen.allergen_name)
        )
        data["profile"] = {
            "city": profile.city,
            "diet": profile.diet,
            "allergens": list(labels),
            "budget": profile.budget_paise // 100,
            "address": address.address_line if address else "",
        }
    return JSONResponse(data, headers=PRIVATE)


def session_response(request, db, user):
    response = account(db, user)
    response.set_cookie(
        COOKIE,
        sign_token(user.id, request.app.state, "twiggy-web"),
        max_age=int(LIFETIME.total_seconds()),
        path="/api",
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https"
        or request.url.hostname not in {"localhost", "127.0.0.1", "::1"},
    )
    return response


@router.post("/api/auth/signup")
def signup(body: Credentials, request: Request):
    require_web_request(request)
    with transaction(request) as db:
        user = User(
            email=body.email.lower(),
            password_hash=passwords.hash(body.password.get_secret_value()),
        )
        db.add(user)
        db.flush()
        return session_response(request, db, user)


@router.post("/api/auth/login")
def login(body: Credentials, request: Request):
    require_web_request(request)
    password = body.password.get_secret_value()
    with transaction(request) as db:
        user = db.scalar(select(User).where(User.email == body.email.lower()))
        if user is None:
            # Do a full password operation even when the address is unknown.
            passwords.hash(password)
        else:
            try:
                passwords.verify(user.password_hash, password)
            except VerificationError:
                pass
            else:
                if passwords.check_needs_rehash(user.password_hash):
                    user.password_hash = passwords.hash(password)
                return session_response(request, db, user)
        raise HTTPException(401, "Email or password is incorrect.")


@router.post("/api/auth/logout", status_code=204)
def logout(request: Request):
    require_web_request(request)
    response = Response(status_code=204, headers=PRIVATE)
    response.delete_cookie(COOKIE, path="/api", httponly=True, samesite="strict")
    return response


def registered_user(db, uid, *, edit=False):
    # FOR NO KEY UPDATE serializes account edits while allowing concurrent FK checks
    # from commerce. Acquire the profile lock before changing the unique email field.
    user = db.get(User, uid, with_for_update={"key_share": True} if edit else None)
    if not user or user.is_evaluation:
        raise HTTPException(401, "Please sign in.")
    return user


@router.get("/api/me")
def me(request: Request):
    uid = session_user(request)
    with transaction(request) as db:
        return account(db, registered_user(db, uid))


@router.put("/api/me")
def save(body: Preferences, request: Request):
    uid = session_user(request)
    try:
        labels = aliases(body.allergens)
    except Blocked:
        raise HTTPException(422, "Select only supported allergen labels.") from None
    city = body.city.title()
    with transaction(request) as db:
        # Preserve the shared catalogue/profile lock order during profile edits.
        db.execute(text("SELECT pg_advisory_xact_lock_shared(hashtext('twiggy.catalogue'))"))
        user = registered_user(db, uid, edit=True)
        db.execute(insert(City).values(name=city).on_conflict_do_nothing())
        profile = db.get(UserProfile, uid, with_for_update=True)
        user.email = body.email.lower()
        if not profile:
            profile = UserProfile(user_id=uid)
            db.add(profile)
        profile.city = city
        profile.diet = body.diet
        profile.budget_paise = body.budget * 100
        db.flush()
        db.execute(delete(UserProfileAllergen).where(UserProfileAllergen.user_id == uid))
        for label in labels:
            db.execute(insert(Allergen).values(name=label).on_conflict_do_nothing())
            db.add(UserProfileAllergen(user_id=uid, allergen_name=label))
        previous = latest_address(db, uid)
        if not previous or (previous.city, previous.address_line) != (city, body.address):
            # Keep addresses on completed orders immutable.
            db.add(
                DeliveryAddress(
                    user_id=uid,
                    city=city,
                    address_line=body.address,
                    created_at=func.clock_timestamp(),
                )
            )
        db.flush()
        try:
            Commerce(db, uid).run("view_cart", Input())
        except Blocked as exc:
            raise HTTPException(
                409,
                f"{exc.details['reason']} Empty your cart before saving these changes.",
            ) from None
        db.execute(
            update(OrderConfirmation)
            .where(
                OrderConfirmation.user_id == uid,
                OrderConfirmation.consumed_at.is_(None),
                OrderConfirmation.invalidated_at.is_(None),
            )
            .values(invalidated_at=func.clock_timestamp())
        )
        return account(db, user)
