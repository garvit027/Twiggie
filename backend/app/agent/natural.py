"""Bounded read-only catalogue queries and filters derived from a user's words."""

import re
from dataclasses import dataclass

from app.agent.cart import NUMBERS
from app.agent.constraints import search_terms
from app.agent.hinglish import normalize_limits
from app.agent.provider import AgentError
from app.schemas.commerce import Item
from app.services.preferences import MEALS

# Course and meal tags are absent. These hints describe names only, never ingredients,
# nutrition, allergens or dietary suitability. Keep MCP and conversation filtering first.
_DESSERT = re.compile(
    r"\b(?:brownie|cake|custard|chikki|ice cream|jamun|kheer|kulfi|lad[du]+|mithai|"
    r"pastry|pudding|rasmalai|rasgulla|halwa|jalebi|mousse|sorbet|cheesecake)\b",
    re.I,
)
_LIGHT = re.compile(r"\b(?:salad|soup|idli|khichdi|sprouts|upma|poha|fruit)\b", re.I)
_FILLERS = set(
    "i am you we they the my a an us me some any something anything nice good best tasty "
    "find can could would like please want need get order bring suggest recommend show give "
    "have having make to for of in by and with that arrives arrive delivery delivered "
    "whatever dishes dish food cuisine meal meals options option portions portion plates plate "
    "people person persons servings serving bhai mujhe kuch chahiye dikhao khana".split()
)
_MODIFIERS = set(
    "vegetarian veg jain eggetarian nonveg non-veg non-vegetarian mild spicy medium milder "
    "light breakfast lunch dinner dessert desserts sweets".split()
)
_QUANTITY = re.compile(r"(?<!\S)(-?\d+(?:\.\d+)?|zero|" + "|".join(NUMBERS) + r")\b")


@dataclass(frozen=True)
class Search:
    terms: str
    restaurant: str
    quantity: int
    dessert: bool
    light: bool
    meal: str
    shops: bool

    @property
    def query(self) -> str:
        return self.restaurant or self.terms

    def matches(self, item: Item) -> bool:
        if self.restaurant and self.restaurant != (item.restaurant_name or "").casefold():
            return False
        if self.dessert and not _DESSERT.search(item.name):
            return False
        if self.shops and self.terms in (item.restaurant_name or "").casefold():
            return True
        return self.terms in item.name.casefold() or self.terms in (item.cuisine or "").casefold()

    def rank(self, item: Item) -> tuple[bool, bool, bool]:
        """Stable sort preserves the server's ranking among equally relevant candidates."""
        return (
            self.light and not _LIGHT.search(item.name),
            self.light and bool(re.search(r"\b(?:combo|large)\b", item.name, re.I)),
            bool(self.meal) and not re.search(MEALS[self.meal], item.name, re.I),
        )


def parse_search(message: str) -> Search | None:
    """Only called after tightening limits. No text or catalogue result can authorize a write."""
    text = normalize_limits(" ".join(message.casefold().split()))
    if len(text) > 500:
        return None
    text = re.sub(r"\b(?:one|an) hour\b", "1 hour", text)
    text = re.sub(r"\bnon veg(?:etarian)?\b", "nonveg", text)
    words = search_terms(text)
    if re.search(
        r"\b(?:cancel|track|delete|replace|remove|checkout|cart|confirm|maybe|instead|or)\b",
        words,
    ):
        return None
    head, separator, tail = words.partition(" from ")
    restaurant = re.split(r"[,;!?]", tail, maxsplit=1)[0].strip(" .")
    if separator and not restaurant:
        return None
    head = re.sub(r"\bfor (?:the )?(?:office|team|party|guests|meeting|family)\b", "", head)
    counts = _QUANTITY.findall(head)
    if len(counts) > 1:
        return None
    count = counts[0] if counts else "1"
    if count in NUMBERS:
        quantity = NUMBERS.index(count) + 1
    else:
        quantity = int(count) if count.isdecimal() else 0
    if not 1 <= quantity <= 99:
        raise AgentError("QUANTITY", "Choose 1 to 99 units of one dish.")
    tokens = re.findall(r"[\w'-]+", _QUANTITY.sub(" ", head))
    shops = "restaurants" in tokens
    excluded = _FILLERS | _MODIFIERS | {"restaurants"}
    keywords = [s for s in tokens if s not in excluded]
    if keywords and len(keywords[-1]) > 3 and not keywords[-1].endswith(("ss", "us")):
        keywords[-1] = keywords[-1].removesuffix("s")
    terms = " ".join(keywords)
    if max(len(terms), len(restaurant)) > 100:
        return None
    if not (terms or restaurant or shops or _MODIFIERS.intersection(tokens) or words != text):
        return None
    return Search(
        terms=terms,
        restaurant=restaurant,
        quantity=quantity,
        dessert=bool({"dessert", "desserts", "sweets"}.intersection(tokens)),
        light="light" in tokens,
        meal=next((t for t in tokens if t in MEALS), ""),
        shops=shops,
    )


def refine_search(message: str, proposed: str) -> Search | None:
    """Keep restrictions and portion counts out of a proposed dish-name substring."""
    search = parse_search(message)
    if not search:
        return None
    # Preserve a focused model query for conversational wording outside the parser's
    # vocabulary, e.g. “I'm craving dosa”. Never discard a named venue or portions.
    query = proposed.casefold().strip()
    if (
        query
        and query in message.casefold()
        and search.terms not in query
        and not search.restaurant
        and search.quantity == 1
        and not search.dessert
    ):
        return None
    return search
