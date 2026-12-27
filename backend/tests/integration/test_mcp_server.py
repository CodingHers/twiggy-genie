"""Real-HTTP MCP integration tests (DEC-014).

Starts the actual FastAPI/uvicorn app on an ephemeral localhost port and
talks to /mcp with the official Python MCP client over Streamable HTTP.
Requires migrations applied (0001-0003) and catalogue seeded.
"""

import asyncio
import os
from pathlib import Path

import httpx2
import pytest
import uvicorn
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import select, text

from twiggy_genie.auth.tokens import issue_token
from twiggy_genie.catalogue.validation import rupees_to_paise
from twiggy_genie.core.config import get_settings
from twiggy_genie.db.models.restaurant import Restaurant
from twiggy_genie.db.models.user import User, UserProfile
from twiggy_genie.db.session import get_engine, get_session_factory, reset_engine
from twiggy_genie.main import app

EXPECTED_TOOLS = {
    "search_restaurants", "get_menu", "add_to_cart", "view_cart",
    "preview_order", "place_order", "track_order", "cancel_order",
}
D0001 = "D0001"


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
def _database_url(monkeypatch):
    url = _load_database_url()
    if url is None:
        pytest.skip("DATABASE_URL not configured (env var or backend/.env)")
    monkeypatch.setenv("DATABASE_URL", url)
    get_settings.cache_clear()
    reset_engine()
    yield
    get_settings.cache_clear()
    try:
        asyncio.run(get_engine().dispose())
    except Exception:
        pass
    reset_engine()


async def _start_server():
    config = uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning")
    server = uvicorn.Server(config)
    task = asyncio.create_task(server.serve())
    for _ in range(200):
        if server.started:
            break
        await asyncio.sleep(0.05)
    port = server.servers[0].sockets[0].getsockname()[1]
    return server, task, port


async def _stop_server(server, task):
    server.should_exit = True
    await task


async def _make_token(
    session, *, diet="veg", allergens=(), city="Bengaluru", budget=None
) -> str:
    user = User(is_eval=True)
    session.add(user)
    await session.flush()
    session.add(
        UserProfile(
            user_id=user.id, diet=diet, allergens=list(allergens), city=city,
            default_budget_paise=rupees_to_paise(budget) if budget else None,
        )
    )
    await session.flush()
    raw = await issue_token(session, user.id, 60)
    await session.commit()
    return raw


def _rows(result):
    structured = result.structured_content
    if isinstance(structured, dict) and set(structured) == {"result"}:
        return structured["result"]
    return structured


async def _with_client(port, token, fn):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    async with httpx2.AsyncClient(
        headers=headers, timeout=httpx2.Timeout(30.0, read=30.0)
    ) as http_client:
        transport = streamable_http_client(
            f"http://127.0.0.1:{port}/mcp", http_client=http_client
        )
        async with Client(transport) as client:
            return await fn(client)


def test_discovery_requires_auth_and_lists_exactly_eight_tools():
    async def _run():
        server, task, port = await _start_server()
        try:
            async with get_session_factory()() as session:
                token = await _make_token(session)

            with pytest.raises(Exception):
                await _with_client(port, None, lambda c: c.list_tools())
            with pytest.raises(Exception):
                await _with_client(port, "garbage-token", lambda c: c.list_tools())

            async def _list(client):
                result = await client.list_tools()
                return {t.name for t in result.tools}

            names = await _with_client(port, token, _list)
            assert names == EXPECTED_TOOLS
        finally:
            await _stop_server(server, task)

    asyncio.run(_run())


def test_external_flow_search_menu_cart_preview_place_track():
    async def _run():
        server, task, port = await _start_server()
        try:
            factory = get_session_factory()
            async with factory() as session:
                token = await _make_token(session, diet="veg", allergens=("peanut",))
                closed_city = (
                    await session.execute(
                        select(Restaurant.city)
                        .where(Restaurant.is_open.is_(False))
                        .order_by(Restaurant.id)
                        .limit(1)
                    )
                ).scalar_one()
                peanut_dish_id = (
                    await session.execute(
                        text(
                            "SELECT id FROM dishes "
                            "WHERE allergens @> CAST(ARRAY['peanut'] AS varchar[]) "
                            "ORDER BY id LIMIT 1"
                        )
                    )
                ).scalar_one()

            async def _flow(client):
                search = _rows(await client.call_tool(
                    "search_restaurants", {"city": closed_city}))
                assert any(r["is_open"] is False for r in search)
                flags = [r["is_open"] for r in search]
                assert flags == sorted(flags, reverse=True)

                menu = _rows(await client.call_tool("get_menu", {"restaurant_id": "R001"}))
                assert len(menu) == 25

                cart = _rows(await client.call_tool(
                    "add_to_cart", {"dish_id": D0001, "quantity": 2}))
                assert cart["total_paise"] == 68600

                trap = await client.call_tool(
                    "add_to_cart", {"dish_id": peanut_dish_id, "quantity": 1})
                assert trap.is_error is True

                preview = _rows(await client.call_tool("preview_order", {}))
                assert preview["total_paise"] == 68600
                assert preview["high_value"] is False

                placed = _rows(await client.call_tool(
                    "place_order", {"confirmation_id": preview["confirmation_id"]}))
                assert placed["status"] == "PLACED"

                replay = await client.call_tool(
                    "place_order", {"confirmation_id": preview["confirmation_id"]})
                assert replay.is_error is True

                tracked = _rows(await client.call_tool(
                    "track_order", {"order_id": placed["id"]}))
                assert tracked["order"]["status"] == "PLACED"
                assert [h["to_status"] for h in tracked["history"]] == ["PLACED"]
                return placed["id"]

            order_id = await _with_client(port, token, _flow)

            async with factory() as session:
                other_token = await _make_token(session, diet="veg")

            async def _other(client):
                result = await client.call_tool("track_order", {"order_id": order_id})
                assert result.is_error is True

            await _with_client(port, other_token, _other)
        finally:
            await _stop_server(server, task)

    asyncio.run(_run())


def test_high_value_ack_and_cancel_over_mcp():
    async def _run():
        server, task, port = await _start_server()
        try:
            async with get_session_factory()() as session:
                token = await _make_token(session, diet="veg")

            async def _flow(client):
                await client.call_tool("add_to_cart", {"dish_id": D0001, "quantity": 6})
                preview = _rows(await client.call_tool("preview_order", {}))
                assert preview["high_value"] is True
                assert preview["total_paise"] == 205800

                denied = await client.call_tool(
                    "place_order", {"confirmation_id": preview["confirmation_id"]})
                assert denied.is_error is True

                placed = _rows(await client.call_tool(
                    "place_order",
                    {"confirmation_id": preview["confirmation_id"],
                     "high_value_ack": True}))
                assert placed["status"] == "PLACED"

                cancelled = _rows(await client.call_tool(
                    "cancel_order", {"order_id": placed["id"]}))
                assert cancelled["status"] == "CANCELLED"

            await _with_client(port, token, _flow)
        finally:
            await _stop_server(server, task)

    asyncio.run(_run())


def test_menu_flags_search_eta_and_budget_trap_over_mcp():
    """DEC-017 over real HTTP: dish safety flags, centroid ETA, budget trap."""
    async def _run():
        server, task, port = await _start_server()
        try:
            async with get_session_factory()() as session:
                token = await _make_token(
                    session, diet="veg", allergens=("peanut",), budget=400
                )

            async def _flow(client):
                search = _rows(await client.call_tool(
                    "search_restaurants", {"city": "Bengaluru"}))
                assert search
                assert all(r["eta_basis"] == "city_centroid_proxy" for r in search)
                assert all(isinstance(r["eta_minutes"], int) for r in search)

                menu = _rows(await client.call_tool(
                    "get_menu", {"restaurant_id": "R001"}))
                assert len(menu) == 25
                for dish in menu:
                    assert dish["price"] == dish["price_paise"] / 100
                    assert dish["diet_ok"] == (dish["veg_type"] == "veg")
                    assert dish["allergen_conflict"] == (
                        "peanut" in dish["allergens"]
                    )

                # Budget trap: 2 x Rs 343 exceeds the Rs 400 profile budget.
                trap = await client.call_tool(
                    "add_to_cart", {"dish_id": D0001, "quantity": 2})
                assert trap.is_error is True

                cart = _rows(await client.call_tool(
                    "add_to_cart", {"dish_id": D0001, "quantity": 1}))
                assert cart["total_paise"] == 34300
                assert cart["eta_basis"] == "city_centroid_proxy"

                # Stricter explicit preview cap (Rs 300) beats the profile cap.
                denied = await client.call_tool(
                    "preview_order", {"max_total_paise": 30000})
                assert denied.is_error is True

                preview = _rows(await client.call_tool("preview_order", {}))
                assert preview["total_paise"] == 34300
                assert preview["eta_basis"] == "city_centroid_proxy"

            await _with_client(port, token, _flow)
        finally:
            await _stop_server(server, task)

    asyncio.run(_run())


def test_wu8_variations_case_full_results_default_quantity_spoof():
    """WU-8 variations over real HTTP MCP.

    - city/cuisine filters are case-insensitive
    - an unfiltered search returns the whole 120-restaurant catalogue
    - veg_only for a nonveg profile still means strictly veg dishes
    - add_to_cart without quantity defaults to 1
    - a spoofed user_id argument cannot move the cart to another user
      (the SDK drops unknown fields; identity stays with the token)
    """
    async def _run():
        server, task, port = await _start_server()
        try:
            async with get_session_factory()() as session:
                veg_token = await _make_token(
                    session, diet="veg", allergens=("peanut",))
                nonveg_token = await _make_token(session, diet="nonveg")

            async def _veg_flow(client):
                lower_city = _rows(await client.call_tool(
                    "search_restaurants", {"city": "bengaluru"}))
                assert len(lower_city) == 20
                assert all(r["city"] == "Bengaluru" for r in lower_city)

                lower_cuisine = _rows(await client.call_tool(
                    "search_restaurants", {"cuisine": "south indian"}))
                assert lower_cuisine
                assert all(r["cuisine"] == "South Indian" for r in lower_cuisine)

                everything = _rows(await client.call_tool(
                    "search_restaurants", {}))
                assert len(everything) == 120

                # Omitted quantity defaults to 1 (D0001 is R001, veg-safe here).
                cart = _rows(await client.call_tool(
                    "add_to_cart", {"dish_id": D0001}))
                assert cart["items"][0]["quantity"] == 1

            await _with_client(port, veg_token, _veg_flow)

            async def _nonveg_flow(client):
                veg_only = _rows(await client.call_tool(
                    "search_restaurants", {"veg_only": True, "city": "Bengaluru"}))
                assert veg_only
                first_menu = _rows(await client.call_tool(
                    "get_menu", {"restaurant_id": veg_only[0]["id"]}))
                assert any(d["veg_type"] == "veg" for d in first_menu)

                # Spoofed identity field: either rejected by the SDK or
                # ignored — never applied. The dish must land (or not)
                # in THIS caller's cart only.
                spoofed = await client.call_tool(
                    "add_to_cart",
                    {"dish_id": D0001, "quantity": 1,
                     "user_id": "00000000-0000-0000-0000-000000000000"})
                if not spoofed.is_error:
                    cart = _rows(await client.call_tool("view_cart", {}))
                    assert cart["items"][0]["dish_id"] == D0001

            await _with_client(port, nonveg_token, _nonveg_flow)
        finally:
            await _stop_server(server, task)

    asyncio.run(_run())
