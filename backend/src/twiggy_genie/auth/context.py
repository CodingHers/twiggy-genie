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
    # DEC-017 ETA inputs, server-derived only (never client/model supplied):
    # trusted coordinates when present, else the dataset city-centroid proxy
    # populated by the REST/MCP context builders; eta_basis says which.
    user_lat: float | None = None
    user_lng: float | None = None
    eta_basis: str = "travel_unavailable"


def build_context(
    *,
    user_id: uuid.UUID,
    diet: str,
    allergens,
    city: str,
    address_line: str | None,
    default_budget_paise: int | None,
    profile_version: int,
    user_lat: float | None = None,
    user_lng: float | None = None,
    eta_basis: str = "travel_unavailable",
) -> UserContext:
    return UserContext(
        user_id=user_id,
        diet=diet,
        allergens=frozenset(allergens),
        city=city,
        address_line=address_line,
        default_budget_paise=default_budget_paise,
        profile_version=profile_version,
        user_lat=user_lat,
        user_lng=user_lng,
        eta_basis=eta_basis,
    )
