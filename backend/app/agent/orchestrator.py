"""Plan once, verify against the user's message, and execute bounded MCP operations."""

import re

from app.agent.cart import NUMBERS, edit, explicit, followup, updated
from app.agent.confirmation import approved, confirm, details, label, money, require
from app.agent.constraints import ConstraintQuestion, check_cart, eligible, tighten
from app.agent.hinglish import normalize_request
from app.agent.natural import Search, parse_search, refine_search
from app.agent.provider import FUNCTIONS, AgentError, Arguments, Plan, Provider
from app.agent.state import Stage, State
from app.simulator.eta import estimate_eta

ORDER_ID = r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}"


def local_plan(text):
    if match := re.fullmatch(r"add (d[0-9]{4})(?: x([1-9][0-9]?))?", text):
        return Plan(
            name="add_to_cart", args={"dish_id": match[1].upper(), "quantity": int(match[2] or "1")}
        )
    if match := re.fullmatch(r"make it (\w+)", text):
        if match[1] in NUMBERS:
            return Plan(name="update_cart_item", args={"quantity": NUMBERS.index(match[1]) + 1})
        if re.fullmatch(r"[1-9][0-9]?", match[1]):
            return Plan(name="update_cart_item", args={"quantity": int(match[1])})
        if match[1].isdigit() or match[1] == "zero":
            raise AgentError("QUANTITY", "Choose 1 to 99 units or remove the dish.")
    if match := re.fullmatch(r"replace (d[0-9]{4}) with (d[0-9]{4})", text):
        return Plan(
            name="update_cart_item",
            args={"dish_id": match[1].upper(), "replacement_id": match[2].upper()},
        )
    if text in ("replace that with something milder", "replace that with something less spicy"):
        return Plan(name="update_cart_item", args={"spice": "milder"})
    if match := re.fullmatch(r"remove (d[0-9]{4})", text):
        return Plan(name="remove_cart_item", args={"dish_id": match[1].upper()})
    if text in ("remove the drink", "remove the beverage"):
        return Plan(name="remove_cart_item", args={"query": text.split()[-1]})
    if match := re.fullmatch(r"(?:show )?menu (r[0-9]{3})", text):
        return Plan(name="get_menu", args={"query": match[1].upper()})
    for pattern, name in [
        (
            r"(?:checkout|check out|preview(?: my| the)? order|place (?:my |the )?order)",
            "preview_order",
        ),
        (r"(?:show (?:my )?cart|view cart|how much does it cost now|total|cart)", "view_cart"),
        (r"(?:show|recommend) dishes", "recommend_dishes"),
        (r"show (?:mild dishes|dishes within 30 minutes|dishes under ₹300)", "recommend_dishes"),
        (r"(?:show|recommend) restaurants", "search_restaurants"),
        (r"add (?:it|that|(?:the )?(?:first|second|third|fourth|fifth)(?: one)?)", "add_to_cart"),
        (rf"track (?:my |the )?order(?: {ORDER_ID})?", "track_order"),
        (rf"cancel (?:my |the )?order(?: {ORDER_ID})?", "cancel_order"),
    ]:
        if re.fullmatch(pattern, text):
            return Plan(name=name)


def apply_limits(state, message, args):
    try:
        found = tighten(state.limits, message, args, resolving=next(iter(state.questions), None))
    except ConstraintQuestion as exc:
        state.questions = list(dict.fromkeys(state.questions + list(exc.fields)))
        raise
    state.questions = [field for field in state.questions if field not in found]
    if state.questions:
        raise ConstraintQuestion(state.questions[0])


async def request_plan(message, state, provider, emit):
    usage = {}
    context = state.model_dump(
        mode="json", exclude={"pending", "usage", "order_id", "cart_id", "choice", "questions"}
    )
    try:
        plan = await provider.plan(message, context)
        if plan is None and provider.name in {"local", "hybrid"}:
            return None
        usage = plan.usage
    except AgentError as exc:
        usage = exc.usage
        raise
    finally:
        if usage:
            for key, n in usage.items():
                state.usage[key] = state.usage.get(key, 0) + n
            emit("model_usage", usage=usage)
    if plan.name not in FUNCTIONS:
        raise AgentError("PERMISSION", "That action requires a separate user decision.")
    apply_limits(state, message, plan.args)
    return plan


async def order_status(text, state, tools, op):
    ids = re.findall(rf"\b{ORDER_ID}\b", text)
    if len(ids) > 1:
        return "Which single order ID should I use?"
    oid = ids[0] if ids else state.order_id
    if not oid:
        return "Which order ID should I use?"
    if op == "cancel_order" and not re.fullmatch(
        rf"(?:please )?cancel (?:my |the )?(?:last )?order(?: {oid})?", text
    ):
        return f"Do you want to cancel order {oid}? Reply “Cancel order {oid}” to cancel."
    result = await tools.call(op, order_id=oid)
    state.order_id = oid
    return f"Order {oid} is {result.status}."


def preference_request(text):
    if re.fullmatch(r"(?:please )?(?:order|prepare|reorder|add) my usual(?: order)?", text):
        return "usual"
    if re.fullmatch(
        r"(?:find|recommend|suggest|show)(?: me)? (?:something |food |dishes )?"
        r"(?:similar to|like) my last (?:order|meal)",
        text,
    ):
        return "similar"
    if re.fullmatch(
        r"(?:find|recommend|suggest|show)(?: me)? something "
        r"(?:new|i (?:haven['’]?t|have not|never) (?:tried|ordered)(?: before)?)",
        text,
    ):
        return "untried"
    if text in {
        "what should i eat now",
        "what should i eat right now",
        "recommend dishes",
        "recommend something",
        "show dishes for now",
        "what's good now",
    }:
        return "now"


async def discover(message, state, tools, plan, emit, mode=None, search: Search | None = None):
    state.stage = Stage.DISCOVERING
    op, query = plan.name, plan.args.query
    if op == "get_menu":
        if not query or not (query in state.restaurants or explicit(message, query)):
            return "Which restaurant ID should I use?"
        result = await tools.call(op, restaurant_id=query)
    else:
        result = await tools.call("recommend_dishes", query=query, mode=mode or "catalogue")
    quantity = search.quantity if search else 1
    items = [d for d in result.items if eligible(state.limits, d, quantity)]
    if search:
        items = sorted((d for d in items if search.matches(d)), key=search.rank)
    if (
        query
        and explicit(message, query)
        and any(d.cuisine and d.cuisine.casefold() == query.casefold() for d in items)
    ):
        state.cuisine = query
    if op == "search_restaurants":
        restaurants = await tools.call(op, query=query)
        available = {d.restaurant_id for d in items}
        shops = [r for r in restaurants.restaurants if r.restaurant_id in available][:5]
        state.restaurants = [r.restaurant_id for r in shops]
        state.suggestions = []
        if not shops:
            return "Which other cuisine should I look for?"
        emit("recommendation", restaurants=[r.model_dump() for r in shops])
        return "\n".join(
            f"{label(r.name)} ({r.restaurant_id}) · {label(r.cuisine)} · {r.rating}/5"
            for r in shops
        )
    choices = items[:5]
    state.suggestions = [d.dish_id for d in choices]
    state.mentioned = list(dict.fromkeys(state.suggestions + state.mentioned))[:20]
    if not choices and mode:
        return "No matches within your limits and kitchen hours. Try “Show dishes”."
    if not choices and search:
        source = " from that restaurant" if search.restaurant else ""
        return (
            f"No matching dishes{source} are available for that quantity within your "
            "budget, diet, allergen and delivery limits. Which other dish should I look for?"
        )
    if not choices:
        return "No matching dishes fit those limits. Which other cuisine should I try?"
    for item in choices:
        eta = estimate_eta(item.prep_minutes)
        emit(
            "recommendation",
            item=item.model_dump(),
            eta_minutes=eta.total_minutes,
            distance_source=eta.distance_source,
            **({"requested_quantity": quantity} if search else {}),
        )
    listing = "\n".join(
        f"{label(d.name)} ({d.dish_id}) · {label(d.restaurant_name or d.restaurant_id)}"
        f" · {money(d.price_paise)} · spice {d.spice_level or 'unknown'}"
        f" · ~{estimate_eta(d.prep_minutes).total_minutes} min"
        for d in choices
    )
    if quantity > 1:
        listing = f"Options for {quantity} portions, priced per portion.\n" + listing
    if search and search.light:
        listing = "I ranked lighter options by name. Nutrition data is unavailable.\n" + listing
    return listing


async def turn(message, state: State, store, tools, provider: Provider, emit):
    if state.pending and approved(message, state.stage):
        state.intent = "confirm"
        return await confirm(message, state, store, tools, emit)
    text = normalize_request(message)
    if state.pending and text in ("yes", "ok", "maybe", "sure", "go ahead"):
        phrase = (
            "Confirm high-value order"
            if state.stage == Stage.AWAITING_HIGH_VALUE_CONFIRMATION
            else "Confirm order"
        )
        return f"Please reply “{phrase}” to approve this preview."
    if state.pending:
        state.pending = None
        state.stage = Stage.CART_EDITING
        if text in ("no", "stop", "cancel", "never mind", "nevermind"):
            return "Checkout stopped. Your cart is unchanged."

    choice, state.choice = state.choice, None
    plan = followup(text, choice)
    if not plan:
        choice = None
        plan = local_plan(text)
    # Capture restrictions even if the provider is unavailable or chooses to clarify.
    resolving = bool(state.questions)
    if not (
        resolving
        and plan
        and plan.name in {"view_cart", "remove_cart_item", "track_order", "cancel_order"}
    ):
        apply_limits(state, message, Arguments())
        if resolving:
            return "I’ve updated your limits. What would you like to do next?"
    if "confirm" in text:
        return "Would you like a fresh order preview?"
    mode = preference_request(text)
    if mode == "usual":
        state.intent = "prepare_usual"
        cart = await tools.call("prepare_usual", cuisine=state.cuisine, **state.limits.model_dump())
        updated(state, cart, emit, cart.items[0].dish_id if len(cart.items) == 1 else None)
        preview = await tools.call("preview_order", budget=state.limits.budget)
        if preview.cart_id != cart.cart_id or preview.items != cart.items:
            raise AgentError("STALE", "The cart changed. Please review your cart again.")
        return "Based on your delivered orders. " + require(preview, state, store, emit)
    if mode:
        plan = Plan(name="recommend_dishes", args={"query": state.cuisine or ""})
    search = None
    if not plan:
        plan = await request_plan(message, state, provider, emit)
        if plan is None:
            # Local discovery is read-only. Never replay a business operation.
            search = parse_search(message)
            if search:
                plan = Plan(
                    name="search_restaurants" if search.shops else "recommend_dishes",
                    args={"query": search.query},
                )
            else:
                state.suggestions = []
                plan = Plan(name="clarify")
        elif provider.name in {"self_hosted", "hybrid"} and plan.name in {
            "recommend_dishes",
            "search_restaurants",
        }:
            # Apply the local catalogue interpretation to proposed searches.
            search = refine_search(message, plan.args.query)
            if search:
                plan.args.query = search.query
    op = state.intent = plan.name
    if op == "clarify":
        return "Which dish or cuisine would you like?"
    if op in ("track_order", "cancel_order"):
        return await order_status(text, state, tools, op)
    if op in ("recommend_dishes", "search_restaurants", "get_menu"):
        return await discover(message, state, tools, plan, emit, mode, search)
    if op in ("add_to_cart", "update_cart_item", "remove_cart_item"):
        return await edit(text, state, plan, tools, emit, choice)

    cart = await tools.call("view_cart")
    state.cart_id = str(cart.cart_id) if cart.cart_id else None
    if op == "view_cart":
        if cart.items:
            state.stage = Stage.CART_EDITING
        return details(cart) if cart.items else "Your cart is empty."
    check_cart(state.limits, cart)
    result = await tools.call("preview_order", budget=state.limits.budget)
    return require(result, state, store, emit)
