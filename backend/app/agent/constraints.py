"""Validate provider suggestions against the message, saved limits and structured MCP data."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from app.agent.hinglish import normalize_limits
from app.agent.provider import AgentError, Arguments
from app.guardrails.policy import Blocked, aliases
from app.schemas.commerce import Item, Result
from app.simulator.eta import estimate_eta

if TYPE_CHECKING:
    from app.agent.state import Limits

# Ordered by the subset of dishes allowed, from widest to narrowest.
DIETS = ("nonveg", "eggetarian", "veg", "jain")
_QUESTIONS = {
    "diet": "Which supported diet should I use (veg, Jain, eggetarian or nonveg)?",
    "allergens": "Which specific allergens should I exclude? I cannot verify unlisted allergens.",
    "budget": "What whole-rupee spending limit should I use?",
    "minutes": "How many minutes can delivery take?",
    "spice": "Would you prefer mild, medium or spicy food?",
}


class ConstraintQuestion(AgentError):
    def __init__(self, field: str, *others: str):
        self.field = field
        self.fields = tuple(dict.fromkeys((field, *others)))
        super().__init__("CLARIFY", _QUESTIONS[field])


# Do not drop the unknown half of lists such as "without milk and sesame".
_EXCLUDE = (
    r"\b(?:no(?! more than| spice| thanks| thank you)|without|avoid|allergic to|"
    r"allerg(?:y|ies) to|allerg(?:ens|ies)(?=:)|exclude|excluding|free of|free from|"
    r"intolerant to|(?:can't|cannot|can’t) (?:have|eat)|must not contain)\b"
)
_END_LIST = re.compile(
    rf"{_EXCLUDE}|[.;!?]|\b(?:under|below|within|budget|less than|up to|at most|"
    r"please|that|with|in \d+|i am|i'm|and need|veg(?:etarian)?|jain|spicy|mild)\b|₹"
)
_FREE = re.compile(
    r"\b(\w+(?:(?: and | or | & )\w+)*)[ -]"
    r"(?:free(?! of| from)|intolerance|allerg(?:y|ies)(?! to|:))\b"
)


def _exclusions(text: str, resolving: bool) -> list[str]:
    text = re.sub(r"\btree[ _-]+nuts?\b", "tree_nut", text)
    clauses = [m[1] for m in _FREE.finditer(text)]
    for match in re.finditer(_EXCLUDE, text):
        phrase = _END_LIST.split(text[match.end() :], maxsplit=1)[0]
        clauses.append(phrase.strip(" :,"))
    if resolving and not clauses:
        clauses.append(text.rstrip(".!?"))
    if not clauses and re.search(r"\b(?:allergic|allergy|allergies|intolerance)\b", text):
        return [""]
    labels = []
    for clause in clauses:
        tokens = re.split(r"\s*(?:[,/&+]|\band\b|\bor\b)\s*", clause)
        labels.extend([word for word in tokens if word] or [""])
    return labels


_NUMBER = re.compile(
    r"(?P<bound>\b(?:under|below|less than|within|up to|at most|no more than|max(?:imum)?|"
    r"budget(?: of| is)?|limit(?: of| is)?)\b|<=?)?[:=]?\s*"
    r"(?P<currency>₹|\b(?:rs\.?|inr))?\s*(?P<value>-?\d[\d,]*(?:\.\d+)?)"
    r"\s*(?P<unit>minutes?|mins?|hours?|hrs?|rupees?|inr|rs|or less|max|k)?\b"
)


def search_terms(text: str) -> str:
    """Remove already validated restrictions from search terms, preserving dish names."""
    text = _FREE.sub(" ", text)
    for match in reversed(list(re.finditer(_EXCLUDE, text))):
        tail = text[match.end() :]
        stop = _END_LIST.search(tail)
        text = text[: match.start()] + " " + (tail[stop.start() :] if stop else "")
    return _NUMBER.sub(lambda m: " " if m["bound"] or m["unit"] or m["currency"] else m[0], text)


def _numbers(text: str, resolving: str | None, issues: list[str]) -> dict[str, int]:
    values = {}
    text = re.sub(r"\b(?:one|an) hour\b", "1 hour", text)
    if resolving in ("minutes", "budget") and re.fullmatch(r"[\d,]+", text):
        text += " minutes" if resolving == "minutes" else " rupees"
    for match in _NUMBER.finditer(text):
        bound, currency, value, unit = match.groups()
        if not (bound or currency or unit):
            continue
        is_time = (unit or "").startswith(("min", "h"))
        field = "minutes" if is_time else "budget"
        value = value.rstrip(",")
        if not re.fullmatch(r"\d+|\d{1,3}(?:,\d{2})*,\d{3}|\d{1,3}(?:,\d{3})+", value):
            issues.append(field)
            continue
        multiplier = 1000 if unit == "k" else 60 if (unit or "").startswith("h") else 1
        n = int(value.replace(",", "")) * multiplier
        # The commerce API accepts whole rupees. Round strict ceilings down conservatively.
        if bound in ("under", "below", "less than", "<"):
            n -= 1
        if n < int(is_time) or n > (1440 if is_time else 10**9):
            issues.append(field)
            continue
        values[field] = min(n, values.get(field, n))
    return values


def tighten(limits: Limits, message: str, args: Arguments, *, resolving=None) -> set[str]:
    """Apply all understood restrictions. Only the user's text can resolve an ambiguity."""
    text = normalize_limits(" ".join(message.casefold().split()))
    found = set()
    issues = []
    for name, pattern in [
        ("jain", r"\bjain\b"),
        ("veg", r"(?<!non )(?<!non-)\bveg(?:etarian)?\b"),
        ("eggetarian", r"\beggetarian\b"),
        ("nonveg", r"\bnon[ -]?veg(?:etarian)?\b"),
    ]:
        if re.search(pattern, text):
            limits.diet = max(limits.diet, name, key=DIETS.index)
            found.add("diet")
    if re.search(r"\b(?:vegan|halal|kosher)\b", text) or args.diet and args.diet not in DIETS:
        issues.append("diet")
    elif args.diet:
        limits.diet = max(limits.diet, args.diet, key=DIETS.index)

    labels = _exclusions(text, resolving == "allergens")
    if labels:
        found.add("allergens")
    for label in labels + args.allergens:
        try:
            limits.allergens = aliases([*limits.allergens, label])
        except Blocked:
            issues.append("allergens")

    values = _numbers(text, resolving, issues)
    found.update(values)
    for budget in (values.get("budget"), args.budget):
        if budget is not None:
            limits.budget = budget if limits.budget is None else min(limits.budget, budget)
    if "minutes" in values:
        limits.minutes = values["minutes"]
    elif args.minutes:
        limits.minutes = min(limits.minutes or args.minutes, args.minutes)

    heat = {"mild": (1, 2), "medium": (3, 3), "spicy": (4, 5), "milder": (1, 5)}
    text = re.sub(r"\b(?:not(?: too)?|non|slightly|mildly)[ -]spicy\b", "mild", text)
    text = re.sub(r"\bmedium[ -]spicy\b", "medium", text)
    text = re.sub(r"\bless spicy\b", "milder", text)
    preferences = set(re.findall(r"\b(mild|medium|spicy|milder)\b", text))
    if preferences:
        found.add("spice")
    spice = next(iter(preferences), args.spice)
    if len(preferences) > 1 or re.search(r"\bno spice\b", text) or spice and spice not in heat:
        issues.append("spice")
    elif spice:
        limits.min_spice, limits.max_spice = heat[spice]
    if issues:
        raise ConstraintQuestion(*issues)
    return found


def eligible(limits: Limits, item: Item, quantity: int = 1) -> bool:
    try:
        labels = aliases(item.allergens)
    except Blocked:
        return False
    return (
        not set(labels).intersection(limits.allergens)
        and not (item.veg_type == "egg" and "egg" in limits.allergens)
        and {
            "nonveg": item.veg_type in ("veg", "egg", "nonveg"),
            "eggetarian": item.veg_type in ("egg", "veg"),
            "veg": item.veg_type == "veg",
            "jain": item.veg_type == "veg" and item.jain_friendly,
        }.get(limits.diet, False)
        and 1 <= quantity <= 99
        and item.price_paise > 0
        and (limits.budget is None or item.price_paise * quantity <= limits.budget * 100)
        and limits.min_spice <= item.spice_level <= limits.max_spice
        and (
            limits.minutes is None
            or estimate_eta(item.prep_minutes).total_minutes <= limits.minutes
        )
    )


def check_cart(limits: Limits, cart: Result):
    if (
        any(i.quantity is None or not eligible(limits, i, i.quantity) for i in cart.items)
        or limits.budget is not None
        and cart.total_paise > limits.budget * 100
    ):
        raise AgentError(
            "CONSTRAINT", "The cart conflicts with your limits. Please remove the conflicting item."
        )
