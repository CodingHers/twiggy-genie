"""UI order REST schemas (DEC-020)."""

from datetime import datetime

from pydantic import BaseModel


class OrderOut(BaseModel):
    id: str
    status: str
    restaurant_id: str
    total_paise: int
    fee_paise: int
    tax_paise: int
    created_at: datetime


class OrderItemOut(BaseModel):
    dish_id: str
    name: str
    unit_price_paise: int
    quantity: int
    line_total_paise: int


class HistoryEntryOut(BaseModel):
    from_status: str | None
    to_status: str
    reason: str | None
    created_at: datetime


class OrderDetailResponse(BaseModel):
    order: OrderOut
    items: list[OrderItemOut]
    history: list[HistoryEntryOut]
