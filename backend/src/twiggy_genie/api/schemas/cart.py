"""UI cart REST schemas (DEC-020). Mirrors the MCP cart output fields."""

from pydantic import BaseModel, Field


class CartLineOut(BaseModel):
    dish_id: str
    name: str
    restaurant_id: str
    unit_price_paise: int
    quantity: int
    line_total_paise: int
    prep_minutes: int


class CartResponse(BaseModel):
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


class CartItemSetRequest(BaseModel):
    dish_id: str = Field(min_length=1)
    quantity: int = Field(ge=0, le=50)
