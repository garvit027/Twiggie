"""Deterministic delivery estimates. Distances, speed and travel times are simulated."""

import math
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

EARTH_RADIUS_KM = 6_371.0
SIMULATED_SPEED_KMH = 20
SIMULATED_FALLBACK_KM = 4.0

type Coordinate = Decimal | float | int | None


@dataclass(frozen=True, slots=True)
class DeliveryEstimate:
    prep_minutes: int
    distance_km: float
    distance_source: Literal["haversine", "simulated_fallback"]

    @property
    def travel_minutes(self) -> int:
        return math.ceil(self.distance_km * 60 / SIMULATED_SPEED_KMH)

    @property
    def total_minutes(self) -> int:
        return self.prep_minutes + self.travel_minutes


def _point(lat: Coordinate, lng: Coordinate) -> tuple[float, float] | None:
    if lat is None and lng is None:
        return None
    if lat is None or lng is None:
        raise ValueError("Latitude and longitude must be supplied together")
    for value, limit in ((lat, 90), (lng, 180)):
        if (
            isinstance(value, bool)
            or not isinstance(value, int | float | Decimal)
            or (isinstance(value, Decimal) and not value.is_finite())
            or not -limit <= value <= limit
        ):
            raise ValueError(f"Expected a finite coordinate between {-limit} and {limit}")
    return float(lat), float(lng)


def _haversine_km(origin: tuple[float, float], destination: tuple[float, float]) -> float:
    lat1, lng1 = origin
    lat2, lng2 = destination
    if lat1 == lat2 and abs(lat1) == 90:
        return 0.0  # All longitudes meet at a pole.
    delta_lat = math.radians(lat2 - lat1)
    delta_lng = math.radians(math.remainder(lng2 - lng1, 360))
    a = math.sin(delta_lat / 2) ** 2 + (
        math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(delta_lng / 2) ** 2
    )
    # Floating-point rounding can push the value just above 1 at antipodal points.
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(min(a, 1.0)))


def estimate_eta(
    prep_minutes: int,
    *,
    restaurant_lat: Coordinate = None,
    restaurant_lng: Coordinate = None,
    delivery_lat: Coordinate = None,
    delivery_lng: Coordinate = None,
) -> DeliveryEstimate:
    """Add preparation to travel at 20 km/h, rounding travel up to whole minutes.

    City-only profiles and other missing endpoints use a simulated 4 km trip.
    Both coordinate pairs are validated even when the other endpoint is absent.
    """
    if type(prep_minutes) is not int or prep_minutes <= 0:
        raise ValueError("Preparation time must be a positive whole number of minutes")
    origin = _point(restaurant_lat, restaurant_lng)
    destination = _point(delivery_lat, delivery_lng)
    if origin is None or destination is None:
        return DeliveryEstimate(prep_minutes, SIMULATED_FALLBACK_KM, "simulated_fallback")
    return DeliveryEstimate(prep_minutes, _haversine_km(origin, destination), "haversine")
