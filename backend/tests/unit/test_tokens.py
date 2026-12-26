import dataclasses
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from twiggy_genie.auth.context import UserContext
from twiggy_genie.auth.tokens import generate_token, hash_token, is_token_usable
from twiggy_genie.services.profiles import validate_profile_fields


def test_hash_token_is_deterministic_sha256_and_differs_from_raw():
    raw = generate_token()
    digest = hash_token(raw)
    assert digest == hash_token(raw)
    assert len(digest) == 64
    assert digest != raw
    assert raw not in digest


def test_generated_tokens_are_unique():
    assert generate_token() != generate_token()


def test_is_token_usable_expiry_and_revocation():
    now = datetime.now(timezone.utc)
    future = SimpleNamespace(expires_at=now + timedelta(minutes=5), revoked_at=None)
    past = SimpleNamespace(expires_at=now - timedelta(minutes=5), revoked_at=None)
    revoked = SimpleNamespace(expires_at=now + timedelta(minutes=5), revoked_at=now)
    naive_future = SimpleNamespace(
        expires_at=(now + timedelta(minutes=5)).replace(tzinfo=None), revoked_at=None
    )
    assert is_token_usable(future, now=now) is True
    assert is_token_usable(past, now=now) is False
    assert is_token_usable(revoked, now=now) is False
    assert is_token_usable(naive_future, now=now) is True


def test_user_context_is_frozen():
    ctx = UserContext(
        user_id=uuid.uuid4(),
        diet="veg",
        allergens=frozenset({"peanut"}),
        city="Bengaluru",
        address_line=None,
        default_budget_paise=50000,
        profile_version=1,
    )
    with pytest.raises(dataclasses.FrozenInstanceError):
        ctx.diet = "nonveg"


def test_validate_profile_fields_accepts_eggetarian():
    validate_profile_fields(diet="eggetarian", allergens=["peanut"], city="Pune",
                            default_budget_rupees=500)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"diet": "vegan"},
        {"allergens": ["peanut", "mystery"]},
        {"city": "  "},
        {"default_budget_rupees": 0},
        {"default_budget_rupees": -5},
    ],
)
def test_validate_profile_fields_rejects_bad_values(kwargs):
    with pytest.raises(ValueError):
        validate_profile_fields(**kwargs)
