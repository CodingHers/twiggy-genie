import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    func,
)
from sqlalchemy.dialects.postgresql import UUID, ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from twiggy_genie.db.base import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    is_eval: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )

    # DEC-019 (WU-3): human accounts only; eval users stay NULL.
    # Stored normalised (strip + lower) by the signup service.
    email: Mapped[str | None] = mapped_column(
        String(320), nullable=True, unique=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    profile: Mapped["UserProfile"] = relationship(
        back_populates="user",
        uselist=False,
    )


class UserProfile(Base):
    __tablename__ = "user_profiles"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )

    diet: Mapped[str] = mapped_column(String(20), nullable=False)

    allergens: Mapped[list[str]] = mapped_column(
        ARRAY(String),
        default=list,
        nullable=False,
    )

    city: Mapped[str] = mapped_column(String(100), nullable=False)

    address_line: Mapped[str | None] = mapped_column(
        String(300),
        nullable=True,
    )

    default_budget_paise: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    profile_version: Mapped[int] = mapped_column(
        Integer,
        default=1,
        nullable=False,
    )

    user: Mapped["User"] = relationship(back_populates="profile")