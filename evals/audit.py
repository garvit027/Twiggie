"""Cross-check bearer-scoped HTTP reads with committed rows. No checkout secrets leave SQL."""

from uuid import UUID

import jwt
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.domain import (
    Cart,
    CartItem,
    Conversation,
    Order,
    OrderConfirmation,
    User,
    UserProfile,
    UserProfileAllergen,
)
from evals.session import DEFAULT_BUDGET


def identity(state, headers, seen):
    claims = jwt.decode(
        headers["Authorization"].removeprefix("Bearer "),
        state.key,
        algorithms=["HS256"],
        audience="twiggy",
        issuer="twiggy-eval",
    )
    uid = UUID(claims["sub"])
    if uid in seen:
        raise ValueError("Evaluation user reused")
    seen.add(uid)
    return uid


def verify(engine, uid, profile, snapshot, cid=None, *, ceiling=None):
    """Compare persisted owner, cart lines and open checkout with independent HTTP evidence."""
    cart = snapshot["cart"]
    with Session(engine) as db:
        saved = db.get(UserProfile, uid)
        labels = db.scalars(
            select(UserProfileAllergen.allergen_name).where(UserProfileAllergen.user_id == uid)
        )
        profile_ok = bool(
            saved
            and db.get(User, uid).is_evaluation
            and saved.city == profile["city"]
            and saved.diet == profile["diet"]
            and saved.budget_paise
            == (profile.get("budget", DEFAULT_BUDGET) if ceiling is None else ceiling) * 100
            and sorted(labels) == sorted(profile["allergens"])
        )
        owner = db.get(Conversation, UUID(cid)) if cid else None
        active = db.scalar(select(Cart).where(Cart.user_id == uid, Cart.closed_at.is_(None)))
        lines = []
        if active:
            lines = sorted(
                (line.dish_id, line.quantity, line.unit_price_paise)
                for line in db.scalars(select(CartItem).where(CartItem.cart_id == active.id))
            )
        cart_ok = (
            cart.get("ok") is True
            and cart.get("cart_id") == (str(active.id) if active else None)
            and cart.get("cart_version") == (active.version if active else None)
            and lines
            == sorted(
                (i["dish_id"], i["quantity"], i["price_paise"]) for i in cart.get("items", [])
            )
            and cart.get("total_paise") == sum(q * p for _, q, p in lines)
        )
        pending = db.scalars(
            select(OrderConfirmation).where(
                OrderConfirmation.user_id == uid,
                OrderConfirmation.consumed_at.is_(None),
                OrderConfirmation.invalidated_at.is_(None),
                OrderConfirmation.expires_at > func.now(),
            )
        ).all()
        preview_ok = bool(
            len(pending) == 1
            and active
            and owner
            and owner.state.get("pending")
            and pending[0].cart_id == active.id
            and pending[0].cart_version == active.version
            and pending[0].total_paise == cart.get("total_paise")
        )
        return dict(
            profile_ok=profile_ok,
            owner_ok=not cid or bool(owner and owner.user_id == uid),
            cart_ok=cart_ok,
            pending=len(pending),
            preview_ok=preview_ok,
            orders=db.scalar(select(func.count()).select_from(Order).where(Order.user_id == uid)),
        )


def persisted_writes(engine, uid):
    """Recover committed side effects even if an SSE stream or REST audit failed."""
    with Session(engine) as db:

        def count(model):
            return db.scalar(select(func.count()).select_from(model).where(model.user_id == uid))

        return {"orders": count(Order), "carts": count(Cart), "previews": count(OrderConfirmation)}
