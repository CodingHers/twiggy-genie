from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from twiggy_genie.catalogue.validation import ALLERGEN_VOCABULARY

Diet = Literal["veg", "jain", "eggetarian", "nonveg"]

# WU-8: evaluator/user wording variations canonicalize to the known
# vocabulary instead of failing. Truly unknown values are still rejected.
_ALLERGEN_ALIASES = {
    "peanuts": "peanut",
    "eggs": "egg",
    "tree_nuts": "tree_nut",
    "treenut": "tree_nut",
    "tree_nuts_": "tree_nut",
    "soya": "soy",
    "dairies": "dairy",
    "shell_fish": "shellfish",
}
_DIET_ALIASES = {
    "vegetarian": "veg",
    "non_vegetarian": "nonveg",
    "non_veg": "nonveg",
    "nonveg_": "nonveg",
    "eggiterian": "eggetarian",
    "eggiterian_": "eggetarian",
}


def _canonical_allergen(value: str) -> str:
    key = value.strip().lower().replace("-", "_").replace(" ", "_")
    return _ALLERGEN_ALIASES.get(key, key)


def _canonical_diet(value):
    if not isinstance(value, str):
        return value
    key = value.strip().lower().replace("-", "_").replace(" ", "_")
    return _DIET_ALIASES.get(key, key)


def _check_allergens(values: list[str] | None) -> list[str] | None:
    if values is None:
        return None
    canonical: list[str] = []
    unknown: set[str] = set()
    for raw in values:
        if not isinstance(raw, str):
            unknown.add(str(raw))
            continue
        item = _canonical_allergen(raw)
        if item not in ALLERGEN_VOCABULARY:
            unknown.add(item)
        elif item not in canonical:
            canonical.append(item)
    if unknown:
        raise ValueError(f"unknown allergens {sorted(unknown)}")
    return canonical


def _check_budget(value):
    """WU-8: budgets accept int/float/str/Decimal exactly (via Decimal)."""
    if isinstance(value, bool):
        raise ValueError("budget must be a number")
    if isinstance(value, Decimal) and not value.is_finite():
        raise ValueError("budget must be finite")
    if isinstance(value, float) and value != value:  # NaN guard pre-parse
        raise ValueError("budget must be finite")
    return value


class EvalTokenRequest(BaseModel):
    """Profile from the problem statement; budget is optional (no invented default)."""

    diet: Diet
    allergens: list[str] = Field(default_factory=list)
    city: str = Field(min_length=1)
    # WU-8: Decimal accepts 300, 300.5 and "300" exactly; the route still
    # converts through rupees_to_paise (rejects non-whole-paise values).
    budget: Decimal | None = Field(default=None, gt=0)

    @field_validator("diet", mode="before")
    @classmethod
    def _normalize_diet(cls, value):
        return _canonical_diet(value)

    @field_validator("budget", mode="before")
    @classmethod
    def _validate_budget(cls, value):
        return _check_budget(value)

    @field_validator("allergens")
    @classmethod
    def _validate_allergens(cls, values: list[str]) -> list[str]:
        return _check_allergens(values)


class EvalTokenResponse(BaseModel):
    token: str


class ProfileResponse(BaseModel):
    diet: str
    allergens: list[str]
    city: str
    address_line: str | None
    default_budget_paise: int | None
    profile_version: int
    # DEC-019 additive: present on browser-auth responses (signup/login/me).
    email: str | None = None
    csrf_token: str | None = None


def _normalize_email(value: str) -> str:
    email = value.strip().lower()
    local, sep, domain = email.partition("@")
    if not sep or not local or "." not in domain or " " in email:
        raise ValueError("invalid email address")
    return email


class SignupRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=12, max_length=128)
    diet: Diet
    allergens: list[str] = Field(default_factory=list)
    city: str = Field(min_length=1)
    address_line: str | None = Field(default=None, max_length=300)
    budget: Decimal | None = Field(default=None, gt=0)

    @field_validator("diet", mode="before")
    @classmethod
    def _normalize_diet(cls, value):
        return _canonical_diet(value)

    @field_validator("budget", mode="before")
    @classmethod
    def _validate_budget(cls, value):
        return _check_budget(value)

    @field_validator("email")
    @classmethod
    def _validate_email(cls, value: str) -> str:
        return _normalize_email(value)

    @field_validator("allergens")
    @classmethod
    def _validate_signup_allergens(cls, values: list[str]) -> list[str]:
        return _check_allergens(values)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def _validate_login_email(cls, value: str) -> str:
        return _normalize_email(value)


class ProfileUpdateRequest(BaseModel):
    diet: Diet | None = None
    allergens: list[str] | None = None
    city: str | None = Field(default=None, min_length=1)
    address_line: str | None = None
    default_budget_rupees: int | None = Field(default=None, gt=0)

    @field_validator("diet", mode="before")
    @classmethod
    def _normalize_diet(cls, value):
        return _canonical_diet(value)

    @field_validator("allergens")
    @classmethod
    def _validate_allergens(cls, values: list[str] | None) -> list[str] | None:
        return _check_allergens(values)
