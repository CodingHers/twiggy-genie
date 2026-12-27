"""Pure deterministic commerce rules (no DB, no I/O).

These functions are the single implementation of the guardrails later
enforced by shared services at recommendation, add-to-cart, preview,
and placement time. Unknown diet/veg values are treated conservatively
(never allowed).
"""

import math
from dataclasses import dataclass

# DEC-006 working assumption: no fees or taxes are invented in the MVP.
FEE_PAISE = 0
TAX_PAISE = 0
# Problem statement M5: ask again above Rs 2,000.
HIGH_VALUE_THRESHOLD_PAISE = 200_000
# DEC-009 working assumption for travel ETA when coordinates exist.
ASSUMED_TRAVEL_SPEED_KMH = 25.0


def diet_allows(diet: str, veg_type: str, jain_friendly: bool) -> bool:
    """DEC-002 matrix. Unknown values are never allowed."""
    if diet == "veg":
        return veg_type == "veg"
    if diet == "jain":
        return veg_type == "veg" and jain_friendly is True
    if diet == "eggetarian":
        return veg_type in ("veg", "egg")
    if diet == "nonveg":
        return veg_type in ("veg", "egg", "nonveg")
    return False


def allergen_conflict(profile_allergens, dish_allergens) -> bool:
    """True if any declared dish allergen is in the user's profile.

    An empty dish allergen list means none declared -- it is not treated
    as proof of safety anywhere else (callers must not claim otherwise).
    """
    return bool(set(profile_allergens or ()) & set(dish_allergens or ()))


def is_orderable(is_open: bool) -> bool:
    """Only the structured is_open flag decides availability (DEC-003)."""
    return is_open is True


@dataclass(frozen=True)
class Totals:
    subtotal_paise: int
    fee_paise: int = FEE_PAISE
    tax_paise: int = TAX_PAISE

    @property
    def total_paise(self) -> int:
        return self.subtotal_paise + self.fee_paise + self.tax_paise


def compute_totals(lines) -> Totals:
    """lines: iterable of (unit_price_paise, quantity), integer paise only."""
    subtotal = 0
    for unit_price_paise, quantity in lines:
        if isinstance(unit_price_paise, bool) or not isinstance(unit_price_paise, int):
            raise ValueError("unit_price_paise must be int paise")
        if isinstance(quantity, bool) or not isinstance(quantity, int):
            raise ValueError("quantity must be int")
        if unit_price_paise < 0:
            raise ValueError("unit_price_paise must be >= 0")
        if quantity < 1:
            raise ValueError("quantity must be >= 1")
        subtotal += unit_price_paise * quantity
    return Totals(subtotal_paise=subtotal)


def is_high_value(total_paise: int) -> bool:
    return total_paise > HIGH_VALUE_THRESHOLD_PAISE


def within_budget(total_paise: int, max_total_paise: int | None) -> bool:
    """Explicit user maximum (None = no explicit maximum supplied)."""
    return max_total_paise is None or total_paise <= max_total_paise


def effective_max_total_paise(
    explicit_max_paise: int | None, profile_budget_paise: int | None
) -> int | None:
    """DEC-017 hard cap: the stricter of an explicit per-order maximum and
    the profile budget. ``None`` only when neither is set (no cap)."""
    caps = [c for c in (explicit_max_paise, profile_budget_paise) if c is not None]
    return min(caps) if caps else None


@dataclass(frozen=True)
class EtaEstimate:
    prep_minutes: int
    travel_minutes: int | None
    eta_minutes: int
    travel_unavailable: bool
    # DEC-017: where the travel leg came from -- "user_coordinates" (trusted
    # personal coordinates), "city_centroid_proxy" (dataset city median), or
    # "travel_unavailable" (prep-only). Default keeps old constructions valid.
    basis: str = "user_coordinates"


def _validate_coordinates(lat, lng, label: str) -> None:
    if not (-90 <= lat <= 90):
        raise ValueError(f"{label} lat out of range: {lat!r}")
    if not (-180 <= lng <= 180):
        raise ValueError(f"{label} lng out of range: {lng!r}")


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    radius_km = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)
    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    return 2 * radius_km * math.asin(math.sqrt(a))


def estimate_eta(
    prep_minutes: int,
    restaurant_lat: float | None,
    restaurant_lng: float | None,
    user_lat: float | None,
    user_lng: float | None,
    *,
    basis: str = "user_coordinates",
) -> EtaEstimate:
    """DEC-003/DEC-017: travel only when coordinates exist, otherwise prep-only.

    The prep-only figure is still an estimate; callers must surface
    ``travel_unavailable`` instead of presenting a precise-looking ETA.
    ``basis`` labels the travel source for the caller (see EtaEstimate).
    """
    if isinstance(prep_minutes, bool) or not isinstance(prep_minutes, int) or prep_minutes <= 0:
        raise ValueError("prep_minutes must be a positive int")
    coords = (restaurant_lat, restaurant_lng, user_lat, user_lng)
    if any(c is None for c in coords):
        return EtaEstimate(
            prep_minutes=prep_minutes,
            travel_minutes=None,
            eta_minutes=prep_minutes,
            travel_unavailable=True,
            basis="travel_unavailable",
        )
    _validate_coordinates(restaurant_lat, restaurant_lng, "restaurant")
    _validate_coordinates(user_lat, user_lng, "user")
    distance_km = _haversine_km(restaurant_lat, restaurant_lng, user_lat, user_lng)
    travel_minutes = math.ceil(distance_km / ASSUMED_TRAVEL_SPEED_KMH * 60)
    return EtaEstimate(
        prep_minutes=prep_minutes,
        travel_minutes=travel_minutes,
        eta_minutes=prep_minutes + travel_minutes,
        travel_unavailable=False,
        basis=basis,
    )
