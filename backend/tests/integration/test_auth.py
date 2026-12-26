"""DB-backed auth tests. Require migration 0002 applied (Phase 3B) and
EVAL_TOKEN_ENABLED=true for the test process. Run via:
    EVAL_TOKEN_ENABLED=true uv run pytest tests/integration/test_auth.py
Skips cleanly when DATABASE_URL is not configured.
"""

import asyncio
import os
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from twiggy_genie.auth.tokens import hash_token
from twiggy_genie.core.config import get_settings
from twiggy_genie.db.models.auth_token import AuthToken
from twiggy_genie.db.session import get_engine, get_session_factory, reset_engine
from twiggy_genie.main import app

PROFILE = {"diet": "jain", "allergens": ["dairy"], "city": "Mumbai", "budget": 750}


def _load_database_url() -> str | None:
    if os.environ.get("DATABASE_URL"):
        return os.environ["DATABASE_URL"]
    env_file = Path(__file__).resolve().parents[2] / ".env"
    if env_file.is_file():
        for line in env_file.read_text().splitlines():
            if line.startswith("DATABASE_URL="):
                return line.split("=", 1)[1].strip()
    return None


@pytest.fixture(autouse=True)
def _enabled_database(monkeypatch):
    url = _load_database_url()
    if url is None:
        pytest.skip("DATABASE_URL not configured (env var or backend/.env)")
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("EVAL_TOKEN_ENABLED", "true")
    get_settings.cache_clear()
    reset_engine()
    yield
    get_settings.cache_clear()
    try:
        asyncio.run(get_engine().dispose())
    except Exception:
        pass
    reset_engine()


@pytest.fixture()
def issued_token():
    with TestClient(app) as client:
        response = client.post("/api/eval/token", json=PROFILE)
        assert response.status_code == 200, response.text
        return response.json()["token"]


def _headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_eval_token_then_profile_round_trip(issued_token):
    with TestClient(app) as client:
        response = client.get("/api/profile", headers=_headers(issued_token))
    assert response.status_code == 200
    body = response.json()
    assert body["diet"] == "jain"
    assert body["allergens"] == ["dairy"]
    assert body["default_budget_paise"] == 75000
    assert body["profile_version"] == 1


def test_token_stored_hashed_only(issued_token):
    async def _run():
        async with get_session_factory()() as session:
            record = await session.get(AuthToken, hash_token(issued_token))
            return record

    record = asyncio.run(_run())
    assert record is not None
    assert record.token_hash != issued_token
    assert issued_token not in record.token_hash


def test_spoofed_user_id_is_ignored(issued_token):
    other_user = str(uuid.uuid4())
    with TestClient(app) as client:
        response = client.get(
            f"/api/profile?user_id={other_user}", headers=_headers(issued_token)
        )
        patch = client.patch(
            "/api/profile",
            headers=_headers(issued_token),
            json={"city": "Pune", "user_id": other_user},
        )
    assert response.status_code == 200
    assert patch.status_code == 200
    assert patch.json()["city"] == "Pune"
    assert patch.json()["profile_version"] == 2


def test_missing_and_garbage_tokens_rejected(issued_token):
    with TestClient(app) as client:
        assert client.get("/api/profile").status_code == 401
        assert client.get(
            "/api/profile", headers=_headers("not-a-real-token")
        ).status_code == 401


def test_expired_and_revoked_tokens_rejected(issued_token):
    async def _mutate(expire: bool):
        async with get_session_factory()() as session:
            record = await session.get(AuthToken, hash_token(issued_token))
            if expire:
                record.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
            else:
                record.revoked_at = datetime.now(timezone.utc)
            await session.commit()

    with TestClient(app) as client:
        asyncio.run(_mutate(expire=True))
        assert client.get("/api/profile", headers=_headers(issued_token)).status_code == 401


def test_user_isolation_between_tokens():
    with TestClient(app) as client:
        token_a = client.post("/api/eval/token", json=PROFILE).json()["token"]
        token_b = client.post(
            "/api/eval/token", json={**PROFILE, "diet": "nonveg", "city": "Delhi"}
        ).json()["token"]
        client.patch("/api/profile", headers=_headers(token_a), json={"city": "Chennai"})
        profile_b = client.get("/api/profile", headers=_headers(token_b)).json()
    assert profile_b["city"] == "Delhi"
    assert profile_b["diet"] == "nonveg"


def test_select_auth_token_round_trip_via_query(issued_token):
    async def _run():
        async with get_session_factory()() as session:
            result = await session.execute(
                select(AuthToken).where(AuthToken.token_hash == hash_token(issued_token))
            )
            return result.scalar_one()

    record = asyncio.run(_run())
    assert record.revoked_at is None
