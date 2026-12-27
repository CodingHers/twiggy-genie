"""Browser password auth integration tests (DEC-019, WU-3).

Requires migration 0004 applied. Run via the standard suite command;
skips cleanly when DATABASE_URL is not configured.
"""

import asyncio
import os
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from twiggy_genie.core.config import get_settings
from twiggy_genie.db.models.browser_auth import BrowserSession, UserCredential
from twiggy_genie.db.models.user import User
from twiggy_genie.db.session import get_engine, get_session_factory, reset_engine
from twiggy_genie.main import app

PASSWORD = "correct-horse-12"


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


def _email() -> str:
    return f"user-{uuid.uuid4().hex[:12]}@example.com"


def _signup_payload(email: str, **overrides) -> dict:
    payload = {
        "email": email,
        "password": PASSWORD,
        "diet": "veg",
        "allergens": ["peanut"],
        "city": "Bengaluru",
        "budget": 500,
    }
    payload.update(overrides)
    return payload


def test_signup_login_me_csrf_logout_flow():
    email = _email()
    with TestClient(app) as client:
        # Signup creates the account and a browser session.
        response = client.post(
            "/api/auth/signup", json=_signup_payload(email.upper())
        )
        assert response.status_code == 201, response.text
        body = response.json()
        assert body["email"] == email
        assert body["csrf_token"]
        assert "twiggy_session=" in response.headers["set-cookie"]
        assert "HttpOnly" in response.headers["set-cookie"]
        csrf = body["csrf_token"]

        # Password stored as an Argon2id hash only.
        async def _check_hash():
            async with get_session_factory()() as session:
                user = (
                    await session.execute(select(User).where(User.email == email))
                ).scalar_one()
                cred = await session.get(UserCredential, user.id)
                return user.id, cred.password_hash

        _user_id, stored_hash = asyncio.run(_check_hash())
        assert stored_hash.startswith("$argon2id$")
        assert PASSWORD not in stored_hash

        # Duplicate signup and weak password are rejected.
        dup = client.post("/api/auth/signup", json=_signup_payload(email))
        assert dup.status_code == 409
        weak = client.post(
            "/api/auth/signup",
            json=_signup_payload(_email(), password="short"),
        )
        assert weak.status_code == 422

        # Cookie-authenticated /me works.
        me = client.get("/api/auth/me")
        assert me.status_code == 200
        assert me.json()["email"] == email

        # State-changing cookie request without CSRF is refused...
        blocked = client.patch("/api/profile", json={"diet": "nonveg"})
        assert blocked.status_code == 403
        # ...and succeeds with the token issued at signup.
        allowed = client.patch(
            "/api/profile",
            json={"diet": "nonveg"},
            headers={"X-CSRF-Token": csrf},
        )
        assert allowed.status_code == 200, allowed.text
        assert allowed.json()["diet"] == "nonveg"

    # Fresh client: wrong password and unknown email fail identically.
    with TestClient(app) as client:
        wrong = client.post(
            "/api/auth/login", json={"email": email, "password": "wrong-password-1"}
        )
        assert wrong.status_code == 401
        assert wrong.json()["detail"] == "invalid email or password"
        unknown = client.post(
            "/api/auth/login",
            json={"email": _email(), "password": "wrong-password-1"},
        )
        assert unknown.status_code == 401
        assert unknown.json()["detail"] == "invalid email or password"

        # Correct login establishes a new session; logout revokes it.
        logged_in = client.post(
            "/api/auth/login", json={"email": email, "password": PASSWORD}
        )
        assert logged_in.status_code == 200, logged_in.text
        csrf2 = logged_in.json()["csrf_token"]
        assert client.get("/api/auth/me").status_code == 200
        out = client.post(
            "/api/auth/logout",
            headers={"X-CSRF-Token": csrf2},
        )
        assert out.status_code == 200
        assert client.get("/api/auth/me").status_code == 401


def test_bearer_profile_patch_needs_no_csrf():
    with TestClient(app) as client:
        token_response = client.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": [], "city": "Pune", "budget": 300},
        )
        assert token_response.status_code == 200, token_response.text
        headers = {"Authorization": f"Bearer {token_response.json()['token']}"}
        patched = client.patch(
            "/api/profile", json={"diet": "jain"}, headers=headers
        )
        assert patched.status_code == 200, patched.text
        assert patched.json()["diet"] == "jain"


def test_expired_session_is_rejected():
    email = _email()
    with TestClient(app) as client:
        signup = client.post("/api/auth/signup", json=_signup_payload(email))
        assert signup.status_code == 201, signup.text
        assert client.get("/api/auth/me").status_code == 200

        async def _expire():
            async with get_session_factory()() as session:
                user = (
                    await session.execute(select(User).where(User.email == email))
                ).scalar_one()
                await session.execute(
                    update(BrowserSession)
                    .where(BrowserSession.user_id == user.id)
                    .values(
                        expires_at=datetime.now(timezone.utc) - timedelta(hours=1)
                    )
                )
                await session.commit()

        asyncio.run(_expire())
        assert client.get("/api/auth/me").status_code == 401


def test_cookie_chat_uses_issued_internal_token(monkeypatch):
    """DEC-025 regression: cookie-authed chat must not pass an empty
    bearer to the MCP client ('Illegal header value Bearer')."""
    from twiggy_genie.auth.tokens import validate_token

    captured: dict = {}

    async def _fake_stream(deps, prompt, history, settings=None):
        captured["token"] = deps.token
        async with get_session_factory()() as session:
            record = await validate_token(session, deps.token)
            captured["valid_during_stream"] = record is not None
        yield {"event": "message_start", "data": {}}
        yield {"event": "message_complete", "data": {"usage": None}}

    monkeypatch.setattr(
        "twiggy_genie.api.routes.chat.stream_turn", _fake_stream
    )
    email = _email()
    with TestClient(app) as client:
        signup = client.post(
            "/api/auth/signup",
            json={
                "email": email, "password": PASSWORD, "diet": "veg",
                "allergens": [], "city": "Bengaluru",
            },
        )
        assert signup.status_code == 201, signup.text
        csrf = signup.json()["csrf_token"]

        blocked = client.post(
            "/api/chat", json={"message": "hi", "history": []}
        )
        assert blocked.status_code == 403

        response = client.post(
            "/api/chat",
            json={"message": "hi", "history": []},
            headers={"X-CSRF-Token": csrf},
        )
        assert response.status_code == 200, response.text
        assert "message_complete" in response.text
        assert captured["token"]
        assert captured["valid_during_stream"] is True

    async def _check_revoked():
        async with get_session_factory()() as session:
            return await validate_token(session, captured["token"])

    assert asyncio.run(_check_revoked()) is None


async def _start_ephemeral_server():
    import uvicorn

    config = uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning")
    server = uvicorn.Server(config)
    task = asyncio.create_task(server.serve())
    for _ in range(200):
        if server.started:
            break
        await asyncio.sleep(0.05)
    port = server.servers[0].sockets[0].getsockname()[1]
    return server, task, port


def test_cookie_place_requires_csrf_and_uses_issued_token(monkeypatch):
    # Signup via TestClient (sync), then place calls via raw HTTP
    # against a self-contained ephemeral server (never port 8000):
    # place_route connects to settings.mcp_url over real HTTP.
    email = _email()
    with TestClient(app) as client:
        signup = client.post(
            "/api/auth/signup",
            json={
                "email": email, "password": PASSWORD, "diet": "veg",
                "allergens": [], "city": "Bengaluru",
            },
        )
        assert signup.status_code == 201, signup.text
        csrf = signup.json()["csrf_token"]
        cookie_header = next(
            part.split(";")[0]
            for part in signup.headers.get_list("set-cookie")
            if part.startswith("twiggy_session=")
        )

    async def _run():
        import httpx2

        server, task, port = await _start_ephemeral_server()
        monkeypatch.setenv("MCP_URL", f"http://127.0.0.1:{port}/mcp")
        get_settings.cache_clear()
        try:
            async with httpx2.AsyncClient(
                base_url=f"http://127.0.0.1:{port}",
                timeout=httpx2.Timeout(30.0),
            ) as http:
                blocked = await http.post(
                    "/api/checkout/place",
                    json={"confirmation_id": "forged"},
                    headers={"Cookie": cookie_header},
                )
                assert blocked.status_code == 403
                placed = await http.post(
                    "/api/checkout/place",
                    json={"confirmation_id": "forged"},
                    headers={"Cookie": cookie_header, "X-CSRF-Token": csrf},
                )
                assert placed.status_code == 422, placed.text
                assert "confirmation" in placed.json()["detail"].lower()
        finally:
            server.should_exit = True
            await task
            get_settings.cache_clear()

    asyncio.run(_run())


def test_cors_preflight_allows_dev_origin():
    with TestClient(app) as client:
        response = client.options(
            "/api/auth/login",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type",
            },
        )
        assert response.status_code == 200
        assert (
            response.headers.get("access-control-allow-origin")
            == "http://localhost:5173"
        )
