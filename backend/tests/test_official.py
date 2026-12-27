"""Optional private-data check. The regular suite also works with no competition files."""

import json
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import ROOT
from app.ingestion.loader import import_catalogue
from app.models.catalog import Dish, DishAllergen, Restaurant, RestaurantHours

BUNDLE = ROOT / "data" / "twiggy_genie_v1"


@pytest.mark.integration
@pytest.mark.skipif(not BUNDLE.is_dir(), reason="Private competition files not staged")
def test_official_round_trip(db: Session) -> None:
    """Check both formats and compare the stored rows to the original, not the parser."""
    intents = (BUNDLE / "intents.json").read_bytes()
    for fmt in ("csv", "json"):
        report = import_catalogue(db, BUNDLE, source="official", file_format=fmt)
        assert not report.errors
        assert report.intents_verified == 40
        if fmt == "json":
            assert report.restaurants.skipped == 120
            assert report.dishes.skipped == 3000
    assert (BUNDLE / "intents.json").read_bytes() == intents

    restaurants = json.loads((BUNDLE / "restaurants.json").read_bytes(), parse_float=Decimal)
    dishes = json.loads((BUNDLE / "dishes.json").read_bytes(), parse_float=Decimal)
    stored = {
        r.id: (r, h)
        for r, h in db.execute(
            select(Restaurant, RestaurantHours)
            .join(RestaurantHours)
            .where(Restaurant.source == "official")
        )
    }
    assert len(stored) == len(restaurants) == 120
    for raw in restaurants:
        restaurant, hours = stored[raw["id"]]
        assert f"{hours.opens_at:%H:%M}-{hours.closes_at:%H:%M}" == raw.pop("open_hours")
        for key, expected in raw.items():
            if getattr(restaurant, key) != expected:
                pytest.fail(f"Restaurant {restaurant.id} mismatch in {key}")

    stored_dishes = {
        d.id: d for d in db.scalars(select(Dish).where(Dish.restaurant_id.in_(stored)))
    }
    assert len(stored_dishes) == len(dishes) == 3000
    labels = set(
        db.execute(
            select(DishAllergen.dish_id, DishAllergen.allergen_name).where(
                DishAllergen.dish_id.in_(stored_dishes)
            )
        )
    )
    assert labels == {(d["id"], label) for d in dishes for label in d["allergens"]}
    for raw in dishes:
        dish = stored_dishes[raw["id"]]
        assert dish.price_paise == raw.pop("price") * 100
        raw.pop("allergens")
        for key, expected in raw.items():
            if getattr(dish, key) != expected:
                pytest.fail(f"Dish {dish.id} mismatch in {key}")
