"""Typed MCP tool output models (DEC-014 documented contract)."""

from datetime import datetime

from pydantic import BaseModel


class RestaurantOut(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    description: str
    lat: float | None
    lng: float | None
    rating: float | None
    open_hours: str | None
    is_open: bool
    price_band: int | None
    # DEC-017: estimated ETA from this restaurant (median prep + travel).
    eta_minutes: int | None = None
    travel_minutes: int | None = None
    eta_basis: str = "travel_unavailable"


class DishOut(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price_paise: int
    # DEC-017 additive: dataset price in rupees (source prices are integer
    # rupees stored as paise) plus profile-relative safety flags so the
    # model never has to interpret allergen/diet tags itself.
    price: float
    diet_ok: bool
    allergen_conflict: bool
    prep_minutes: int
    rating: float | None


class CartLineOut(BaseModel):
    dish_id: str
    name: str
    restaurant_id: str
    unit_price_paise: int
    quantity: int
    line_total_paise: int
    prep_minutes: int


class CartOut(BaseModel):
    cart_id: str | None
    restaurant_id: str | None
    items: list[CartLineOut]
    subtotal_paise: int
    fee_paise: int
    tax_paise: int
    total_paise: int
    cart_version: int
    eta_minutes: int | None
    travel_unavailable: bool
    eta_basis: str = "travel_unavailable"


class PreviewItemOut(BaseModel):
    dish_id: str
    name: str
    unit_price_paise: int
    quantity: int
    line_total_paise: int


class PreviewOut(BaseModel):
    confirmation_id: str
    expires_at: datetime
    restaurant_id: str
    items: list[PreviewItemOut]
    subtotal_paise: int
    fee_paise: int
    tax_paise: int
    total_paise: int
    high_value: bool
    cart_version: int
    profile_version: int
    eta_minutes: int
    travel_unavailable: bool
    eta_basis: str = "travel_unavailable"


class OrderOut(BaseModel):
    id: str
    status: str
    restaurant_id: str
    total_paise: int
    fee_paise: int
    tax_paise: int
    created_at: datetime


class HistoryEntryOut(BaseModel):
    from_status: str | None
    to_status: str
    reason: str | None
    created_at: datetime


class TrackOrderOut(BaseModel):
    order: OrderOut
    history: list[HistoryEntryOut]
