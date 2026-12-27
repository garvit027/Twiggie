from decimal import Decimal

import pytest

from app.simulator.eta import estimate_eta


def test_haversine_uses_latitude_and_rounds_only_travel_time_up() -> None:
    # One hundredth of a longitude degree at 60° N is about 556 metres.
    estimate = estimate_eta(
        15,
        restaurant_lat=Decimal("60"),
        restaurant_lng=Decimal("2.00"),
        delivery_lat=60,
        delivery_lng=2.01,
    )
    assert estimate.distance_source == "haversine"
    assert estimate.distance_km == pytest.approx(0.555975, abs=0.000001)
    assert estimate.travel_minutes == 2
    assert estimate.total_minutes == 17


@pytest.mark.parametrize(
    ("lat", "lng", "other_lng", "expected_km"),
    [(0, 0, 0, 0), (0, 180, -180, 0), (90, 12, 42, 0), (0, 0, 180, 20015.087)],
)
def test_haversine_boundary_points(lat, lng, other_lng, expected_km) -> None:
    estimate = estimate_eta(
        10, restaurant_lat=lat, restaurant_lng=lng, delivery_lat=lat, delivery_lng=other_lng
    )
    assert estimate.distance_source == "haversine"
    assert estimate.distance_km == pytest.approx(expected_km)
    if expected_km == 0:
        assert estimate.total_minutes == 10


def test_city_only_and_missing_locations_share_an_explicit_simulated_distance() -> None:
    city_only = estimate_eta(12, restaurant_lat=20, restaurant_lng=80)
    assert city_only == estimate_eta(12, delivery_lat=10, delivery_lng=70)
    assert city_only == estimate_eta(12)
    assert city_only.distance_source == "simulated_fallback"
    assert city_only.distance_km == 4.0
    assert city_only.travel_minutes == 12
    assert city_only.total_minutes == 24


@pytest.mark.parametrize(
    "coordinates",
    [
        {"restaurant_lat": 12},
        {"delivery_lng": 72},
        {"restaurant_lat": Decimal("90.000000000000001"), "restaurant_lng": 0},
        {"delivery_lat": 0, "delivery_lng": -181},
        {"restaurant_lat": float("nan"), "restaurant_lng": 0},
        {"delivery_lat": 0, "delivery_lng": Decimal("Infinity")},
        {"delivery_lat": False, "delivery_lng": 1},
        {"restaurant_lat": 10, "restaurant_lng": "11"},
    ],
)
def test_malformed_location_is_never_treated_as_missing(coordinates) -> None:
    with pytest.raises(ValueError):
        estimate_eta(10, **coordinates)


@pytest.mark.parametrize("invalid", [0, -1, 2.5, True])
def test_prep_time_must_be_positive_whole_minutes(invalid) -> None:
    with pytest.raises(ValueError, match="Preparation time"):
        estimate_eta(invalid)
