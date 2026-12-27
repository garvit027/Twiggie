"""This module alone can submit placement. No provider function grants consent."""

import json
import re

from app.agent.constraints import check_cart
from app.agent.provider import AgentError
from app.agent.state import Stage


def money(paise):
    return f"₹{paise // 100}.{paise % 100:02}"


def label(value: str) -> str:
    """Quote untrusted display text so a name cannot introduce its own line of instructions."""
    return json.dumps(" ".join(value.split()), ensure_ascii=False)


def details(cart):
    rows = [
        f"{i.quantity} × {label(i.name)} ({i.dish_id}) at {money(i.price_paise)}"
        for i in cart.items
    ]
    return ", ".join(rows) + f". Delivery ₹0.00. Total {money(cart.total_paise)}."


def approved(message, stage):
    if stage not in (Stage.AWAITING_CONFIRMATION, Stage.AWAITING_HIGH_VALUE_CONFIRMATION):
        return False
    pattern = (
        r"(?:yes,? )?confirm high[ -]value order"
        if stage == Stage.AWAITING_HIGH_VALUE_CONFIRMATION
        else r"(?:yes,? )?(?:confirm (?:the |my )?order|place (?:the |my )?order)"
    )
    return bool(re.fullmatch(pattern, message.strip().casefold().rstrip(".!")))


def require(result, state, store, emit, high=False):
    check_cart(state.limits, result)
    state.cart_id = str(result.cart_id)
    state.pending = store.seal(
        json.dumps(
            {
                "id": result.confirmation_id,
                "cart": state.cart_id,
                "version": result.cart_version,
                "total": result.total_paise,
            }
        )
    )
    state.stage = Stage.AWAITING_HIGH_VALUE_CONFIRMATION if high else Stage.AWAITING_CONFIRMATION
    phrase = "Confirm high-value order" if high else "Confirm order"
    emit(
        "confirmation_required",
        stage=state.stage,
        group_id=str(result.group_id) if result.group_id else None,
        items=[i.model_dump() for i in result.items],
        total_paise=result.total_paise,
        delivery_paise=0,
        expires_at=result.expires_at.isoformat(),
        constraints=state.limits.model_dump(),
        reply=phrase,
        high_value=result.high_value,
    )
    limits = state.limits
    terms = f"{limits.diet}, {label(state.city)}, excluded allergens: "
    terms += f"{', '.join(limits.allergens) or 'none declared'}"
    if limits.budget is not None:
        terms += f", budget ₹{limits.budget}"
    if limits.minutes:
        terms += f", estimated within {limits.minutes} min"
    if limits.min_spice or limits.max_spice != 5:
        terms += f", spice {limits.min_spice}–{limits.max_spice}"
    return (
        details(result)
        + f" {terms}. "
        + ("Additional approval required. " if high else "")
        + f"Reply “{phrase}” to proceed."
    )


async def confirm(message, state, store, tools, emit):
    high = state.stage == Stage.AWAITING_HIGH_VALUE_CONFIRMATION
    if not state.pending or not approved(message, state.stage):
        raise AgentError("CONSENT", "Please request a fresh preview.")
    sealed, state.pending = state.pending, None
    state.stage = Stage.CART_EDITING
    expected = json.loads(store.open(sealed))
    cart = await tools.call("view_cart")
    check_cart(state.limits, cart)
    if (str(cart.cart_id), cart.cart_version, cart.total_paise) != (
        expected["cart"],
        expected["version"],
        expected["total"],
    ):
        raise AgentError("STALE", "The cart changed. Please request a fresh preview.")
    result = await tools.call(
        "place_order", confirmation_id=expected["id"], confirm_high_value=high
    )
    if result.total_paise != expected["total"] or str(result.cart_id) != expected["cart"]:
        raise AgentError("MCP", "Unexpected checkout result. Check order status before retrying.")
    if not result.ok:
        return require(result, state, store, emit, True)
    state.stage = Stage.ORDER_PLACED
    state.order_id = str(result.order_id)
    state.cart_id = state.focus = None
    emit("order_placed", order_id=state.order_id, total_paise=result.total_paise)
    return f"Simulated order {state.order_id} placed for {money(result.total_paise)}."
