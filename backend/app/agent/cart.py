"""Resolve user references against live MCP data. A plan alone cannot select an item."""

import re

from app.agent.confirmation import details, label
from app.agent.constraints import eligible
from app.agent.provider import AgentError, Plan
from app.agent.state import Choice, Stage

ORDINALS = ("first", "second", "third", "fourth", "fifth")
NUMBERS = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")
DRINK = re.compile(
    r"\b(drink|beverage|cola|soda|juice|coffee|tea|chai|milkshake|lassi|smoothie)\b", re.I
)


def explicit(text, identifier):
    return bool(
        identifier and re.search(r"(?<![\w.-])" + re.escape(identifier) + r"(?![\w-])", text, re.I)
    )


def ordinal(text):
    matches = re.findall(r"\b(first|second|third|fourth|fifth)\b", text)
    if len(matches) == 1:
        return ORDINALS.index(matches[0]) + 1


def followup(text, choice):
    """Resolve a reply only against options displayed in the previous turn."""
    if not choice:
        return None
    value = re.sub(r"^(?:the |option )", "", text).removesuffix(" one")
    selection = next((d for d in choice.options if d.casefold() == value), None)
    if value in ORDINALS or re.fullmatch("[1-5]", value):
        pos = ORDINALS.index(value) + 1 if value in ORDINALS else int(value)
        if pos <= len(choice.options):
            selection = choice.options[pos - 1]
    if selection:
        return Plan(
            name=choice.operation,
            args={
                "quantity": choice.quantity,
                "dish_id": choice.replace or selection,
                "replacement_id": selection if choice.replace else "",
            },
        )


def ask(state, op, cart, items, quantity, old=None):
    state.choice = Choice(
        operation=op,
        options=[d.dish_id for d in items[:5]],
        quantity=quantity,
        cart_version=cart.cart_version,
        replace=old.dish_id if old else None,
    )
    return "Which dish should I use? " + ", ".join(
        f"{label(d.name)} ({d.dish_id})" for d in items[:5]
    )


def matching(items, query):
    if query.casefold() in ("drink", "beverage"):
        return [d for d in items if DRINK.search(d.name)]
    return [d for d in items if query.casefold() in d.name.casefold()]


def target(items, text, focus, query=""):
    hits = [d for d in items if explicit(text, d.dish_id)]
    if hits:
        return hits
    named = [d for d in items if explicit(text, d.name)]
    if named:
        return named
    if query and explicit(text, query):
        return matching(items, query)
    if len(items) > 1 and re.search(r"\b(it|that|this)\b", text):
        return [d for d in items if d.dish_id == focus]
    if query:
        return []
    return items


def units(text, args, old):
    if old and re.search(r"\bdouble\b", text):
        if old.quantity > 49:
            raise AgentError("QUANTITY", "You can order up to 99 units of one dish.")
        return 2 * old.quantity
    if args.quantity is not None:
        n = args.quantity
        if re.search(rf"\b(?:x)?{n}\b", text) or (
            n <= len(NUMBERS) and explicit(text, NUMBERS[n - 1])
        ):
            return n
        if n != 1 or old:
            raise AgentError("CLARIFY", "How many units should I use?")
    if old:
        return old.quantity
    return 1


def updated(state, result, emit, focus=None):
    state.focus = focus
    if focus:
        state.mentioned = list(dict.fromkeys([focus] + state.mentioned))[:20]
    state.stage = Stage.CART_EDITING
    state.cart_id = str(result.cart_id) if result.cart_id else None
    emit(
        "cart_updated",
        cart=result.model_dump(mode="json", exclude_none=True, exclude={"confirmation_id"}),
    )
    return details(result) if result.items else "Your cart is empty."


async def edit(text, state, plan, tools, emit, choice=None):
    op, a = plan.name, plan.args
    if not choice:
        verbs = {
            "add_to_cart": "add|order|take|want|choose|get me",
            "update_cart_item": "make|set|change|replace|swap|substitute|increase|decrease|double",
            "remove_cart_item": "remove|delete|drop",
        }
        if not re.search(rf"\b({verbs[op]})\b", text) or re.search(
            r"\b(not|never|don['’]?t|instead of adding|should|if|might|maybe|why)\b", text
        ):
            return "What change would you like to make?"
    ids = [] if choice else [d.upper() for d in re.findall(r"\bd[0-9]{4}\b", text)]
    if len(ids) > 1 and not (
        len(ids) == 2
        and op == "update_cart_item"
        and re.search(r"\b(replace|swap|substitute)\b", text)
    ):
        return "Which single dish should I change?"
    if op == "remove_cart_item" and not choice and explicit(text, a.dish_id):
        # Even when a stale price blocks view_cart, the server can remove an exact ID.
        return updated(state, await tools.call(op, dish_id=a.dish_id), emit)

    cart = await tools.call("view_cart")
    cid = str(cart.cart_id) if cart.cart_id else None
    if choice and (cid, cart.cart_version) != (state.cart_id, choice.cart_version):
        raise AgentError("STALE", "Your cart changed. Please select the item again.")
    state.cart_id = cid
    old = None
    if op != "add_to_cart":
        if choice:
            hits = [d for d in cart.items if d.dish_id == a.dish_id]
        else:
            hits = target(
                cart.items, text, state.focus, a.query if op == "remove_cart_item" else ""
            )
        if (
            not choice
            and op == "remove_cart_item"
            and not a.query
            and not re.search(r"\b(it|this|that)\b", text)
        ):
            hits = [d for d in hits if explicit(text, d.dish_id) or explicit(text, d.name)]
        if not hits or (ids and ids[0] not in [item.dish_id for item in hits]):
            return "Which dish ID in your cart do you mean?"
        if len(hits) > 1:
            if op == "remove_cart_item":
                return ask(state, op, cart, hits, 1)
            if a.quantity and not re.search(r"\b(replace|swap|substitute)\b", text):
                return ask(state, op, cart, hits, units(text, a, hits[0]))
            return "Which cart item ID do you want to change?"
        old = hits[0]
        if op == "remove_cart_item":
            return updated(state, await tools.call(op, dish_id=old.dish_id), emit)

    quantity = choice.quantity if choice else units(text, a, old)
    if old and not (
        (choice and choice.replace) or re.search(r"\b(replace|swap|substitute)\b", text)
    ):
        if not a.quantity and "double" not in text:
            return "How many would you like?"
        chosen = old
    else:
        selected = a.replacement_id if old else a.dish_id
        pos = ordinal(text)
        if ids and not choice and (not old or ids[-1] != old.dish_id):
            selected = ids[-1]
        elif pos and not choice:
            if pos > len(state.suggestions):
                return "Which dish ID should I use?"
            selected = state.suggestions[pos - 1]
        elif not choice and not explicit(text, selected):
            selected = ""
        query = a.query if not selected and explicit(text, a.query) else ""
        milder = bool(re.search(r"\b(milder|less spicy)\b", text))
        if not selected and not query:
            if old and not milder:
                return "Which replacement dish ID would you like?"
            if not old and not re.search(r"\b(it|this|that|one)\b", text):
                return "Which dish ID should I add?"
        options = (
            await tools.call(
                "recommend_dishes",
                query=query,
                restaurant_id=cart.restaurant_id,
                dish_id=selected or None,
            )
        ).items
        options = [
            d
            for d in options
            if eligible(state.limits, d, quantity) and (not old or d.dish_id != old.dish_id)
        ]
        if old and milder:
            options = [d for d in options if 0 < d.spice_level < old.spice_level]
        if selected:
            options = [d for d in options if d.dish_id == selected]
        elif not old and not query:
            options = [d for d in options if d.dish_id in state.suggestions]
        if not options:
            return "No eligible match found. Which other dish should I look for?"
        if len(options) > 1:
            return ask(state, op, cart, options, quantity, old)
        chosen = options[0]
    others = [i for i in cart.items if not old or i.dish_id != old.dish_id]
    if not eligible(state.limits, chosen, quantity) or any(
        not eligible(state.limits, d, d.quantity) for d in others
    ):
        raise AgentError("CONSTRAINT", "That change conflicts with your limits.")
    params = dict(
        dish_id=old.dish_id if old else chosen.dish_id,
        quantity=quantity,
        budget=state.limits.budget,
    )
    if old and old.dish_id != chosen.dish_id:
        params["replacement_id"] = chosen.dish_id
    result = await tools.call(op, **params)
    return updated(state, result, emit, chosen.dish_id)
