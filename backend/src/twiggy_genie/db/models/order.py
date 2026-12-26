import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from twiggy_genie.db.base import Base

ORDER_STATUSES = (
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
    "CANCELLED",
)
_STATUS_SQL = (
    "status IN ('PLACED','ACCEPTED','PREPARING','OUT_FOR_DELIVERY',"
    "'DELIVERED','CANCELLED')"
)


class Order(Base):
    """Placed order with immutable money/address snapshots."""

    __tablename__ = "orders"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    confirmation_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("order_confirmations.id"),
        nullable=False,
        unique=True,
    )
    approval_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("order_approvals.id"),
        nullable=False,
        unique=True,
    )
    restaurant_id: Mapped[str] = mapped_column(
        String(10), ForeignKey("restaurants.id"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="PLACED"
    )
    total_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    fee_paise: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tax_paise: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    address_line: Mapped[str | None] = mapped_column(String(300), nullable=True)
    next_transition_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    items: Mapped[list["OrderItem"]] = relationship(
        back_populates="order", cascade="all, delete-orphan"
    )
    history: Mapped[list["OrderStatusHistory"]] = relationship(
        back_populates="order", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint(_STATUS_SQL, name="ck_order_status"),
        CheckConstraint("total_paise >= 0", name="ck_order_total_nonneg"),
        Index("ix_order_status_next_transition", "status", "next_transition_at"),
        Index("ix_order_user_created", "user_id", "created_at"),
    )


class OrderItem(Base):
    """Historical snapshot line: name/price frozen at placement time."""

    __tablename__ = "order_items"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=False,
    )
    dish_id: Mapped[str] = mapped_column(
        String(10), ForeignKey("dishes.id"), nullable=False
    )
    restaurant_id: Mapped[str] = mapped_column(
        String(10), ForeignKey("restaurants.id"), nullable=False
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    unit_price_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    line_total_paise: Mapped[int] = mapped_column(Integer, nullable=False)

    order: Mapped["Order"] = relationship(back_populates="items")

    __table_args__ = (
        UniqueConstraint("order_id", "dish_id", name="uq_order_item_dish"),
        CheckConstraint("quantity >= 1", name="ck_order_item_quantity"),
        CheckConstraint("unit_price_paise >= 0", name="ck_order_item_price_nonneg"),
        CheckConstraint("line_total_paise >= 0", name="ck_order_item_line_nonneg"),
    )


class OrderStatusHistory(Base):
    __tablename__ = "order_status_history"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=False,
    )
    from_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    to_status: Mapped[str] = mapped_column(String(20), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    order: Mapped["Order"] = relationship(back_populates="history")

    __table_args__ = (
        CheckConstraint(_STATUS_SQL.replace("status", "to_status", 1),
                        name="ck_history_to_status"),
        Index("ix_history_order_created", "order_id", "created_at"),
    )
