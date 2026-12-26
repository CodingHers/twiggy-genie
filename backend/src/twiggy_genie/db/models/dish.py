from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from twiggy_genie.db.base import Base


class Dish(Base):
    __tablename__ = "dishes"

    id: Mapped[str] = mapped_column(String(10), primary_key=True)

    restaurant_id: Mapped[str] = mapped_column(
        ForeignKey("restaurants.id"),
        nullable=False,
    )

    name: Mapped[str] = mapped_column(Text, nullable=False)

    veg_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    jain_friendly: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
    )

    spice_level: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
    )

    allergens: Mapped[list[str]] = mapped_column(
        ARRAY(String),
        nullable=False,
        default=list,
    )

    price_paise: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    prep_minutes: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    rating: Mapped[float | None] = mapped_column(Numeric(3, 2))

    restaurant = relationship(
        "Restaurant",
        back_populates="dishes",
    )

    __table_args__ = (
        UniqueConstraint("id", "restaurant_id"),
        CheckConstraint(
            "spice_level BETWEEN 0 AND 5",
            name="ck_dish_spice_level",
        ),
        CheckConstraint(
            "price_paise > 0",
            name="ck_dish_price_positive",
        ),
        CheckConstraint(
            "prep_minutes > 0",
            name="ck_dish_prep_positive",
        ),
        Index(
            "ix_dish_restaurant_diet_price",
            "restaurant_id",
            "veg_type",
            "jain_friendly",
            "price_paise",
        ),
    )