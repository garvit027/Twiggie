from app.ingestion.records import _ALLERGENS, _canonical
from app.schemas.commerce import Failure, Result


class Blocked(Exception):
    def __init__(
        self, code, reason, dish_id=None, action="Review the cart and request a new preview."
    ):
        self.details = dict(code=code, reason=reason, dish_id=dish_id, action=action)

    def result(self, operation):
        return Result(ok=False, error=Failure(operation=operation, **self.details))


def aliases(values):
    try:
        return sorted({_canonical(value, _ALLERGENS) for value in values})
    except ValueError:
        raise Blocked(
            "UNKNOWN_ALLERGEN",
            "Unknown allergen label.",
            action="Clarify the allergen before continuing.",
        ) from None


class Policy:
    def __init__(self, profile, excluded):
        self.profile = profile
        self.excluded = aliases(excluded)

    def owner(self, row):
        if row is None or row.user_id != self.profile.user_id:
            raise Blocked("NOT_FOUND", "This resource is unavailable to you.")

    def restaurant(self, r):
        if not r or not r.is_open:
            raise Blocked("CLOSED", "Restaurant unavailable.", action="Select an open restaurant.")
        if r.city != self.profile.city:
            raise Blocked("CITY", "Restaurant outside your city.")

    def dish(self, d, labels, quantity=1):
        if not d.available:
            raise Blocked("UNAVAILABLE", "Dish unavailable.", d.id)
        if type(quantity) is not int or not 1 <= quantity <= 99:
            raise Blocked("QUANTITY", "Choose 1 to 99 units.", d.id)
        if d.price_paise <= 0:
            raise Blocked("PRICE", "Invalid catalogue price.", d.id)
        if d.allergen_count != len(labels):
            raise Blocked("UNKNOWN_ALLERGEN", "Incomplete allergen declaration.", d.id)
        # The egg category is positive catalogue evidence even when the list omits it.
        if set(aliases(labels)).intersection(self.excluded) or (
            d.veg_type == "egg" and "egg" in self.excluded
        ):
            raise Blocked("ALLERGEN", "Excluded allergen present.", d.id)
        compatible = {
            "veg": d.veg_type == "veg",
            "jain": d.veg_type == "veg" and d.jain_friendly,
            "eggetarian": d.veg_type in ("veg", "egg"),
            "nonveg": d.veg_type in ("veg", "egg", "nonveg"),
        }
        if not compatible.get(self.profile.diet, False):
            raise Blocked("DIET", "Dish conflicts with your diet.", d.id)

    def limit(self, cart, requested=None):
        caps = [self.profile.budget_paise, cart.budget_paise]
        if requested is not None:
            caps.append(requested * 100)
        return min((c for c in caps if c is not None), default=None)

    def budget(self, total, limit):
        if limit is not None and total > limit:
            raise Blocked(
                "BUDGET",
                "Total exceeds the authorized budget.",
                action="Remove items or choose a cheaper dish.",
            )
