"""Distance and delivery time."""
from math import asin, ceil, cos, radians, sin, sqrt

TRAVEL_SPEED_KMH = 20
EARTH_RADIUS_KM = 6371


def distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Straight-line distance over the Earth's surface (the haversine formula)."""
    half_lat = radians(lat2 - lat1) / 2
    half_lng = radians(lng2 - lng1) / 2
    a = sin(half_lat) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(half_lng) ** 2
    return 2 * EARTH_RADIUS_KM * asin(sqrt(a))


def eta_minutes(prep_minutes: int, km: float) -> int:
    """Prep time plus travel time. Rounded up, so we never promise too early."""
    travel_minutes = km / TRAVEL_SPEED_KMH * 60
    return ceil(prep_minutes + travel_minutes)
