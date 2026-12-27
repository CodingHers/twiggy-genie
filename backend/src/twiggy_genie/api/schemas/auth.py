from typing import Literal

from pydantic import BaseModel, Field, field_validator

from twiggy_genie.catalogue.validation import ALLERGEN_VOCABULARY

Diet = Literal["veg", "jain", "eggetarian", "nonveg"]


def _check_allergens(values: list[str] | None) -> list[str] | None:
    if values is None:
        return None
    unknown = set(values) - ALLERGEN_VOCABULARY
    if unknown:
        raise ValueError(f"unknown allergens {sorted(unknown)}")
    return values


class EvalTokenRequest(BaseModel):
    """Profile from the problem statement; budget is optional (no invented default)."""

    diet: Diet
    allergens: list[str] = Field(default_factory=list)
    city: str = Field(min_length=1)
    budget: int | None = Field(default=None, gt=0)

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
    budget: int | None = Field(default=None, gt=0)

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

    @field_validator("allergens")
    @classmethod
    def _validate_allergens(cls, values: list[str] | None) -> list[str] | None:
        return _check_allergens(values)
