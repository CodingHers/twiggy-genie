"""Profile read/update service.

Validation here is the authority for direct service callers; API
schemas validate again at the HTTP boundary. Every successful update
increments ``profile_version`` so previews/approvals created under an
older version can be invalidated by later phases.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy_genie.catalogue.validation import ALLERGEN_VOCABULARY, rupees_to_paise
from twiggy_genie.db.models.user import UserProfile

# DEC-002: profile diets incl. eggetarian (problem-statement authority).
DIETS = {"veg", "jain", "eggetarian", "nonveg"}


def validate_profile_fields(
    *,
    diet: str | None = None,
    allergens=None,
    city: str | None = None,
    default_budget_rupees: int | None = None,
) -> None:
    """Pure validation; raises ValueError with a readable message."""
    if diet is not None and diet not in DIETS:
        raise ValueError(f"diet {diet!r} not in {sorted(DIETS)}")
    if allergens is not None:
        unknown = set(allergens) - ALLERGEN_VOCABULARY
        if unknown:
            raise ValueError(f"unknown allergens {sorted(unknown)}")
    if city is not None and (not isinstance(city, str) or not city.strip()):
        raise ValueError("city must be a non-empty string")
    if default_budget_rupees is not None:
        # exact conversion; raises for floats / non-whole paise
        if rupees_to_paise(default_budget_rupees) <= 0:
            raise ValueError("default_budget_rupees must be positive")


async def get_profile(session: AsyncSession, user_id: uuid.UUID) -> UserProfile | None:
    return await session.get(UserProfile, user_id)


async def update_profile(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    diet: str | None = None,
    allergens=None,
    city: str | None = None,
    address_line: str | None = None,
    default_budget_rupees: int | None = None,
) -> UserProfile:
    """Apply a validated update and bump profile_version. Caller commits."""
    validate_profile_fields(
        diet=diet,
        allergens=allergens,
        city=city,
        default_budget_rupees=default_budget_rupees,
    )
    profile = await session.get(UserProfile, user_id)
    if profile is None:
        raise ValueError(f"no profile for user {user_id}")
    if diet is not None:
        profile.diet = diet
    if allergens is not None:
        profile.allergens = list(allergens)
    if city is not None:
        profile.city = city
    if address_line is not None:
        profile.address_line = address_line
    if default_budget_rupees is not None:
        profile.default_budget_paise = rupees_to_paise(default_budget_rupees)
    profile.profile_version += 1
    await session.flush()
    return profile


async def get_profile_for_update(session: AsyncSession, user_id: uuid.UUID):
    """Re-exported for route handlers that need a fresh profile row."""
    result = await session.execute(
        select(UserProfile).where(UserProfile.user_id == user_id)
    )
    return result.scalar_one_or_none()
