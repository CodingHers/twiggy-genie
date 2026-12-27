"""UI cart/orders REST integration tests (DEC-020).

Requires migrations through 0004 applied. Bearer and browser-cookie
(+CSRF) paths are both exercised; cart setup uses the shared service
(the same code MCP dispatches to).
"""

import asyncio
import os
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from twiggy_genie.auth.context import build_context
from twiggy_genie.auth.tokens import issue_token
from twiggy_genie.catalogue.validation import rupees_to_paise
from twiggy_genie.core.config import get_settings
from twiggy_genie.db.models.user import User, UserProfile
from twiggy_genie.db.session import get_engine, get_session_factory, reset_engine
from twiggy_genie.main import app
from twiggy_genie.services.cart import add_to_cart
from twiggy_genie.services.checkout import place_order, preview_order, record_approval

D0001 = "D0001"  # R001 veg dosa Rs 343, no allergens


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


async def _make_token_user(session, *, diet="veg", budget=None):
    user = User(is_eval=True)
    session.add(user)
    await session.flush()
    profile = UserProfile(
        user_id=user.id, diet=diet, allergens=[], city="Bengaluru",
        default_budget_paise=rupees_to_paise(budget) if budget else None,
    )
    session.add(profile)
    await session.flush()
    token = await issue_token(session, user.id, 60)
    await session.commit()
    ctx = build_context(
        user_id=user.id, diet=diet, allergens=(), city="Bengaluru",
        address_line=None,
        default_budget_paise=profile.default_budget_paise,
        profile_version=profile.profile_version,
    )
    return token, ctx


def _headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_cart_rest_bearer_crud():
    async def _seed():
        async with get_session_factory()() as session:
            token, ctx = await _make_token_user(session)
            await add_to_cart(session, ctx, D0001, 1)
            await session.commit()
            return token

    token = asyncio.run(_seed())
    with TestClient(app) as client:
        cart = client.get("/api/cart", headers=_headers(token))
        assert cart.status_code == 200, cart.text
        assert cart.json()["items"][0]["quantity"] == 1
        assert cart.json()["total_paise"] == 34300

        patched = client.patch(
            "/api/cart/items",
            json={"dish_id": D0001, "quantity": 3},
            headers=_headers(token),
        )
        assert patched.status_code == 200, patched.text
        assert patched.json()["items"][0]["quantity"] == 3
        assert patched.json()["total_paise"] == 102900

        missing = client.patch(
            "/api/cart/items",
            json={"dish_id": "D0002", "quantity": 1},
            headers=_headers(token),
        )
        assert missing.status_code == 404

        deleted = client.delete(
            f"/api/cart/items/{D0001}", headers=_headers(token)
        )
        assert deleted.status_code == 200, deleted.text
        assert deleted.json()["items"] == []

        gone = client.delete(f"/api/cart/items/{D0001}", headers=_headers(token))
        assert gone.status_code == 404


def test_cart_rest_cookie_csrf_and_clear():
    email = f"cart-{uuid.uuid4().hex[:12]}@example.com"

    async def _seed_for_email():
        async with get_session_factory()() as session:
            user = (
                await session.execute(select(User).where(User.email == email))
            ).scalar_one()
            profile = await session.get(UserProfile, user.id)
            ctx = build_context(
                user_id=user.id, diet=profile.diet,
                allergens=profile.allergens, city=profile.city,
                address_line=profile.address_line,
                default_budget_paise=profile.default_budget_paise,
                profile_version=profile.profile_version,
            )
            await add_to_cart(session, ctx, D0001, 1)
            await session.commit()

    with TestClient(app) as client:
        signup = client.post(
            "/api/auth/signup",
            json={
                "email": email, "password": "correct-horse-12",
                "diet": "veg", "allergens": [], "city": "Bengaluru",
                "budget": 1000,
            },
        )
        assert signup.status_code == 201, signup.text
        csrf = signup.json()["csrf_token"]
        asyncio.run(_seed_for_email())

        blocked = client.patch(
            "/api/cart/items", json={"dish_id": D0001, "quantity": 2}
        )
        assert blocked.status_code == 403

        allowed = client.patch(
            "/api/cart/items",
            json={"dish_id": D0001, "quantity": 2},
            headers={"X-CSRF-Token": csrf},
        )
        assert allowed.status_code == 200, allowed.text
        assert allowed.json()["items"][0]["quantity"] == 2

        cleared = client.delete(
            "/api/cart/items", headers={"X-CSRF-Token": csrf}
        )
        assert cleared.status_code == 200, cleared.text
        assert cleared.json()["items"] == []


def test_orders_rest_list_detail_cancel():
    async def _seed_order():
        async with get_session_factory()() as session:
            token, ctx = await _make_token_user(session)
            await add_to_cart(session, ctx, D0001, 1)
            await session.commit()
            preview = await preview_order(session, ctx)
            await session.commit()
            await record_approval(session, ctx, preview.confirmation_id)
            await session.commit()
            order = await place_order(session, ctx, preview.confirmation_id)
            await session.commit()
            other_token, _other_ctx = await _make_token_user(session)
            return token, other_token, str(order.id)

    token, other_token, order_id = asyncio.run(_seed_order())
    with TestClient(app) as client:
        listing = client.get("/api/orders", headers=_headers(token))
        assert listing.status_code == 200, listing.text
        assert [o["id"] for o in listing.json()] == [order_id]

        detail = client.get(f"/api/orders/{order_id}", headers=_headers(token))
        assert detail.status_code == 200, detail.text
        body = detail.json()
        assert body["order"]["status"] == "PLACED"
        assert body["items"][0]["dish_id"] == D0001
        assert body["history"][0]["to_status"] == "PLACED"

        foreign = client.get(
            f"/api/orders/{order_id}", headers=_headers(other_token)
        )
        assert foreign.status_code == 404

        cancelled = client.post(
            f"/api/orders/{order_id}/cancel", headers=_headers(token)
        )
        assert cancelled.status_code == 200, cancelled.text
        assert cancelled.json()["status"] == "CANCELLED"

        again = client.post(
            f"/api/orders/{order_id}/cancel", headers=_headers(token)
        )
        assert again.status_code == 409
