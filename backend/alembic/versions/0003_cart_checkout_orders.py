"""Cart, checkout confirmation/approval, and orders (Phase 4A, DEC-009).

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UUID = postgresql.UUID(as_uuid=True)
_TS = sa.DateTime(timezone=True)
_STATUS = (
    "status IN ('PLACED','ACCEPTED','PREPARING','OUT_FOR_DELIVERY',"
    "'DELIVERED','CANCELLED')"
)


def upgrade() -> None:
    op.create_table(
        "carts",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("user_id", _UUID, nullable=False),
        sa.Column("restaurant_id", sa.String(length=10), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_at", _TS, server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", _TS, server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["restaurant_id"], ["restaurants.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id"),
    )
    op.create_table(
        "cart_items",
        sa.Column("cart_id", _UUID, nullable=False),
        sa.Column("dish_id", sa.String(length=10), nullable=False),
        sa.Column("restaurant_id", sa.String(length=10), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("created_at", _TS, server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", _TS, server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("quantity BETWEEN 1 AND 50", name="ck_cart_item_quantity"),
        sa.ForeignKeyConstraint(["cart_id"], ["carts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["dish_id"], ["dishes.id"]),
        sa.ForeignKeyConstraint(["restaurant_id"], ["restaurants.id"]),
        sa.PrimaryKeyConstraint("cart_id", "dish_id"),
    )
    op.create_index("ix_cart_items_restaurant_id", "cart_items", ["restaurant_id"])

    op.create_table(
        "order_confirmations",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("user_id", _UUID, nullable=False),
        sa.Column("cart_id", _UUID, nullable=False),
        sa.Column("restaurant_id", sa.String(length=10), nullable=False),
        sa.Column("cart_version", sa.Integer(), nullable=False),
        sa.Column("profile_version", sa.Integer(), nullable=False),
        sa.Column("snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("total_paise", sa.Integer(), nullable=False),
        sa.Column("fee_paise", sa.Integer(), nullable=False),
        sa.Column("tax_paise", sa.Integer(), nullable=False),
        sa.Column("address_line", sa.String(length=300), nullable=True),
        sa.Column("expires_at", _TS, nullable=False),
        sa.Column("consumed_at", _TS, nullable=True),
        sa.Column("invalidated_at", _TS, nullable=True),
        sa.Column("created_at", _TS, server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("total_paise >= 0", name="ck_confirmation_total_nonneg"),
        sa.ForeignKeyConstraint(["cart_id"], ["carts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["restaurant_id"], ["restaurants.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_confirmation_user_expires",
        "order_confirmations",
        ["user_id", "expires_at"],
    )
    op.create_table(
        "order_approvals",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("confirmation_id", sa.String(length=64), nullable=False),
        sa.Column("user_id", _UUID, nullable=False),
        sa.Column("approved_at", _TS, server_default=sa.func.now(), nullable=False),
        sa.Column("expires_at", _TS, nullable=False),
        sa.Column("consumed_at", _TS, nullable=True),
        sa.Column("high_value_ack_at", _TS, nullable=True),
        sa.ForeignKeyConstraint(
            ["confirmation_id"], ["order_confirmations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "uq_approval_live_per_confirmation",
        "order_approvals",
        ["confirmation_id"],
        unique=True,
        postgresql_where=sa.text("consumed_at IS NULL"),
    )
    op.create_index("ix_approval_user_id", "order_approvals", ["user_id"])

    op.create_table(
        "orders",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("user_id", _UUID, nullable=False),
        sa.Column("confirmation_id", sa.String(length=64), nullable=False),
        sa.Column("approval_id", _UUID, nullable=False),
        sa.Column("restaurant_id", sa.String(length=10), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("total_paise", sa.Integer(), nullable=False),
        sa.Column("fee_paise", sa.Integer(), nullable=False),
        sa.Column("tax_paise", sa.Integer(), nullable=False),
        sa.Column("address_line", sa.String(length=300), nullable=True),
        sa.Column("next_transition_at", _TS, nullable=True),
        sa.Column("created_at", _TS, server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", _TS, server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(_STATUS, name="ck_order_status"),
        sa.CheckConstraint("total_paise >= 0", name="ck_order_total_nonneg"),
        sa.ForeignKeyConstraint(["approval_id"], ["order_approvals.id"]),
        sa.ForeignKeyConstraint(
            ["confirmation_id"], ["order_confirmations.id"]
        ),
        sa.ForeignKeyConstraint(["restaurant_id"], ["restaurants.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("approval_id"),
        sa.UniqueConstraint("confirmation_id"),
    )
    op.create_index(
        "ix_order_status_next_transition",
        "orders",
        ["status", "next_transition_at"],
    )
    op.create_index("ix_order_user_created", "orders", ["user_id", "created_at"])

    op.create_table(
        "order_items",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("order_id", _UUID, nullable=False),
        sa.Column("dish_id", sa.String(length=10), nullable=False),
        sa.Column("restaurant_id", sa.String(length=10), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("unit_price_paise", sa.Integer(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("line_total_paise", sa.Integer(), nullable=False),
        sa.CheckConstraint("quantity >= 1", name="ck_order_item_quantity"),
        sa.CheckConstraint(
            "unit_price_paise >= 0", name="ck_order_item_price_nonneg"
        ),
        sa.CheckConstraint(
            "line_total_paise >= 0", name="ck_order_item_line_nonneg"
        ),
        sa.ForeignKeyConstraint(["dish_id"], ["dishes.id"]),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["restaurant_id"], ["restaurants.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("order_id", "dish_id", name="uq_order_item_dish"),
    )
    op.create_table(
        "order_status_history",
        sa.Column("id", _UUID, nullable=False),
        sa.Column("order_id", _UUID, nullable=False),
        sa.Column("from_status", sa.String(length=20), nullable=True),
        sa.Column("to_status", sa.String(length=20), nullable=False),
        sa.Column("reason", sa.String(length=300), nullable=True),
        sa.Column("created_at", _TS, server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            _STATUS.replace("status", "to_status", 1), name="ck_history_to_status"
        ),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_history_order_created",
        "order_status_history",
        ["order_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_history_order_created", table_name="order_status_history")
    op.drop_table("order_status_history")
    op.drop_table("order_items")
    op.drop_index("ix_order_user_created", table_name="orders")
    op.drop_index("ix_order_status_next_transition", table_name="orders")
    op.drop_table("orders")
    op.drop_index("ix_approval_user_id", table_name="order_approvals")
    op.drop_index("uq_approval_live_per_confirmation", table_name="order_approvals")
    op.drop_table("order_approvals")
    op.drop_index("ix_confirmation_user_expires", table_name="order_confirmations")
    op.drop_table("order_confirmations")
    op.drop_index("ix_cart_items_restaurant_id", table_name="cart_items")
    op.drop_table("cart_items")
    op.drop_table("carts")
