"""Recognize bounded Roman Hindi phrases. Never translate a message into consent."""

import re

from app.ingestion.records import _ALLERGENS

_NUMBERS = ("ek", "do", "teen", "chaar", "paanch", "chhe", "saat", "aath", "nau", "das")
_POSITIONS = {"pehla": "first", "dusra": "second", "doosra": "second", "teesra": "third"}
_NEGATIVE = r"(?:(?:bilkul )?(?:bhi )?(?:nahin?|nhi)(?: hon[aei])?(?: chahiye)?|mat daal(?:na|o))"
_LABELS = (
    r"(?!(?:bhai|chahiye|dikhao|andar|tak|veg|spicy|mild|please)\b)\w+"
    r"(?:\s*(?:[,/&+]|\b(?:or|and)\b)\s*\w+)*"
)
_EXCLUSION = re.compile(rf"\b({_LABELS}) (?:{_NEGATIVE}|ke bina|(?:se|ki) allergy(?: hai)?)\b")
_AMOUNT = re.compile(
    r"(?<![\w.])((?:(?:₹|rs\.?|inr) ?)?-?\d[\d,]*(?:\.\d+)?"
    r"(?: ?(?:rupees?|rs|inr|k|minutes?|mins?))?) (ke andar|se kam|tak)\b"
)


def normalize_limits(text: str) -> str:
    """Keep unknown labels intact for the same fail-closed vocabulary check as English."""
    text = re.sub(r"\b(?:moong|mung)ph?ali\b", "peanut", text)
    text = re.sub(r"\band[ae]\b", "egg", text)
    text = re.sub(r"\bdoodh\b", "milk", text)
    text = re.sub(r"\btree[ -]nuts?\b", "tree_nut", text)
    text = re.sub(r"\bshakahari\b", "veg", text)
    text = re.sub(r"\bt(?:ee|i)kh[ai]\b", "spicy", text)
    text = re.sub(r"\b(?:kam spicy|kam mirch|spicy kam)\b", "mild", text)
    text = re.sub(rf"\bspicy {_NEGATIVE}\b", "mild", text)
    text = re.sub(rf"\bnon[ -]?veg {_NEGATIVE}\b", "veg", text)
    text = re.sub(r"\brup(?:aye?|e|aiye)\b", "rupees", text)
    text = re.sub(r"\b(?:aur|ya)\b", "and", text)
    text = re.sub(rf"\bbina ({_LABELS}) ke\b", r"without \1.", text)
    text = re.sub(r"\bbina\b", "without", text)
    text = _EXCLUSION.sub(r"without \1.", text)
    text = re.sub(
        rf"\b({'|'.join(_NUMBERS)}) sau\b",
        lambda m: str((_NUMBERS.index(m[1]) + 1) * 100),
        text,
    )
    return _AMOUNT.sub(lambda m: ("up to " if m[2] == "tak" else "under ") + m[1], text)


_SEARCH_TERMS = frozenset(
    "bhai mujhe kuch kuchh khana chahiye dikhao dikha do batao thoda please koi option options "
    "dish dishes food show find recommend something spicy mild medium veg vegetarian jain nonveg "
    "non-veg eggetarian without no and or under within up to budget rupees rs inr minutes mins "
    "mein me pure only sirf".split()
).union(_ALLERGENS)


def normalize_request(message: str) -> str:
    """Map exact requests onto existing commands. Leave other language for the provider."""
    original = message.strip().casefold().rstrip(".!?")
    text = " ".join(original.split())
    if re.fullmatch(
        r"(?:(?:haa?n?|hanji|haan ji|ji|theek hai|thik hai),? )?"
        r"(?:haa?n?|hanji|haan ji|ji|theek hai|thik hai|shayad|pakka|"
        r"(?:order )?(?:(?:confirm|place) )?kar do)",
        text,
    ):
        return "maybe"
    if text in {"nahi", "nahin", "nhi", "nahi karo", "mat karo", "nahi rehne do"}:
        return "no"
    if text in {"cart dikhao", "bill dikhao", "total kitna hai", "kitne ka hua"}:
        return "view cart"
    if text in {"order preview dikhao", "preview dikhao", "checkout dikhao"}:
        return "preview order"
    if "?" not in message:
        if match := re.fullmatch(r"(?:isko|ise|usko|isse) (\w+) kar do", text):
            quantity = match[1]
            if quantity in _NUMBERS:
                return f"make it {_NUMBERS.index(quantity) + 1}"
            if quantity.isascii() and quantity.isdigit():
                return f"make it {quantity}"
        if match := re.fullmatch(
            r"(pehla|doosra|dusra|teesra|isko|d[0-9]{4})(?: wala)? "
            r"(?:cart (?:me|mein) )?(?:add kar do|daal do)",
            text,
        ):
            target = match[1]
            return "add " + _POSITIONS.get(target, "it" if target == "isko" else target)

    if re.search(
        r"\b(?:chahiye|dikhao|batao|nahin?|nhi|bina|ke andar|se kam|tak|bhai|"
        r"(?:se|ki) allergy|mat daal(?:na|o))\b",
        text,
    ):
        terms = re.findall(r"[\w-]+", normalize_limits(text))
        # Preserve specific food/cuisine requests for the provider.
        if all(t in _SEARCH_TERMS or t.isdecimal() for t in terms):
            return "show dishes"
    if re.search(r"\b(?:mat|nahin?|nhi|shayad)\b", text):
        # Preserve negation in the cart controller's independent check of provider proposals.
        return "not " + original
    return original
