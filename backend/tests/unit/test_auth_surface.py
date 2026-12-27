"""DB-free HTTP surface tests: disabled eval endpoint + 401 handling."""

import pytest
from fastapi.testclient import TestClient

from twiggy_genie.core.config import get_settings
from twiggy_genie.db.session import reset_engine
from twiggy_genie.main import app


@pytest.fixture(autouse=True)
def _no_database_configured(monkeypatch, tmp_path):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.chdir(tmp_path)  # no .env here -> settings stay unconfigured
    get_settings.cache_clear()
    reset_engine()
    yield
    get_settings.cache_clear()
    reset_engine()


VALID_PROFILE = {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}


def test_eval_token_disabled_by_default_returns_404():
    with TestClient(app) as client:
        response = client.post("/api/eval/token", json=VALID_PROFILE)
    assert response.status_code == 404


def test_profile_without_bearer_token_returns_401():
    with TestClient(app) as client:
        response = client.get("/api/profile")
    assert response.status_code == 401


def test_profile_with_malformed_authorization_returns_401():
    with TestClient(app) as client:
        response = client.get("/api/profile", headers={"Authorization": "Token abc"})
    assert response.status_code == 401


def test_eval_token_canonicalizes_wording_variations():
    """WU-8: case/plural allergen spellings, diet synonyms, and
    int/float/string budgets all canonicalize instead of 422ing."""
    from decimal import Decimal

    from twiggy_genie.api.schemas.auth import EvalTokenRequest

    parsed = EvalTokenRequest(
        diet="Vegetarian",
        allergens=["Peanuts", "PEANUT", "tree nuts", "Eggs"],
        city="Bengaluru",
        budget=300.5,
    )
    assert parsed.diet == "veg"
    assert parsed.allergens == ["peanut", "tree_nut", "egg"]
    assert parsed.budget == Decimal("300.5")

    parsed_str = EvalTokenRequest(
        diet="non-veg", allergens=[], city="Pune", budget="400",
    )
    assert parsed_str.diet == "nonveg"
    assert parsed_str.budget == Decimal("400")


def test_eval_token_rejects_unknown_diet_and_allergen():
    with TestClient(app) as client:
        bad_diet = client.post(
            "/api/eval/token",
            json={**VALID_PROFILE, "diet": "vegan"},
        )
        bad_allergen = client.post(
            "/api/eval/token",
            json={**VALID_PROFILE, "allergens": ["mystery"]},
        )
    assert bad_diet.status_code == 422
    assert bad_allergen.status_code == 422
