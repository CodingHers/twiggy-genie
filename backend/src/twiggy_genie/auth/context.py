import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class UserContext:
    """Immutable, request-scoped identity built fresh per request.

    Constructed only from server-side token+profile state. Identity or
    profile values supplied by a client, model, or tool call must never
    be used to build one.
    """

    user_id: uuid.UUID
    diet: str
    allergens: frozenset[str]
    city: str
    address_line: str | None
    default_budget_paise: int | None
    profile_version: int


def build_context(
    *,
    user_id: uuid.UUID,
    diet: str,
    allergens,
    city: str,
    address_line: str | None,
    default_budget_paise: int | None,
    profile_version: int,
) -> UserContext:
    return UserContext(
        user_id=user_id,
        diet=diet,
        allergens=frozenset(allergens),
        city=city,
        address_line=address_line,
        default_budget_paise=default_budget_paise,
        profile_version=profile_version,
    )
