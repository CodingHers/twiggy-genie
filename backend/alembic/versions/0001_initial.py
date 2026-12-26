"""Initial schema: users, user_profiles, restaurants, dishes.

Hand-written against the scaffold models in ``twiggy_genie.db.models``
(asyncpg/psycopg PostgreSQL dialect). Cart, order, and confirmation
tables do not exist yet and follow in later migrations.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("is_eval", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "user_profiles",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("diet", sa.String(length=20), nullable=False),
        sa.Column("allergens", postgresql.ARRAY(sa.String()), nullable=False),
        sa.Column("city", sa.String(length=100), nullable=False),
        sa.Column("address_line", sa.String(length=300), nullable=True),
        sa.Column("default_budget_paise", sa.Integer(), nullable=True),
        sa.Column("profile_version", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
    )
    op.create_table(
        "restaurants",
        sa.Column("id", sa.String(length=10), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("city", sa.String(length=100), nullable=False),
        sa.Column("cuisine", sa.String(length=100), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("lat", sa.Float(), nullable=True),
        sa.Column("lng", sa.Float(), nullable=True),
        sa.Column("rating", sa.Numeric(precision=3, scale=2), nullable=True),
        sa.Column("open_hours", sa.Text(), nullable=True),
        sa.Column("is_open", sa.Boolean(), nullable=False),
        sa.Column("price_band", sa.SmallInteger(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_restaurant_city_open", "restaurants", ["city", "is_open"])
    op.create_table(
        "dishes",
        sa.Column("id", sa.String(length=10), nullable=False),
        sa.Column("restaurant_id", sa.String(length=10), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("veg_type", sa.String(length=20), nullable=False),
        sa.Column("jain_friendly", sa.Boolean(), nullable=False),
        sa.Column("spice_level", sa.SmallInteger(), nullable=False),
        sa.Column("allergens", postgresql.ARRAY(sa.String()), nullable=False),
        sa.Column("price_paise", sa.Integer(), nullable=False),
        sa.Column("prep_minutes", sa.Integer(), nullable=False),
        sa.Column("rating", sa.Numeric(precision=3, scale=2), nullable=True),
        sa.ForeignKeyConstraint(["restaurant_id"], ["restaurants.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("id", "restaurant_id"),
        sa.CheckConstraint("spice_level BETWEEN 0 AND 5", name="ck_dish_spice_level"),
        sa.CheckConstraint("price_paise > 0", name="ck_dish_price_positive"),
        sa.CheckConstraint("prep_minutes > 0", name="ck_dish_prep_positive"),
    )
    op.create_index(
        "ix_dish_restaurant_diet_price",
        "dishes",
        ["restaurant_id", "veg_type", "jain_friendly", "price_paise"],
    )


def downgrade() -> None:
    op.drop_index("ix_dish_restaurant_diet_price", table_name="dishes")
    op.drop_table("dishes")
    op.drop_index("ix_restaurant_city_open", table_name="restaurants")
    op.drop_table("restaurants")
    op.drop_table("user_profiles")
    op.drop_table("users")
