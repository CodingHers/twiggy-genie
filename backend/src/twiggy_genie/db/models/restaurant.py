from sqlalchemy import (
    Boolean,
    Index,
    Numeric,
    SmallInteger,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from twiggy_genie.db.base import Base


class Restaurant(Base):
    __tablename__ = "restaurants"

    id: Mapped[str] = mapped_column(String(10), primary_key=True)

    name: Mapped[str] = mapped_column(Text, nullable=False)
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    cuisine: Mapped[str] = mapped_column(String(100), nullable=False)

    description: Mapped[str] = mapped_column(Text, nullable=False)

    lat: Mapped[float | None]
    lng: Mapped[float | None]

    rating: Mapped[float | None] = mapped_column(Numeric(3, 2))

    open_hours: Mapped[str | None] = mapped_column(Text)

    is_open: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
    )

    price_band: Mapped[int | None] = mapped_column(SmallInteger)

    dishes = relationship("Dish", back_populates="restaurant")

    __table_args__ = (
        Index("ix_restaurant_city_open", "city", "is_open"),
    )