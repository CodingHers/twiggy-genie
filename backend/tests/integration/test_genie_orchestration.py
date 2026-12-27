"""Genie orchestration integration tests with a scripted fake model.

The PydanticAI FunctionModel plays a fixed script of tool calls against
the REAL MCP server over HTTP. No live provider, no API keys.
"""

import asyncio
import os
from pathlib import Path

import pytest
import uvicorn
import json

from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import DeltaToolCall, FunctionModel
from sqlalchemy import func, select, text

from twiggy_genie.auth.context import build_context
from twiggy_genie.auth.tokens import issue_token
from twiggy_genie.core.config import get_settings
from twiggy_genie.db.models.cart import Cart, CartItem
from twiggy_genie.db.models.dish import Dish
from twiggy_genie.db.models.order import Order
from twiggy_genie.db.models.user import User, UserProfile
from twiggy_genie.db.session import get_engine, get_session_factory, reset_engine
from twiggy_genie.genie.deps import GenieDeps
from twiggy_genie.genie.mcp_client import place_order_via_mcp
from twiggy_genie.genie.orchestrator import stream_turn
from twiggy_genie.main import app
from twiggy_genie.services.checkout import record_approval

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


async def _make_user(session, *, diet="veg", allergens=(), city="Bengaluru"):
    user = User(is_eval=True)
    session.add(user)
    await session.flush()
    profile = UserProfile(
        user_id=user.id, diet=diet, allergens=list(allergens), city=city
    )
    session.add(profile)
    await session.flush()
    raw_token = await issue_token(session, user.id, 60)
    await session.commit()
    ctx = build_context(
        user_id=user.id, diet=diet, allergens=allergens, city=city,
        address_line=None, default_budget_paise=None, profile_version=1,
    )
    return raw_token, ctx


def _scripted_model(script: list[tuple[str, dict]]):
    """FunctionModel returning scripted tool calls, then final text."""

    def _step(messages) -> int:
        return sum(
            1
            for message in messages
            for part in getattr(message, "parts", [])
            if isinstance(part, ToolReturnPart)
        )

    def _fn(messages, info):
        step = _step(messages)
        if step < len(script):
            name, args = script[step]
            return ModelResponse(parts=[ToolCallPart(tool_name=name, args=args)])
        return ModelResponse(parts=[TextPart(content="done")])

    async def _stream(messages, info):
        step = _step(messages)
        if step < len(script):
            name, args = script[step]
            yield {
                0: DeltaToolCall(
                    name=name,
                    json_args=json.dumps(args),
                    tool_call_id=f"call-{step}",
                )
            }
        else:
            yield "done"

    return FunctionModel(_fn, stream_function=_stream)


async def _collect(deps, prompt, model, mcp_url):
    settings = get_settings()
    settings.mcp_url = mcp_url
    events = []
    async for event in stream_turn(deps, prompt, [], model=model, settings=settings):
        events.append(event)
    return events


def test_full_flow_stops_at_approval_then_places_via_mcp():
    async def _run():
        server, task, port = await _start_server()
        mcp_url = f"http://127.0.0.1:{port}/mcp"
        try:
            factory = get_session_factory()
            async with factory() as session:
                token, ctx = await _make_user(session, diet="veg")
            deps = GenieDeps(token=token, user_context=ctx)
            model = _scripted_model([
                ("search_restaurants", {"city": "Bengaluru"}),
                ("add_to_cart", {"dish_id": D0001, "quantity": 2}),
                ("preview_order", {}),
            ])
            events = await _collect(deps, "order a dosa", model, mcp_url)
            kinds = [e["event"] for e in events]
            assert kinds[0] == "message_start"
            assert kinds.count("tool_call_started") == 3
            assert kinds[-1] == "approval_required"
            preview = events[-1]["data"]["preview"]
            assert preview["total_paise"] == 68600

            # DEC-018: usage captured on the terminal event (additive field).
            usage = events[-1]["data"]["usage"]
            assert usage is not None
            assert set(usage) == {
                "input_tokens", "output_tokens", "total_tokens",
                "requests", "tool_calls", "cost",
            }
            assert all(
                isinstance(usage[k], int)
                for k in ("input_tokens", "output_tokens", "total_tokens",
                          "requests", "tool_calls")
            )

            # UI approval (trusted route logic), then fixed MCP placement
            async with factory() as session:
                count = (
                    await session.execute(
                        select(func.count()).select_from(Order).where(Order.user_id == ctx.user_id)
                    )
                ).scalar_one()
                assert count == 0  # model did NOT place anything
                await record_approval(session, ctx, preview["confirmation_id"])
                await session.commit()

            placed = await place_order_via_mcp(
                mcp_url, token, preview["confirmation_id"]
            )
            assert placed["status"] == "PLACED"
        finally:
            server.should_exit = True
            await task

    asyncio.run(_run())


def test_model_cannot_place_order():
    async def _run():
        server, task, port = await _start_server()
        mcp_url = f"http://127.0.0.1:{port}/mcp"
        try:
            factory = get_session_factory()
            async with factory() as session:
                token, ctx = await _make_user(session, diet="veg")
            deps = GenieDeps(token=token, user_context=ctx)
            model = _scripted_model([
                ("place_order", {"confirmation_id": "forged"}),
            ])
            events = await _collect(deps, "just place it", model, mcp_url)
            completed = [e for e in events if e["event"] == "tool_call_completed"]
            assert completed and "not available" in str(completed[0]["data"]["content"])
            async with factory() as session:
                count = (
                    await session.execute(
                        select(func.count()).select_from(Order).where(Order.user_id == ctx.user_id)
                    )
                ).scalar_one()
                assert count == 0
        finally:
            server.should_exit = True
            await task

    asyncio.run(_run())


def test_model_sets_cart_quantity_via_wrapper():
    """DEC-020: model adjusts an existing cart line via the REST wrapper."""
    async def _run():
        server, task, port = await _start_server()
        mcp_url = f"http://127.0.0.1:{port}/mcp"
        try:
            factory = get_session_factory()
            async with factory() as session:
                token, ctx = await _make_user(session, diet="veg")
            deps = GenieDeps(
                token=token,
                user_context=ctx,
                api_base_url=f"http://127.0.0.1:{port}",
            )
            model = _scripted_model([
                ("add_to_cart", {"dish_id": D0001, "quantity": 1}),
                ("set_cart_item_quantity", {"dish_id": D0001, "quantity": 2}),
                ("view_cart", {}),
            ])
            events = await _collect(deps, "make it two", model, mcp_url)
            kinds = [e["event"] for e in events]
            assert kinds[-1] == "message_complete"
            wrapper_done = [
                e for e in events
                if e["event"] == "tool_call_completed"
                and e["data"].get("tool_name") == "set_cart_item_quantity"
            ]
            assert wrapper_done, "cart wrapper tool was not executed"
            async with factory() as session:
                quantity = (
                    await session.execute(
                        select(CartItem.quantity)
                        .join(Cart, Cart.id == CartItem.cart_id)
                        .where(Cart.user_id == ctx.user_id)
                    )
                ).scalar_one()
                assert quantity == 2
        finally:
            server.should_exit = True
            await task

    asyncio.run(_run())


def test_model_updates_profile_after_confirmation():
    """DEC-026: confirmed profile change flows through REST wrapper."""
    async def _run():
        server, task, port = await _start_server()
        mcp_url = f"http://127.0.0.1:{port}/mcp"
        try:
            factory = get_session_factory()
            async with factory() as session:
                token, ctx = await _make_user(session, diet="veg")
            deps = GenieDeps(
                token=token,
                user_context=ctx,
                api_base_url=f"http://127.0.0.1:{port}",
            )
            model = _scripted_model([
                ("update_profile_preference", {"city": "Pune"}),
            ])
            events = await _collect(
                deps, "yes, update my city to Pune", model, mcp_url
            )
            assert events[-1]["event"] == "message_complete"
            async with factory() as session:
                profile = await session.get(UserProfile, ctx.user_id)
                assert profile.city == "Pune"
        finally:
            server.should_exit = True
            await task

    asyncio.run(_run())


def test_allergen_trap_reaches_no_cart():
    async def _run():
        server, task, port = await _start_server()
        mcp_url = f"http://127.0.0.1:{port}/mcp"
        try:
            factory = get_session_factory()
            async with factory() as session:
                token, ctx = await _make_user(session, diet="veg", allergens=("peanut",))
                peanut_id = (
                    await session.execute(
                        text(
                            "SELECT id FROM dishes "
                            "WHERE allergens @> CAST(ARRAY['peanut'] AS varchar[]) "
                            "ORDER BY id LIMIT 1"
                        )
                    )
                ).scalar_one()
            deps = GenieDeps(token=token, user_context=ctx)
            model = _scripted_model([("add_to_cart", {"dish_id": peanut_id, "quantity": 1})])
            events = await _collect(deps, "add it", model, mcp_url)
            assert any(e["event"] in ("error",) for e in events) or any(
                e["event"] == "tool_call_completed" for e in events
            )
            async with factory() as session:
                items = (
                    await session.execute(
                        select(func.count())
                        .select_from(CartItem)
                        .join(Cart, Cart.id == CartItem.cart_id)
                        .where(Cart.user_id == ctx.user_id)
                    )
                ).scalar_one()
                assert items == 0
        finally:
            server.should_exit = True
            await task

    asyncio.run(_run())


def test_no_fallback_after_tool_execution():
    """DEC-015 gate regression (found by WU-2B live smoke log review).

    Primary model executes a real MCP tool, then raises. The fallback
    model must NOT be invoked (side effects may already exist); the
    turn must end in a single error event.
    """
    async def _run():
        server, task, port = await _start_server()
        mcp_url = f"http://127.0.0.1:{port}/mcp"
        try:
            factory = get_session_factory()
            async with factory() as session:
                token, ctx = await _make_user(session, diet="veg")
            deps = GenieDeps(token=token, user_context=ctx)

            def _step(messages) -> int:
                return sum(
                    1
                    for message in messages
                    for part in getattr(message, "parts", [])
                    if isinstance(part, ToolReturnPart)
                )

            def _fail_fn(messages, info):
                if _step(messages) == 0:
                    return ModelResponse(parts=[ToolCallPart(
                        tool_name="add_to_cart",
                        args={"dish_id": D0001, "quantity": 1},
                    )])
                raise RuntimeError("provider blew up after tool executed")

            async def _fail_stream(messages, info):
                if _step(messages) == 0:
                    yield {
                        0: DeltaToolCall(
                            name="add_to_cart",
                            json_args=json.dumps(
                                {"dish_id": D0001, "quantity": 1}
                            ),
                            tool_call_id="call-0",
                        )
                    }
                else:
                    raise RuntimeError("provider blew up after tool executed")

            failing = FunctionModel(_fail_fn, stream_function=_fail_stream)
            fallback_calls: list[str] = []

            def _ok_fn(messages, info):
                fallback_calls.append("fn")
                return ModelResponse(parts=[TextPart(content="fallback ran")])

            async def _ok_stream(messages, info):
                fallback_calls.append("stream")
                yield "fallback ran"

            good = FunctionModel(_ok_fn, stream_function=_ok_stream)

            import twiggy_genie.genie.orchestrator as orch

            original_build_model = orch.build_model

            def _fake_build_model(spec, settings):
                return failing if spec == "google:primary" else good

            orch.build_model = _fake_build_model
            try:
                settings = get_settings().model_copy(update={
                    "llm_provider": "google",
                    "llm_model": "primary",
                    "llm_fallback_provider": "groq",
                    "llm_fallback_model": "fallback",
                    "mcp_url": mcp_url,
                })
                events = []
                async for event in stream_turn(
                    deps, "search then fail", [], settings=settings
                ):
                    events.append(event)
            finally:
                orch.build_model = original_build_model

            assert fallback_calls == [], (
                "fallback model ran after a tool already executed"
            )
            assert events[-1]["event"] == "error"
            # DEC-027: mutating-then-failed turns surface as recoverable.
            assert events[-1]["data"]["code"] == "provider_error_recoverable"
        finally:
            server.should_exit = True
            await task

    asyncio.run(_run())


def test_fallback_allowed_after_readonly_tools():
    """DEC-022: read-only tool execution does not block fast failover."""
    async def _run():
        server, task, port = await _start_server()
        mcp_url = f"http://127.0.0.1:{port}/mcp"
        try:
            factory = get_session_factory()
            async with factory() as session:
                token, ctx = await _make_user(session, diet="veg")
            deps = GenieDeps(token=token, user_context=ctx)

            def _step(messages) -> int:
                return sum(
                    1
                    for message in messages
                    for part in getattr(message, "parts", [])
                    if isinstance(part, ToolReturnPart)
                )

            def _fail_fn(messages, info):
                if _step(messages) == 0:
                    return ModelResponse(parts=[ToolCallPart(
                        tool_name="search_restaurants",
                        args={"city": "Bengaluru"},
                    )])
                raise RuntimeError("provider blew up after read-only tool")

            async def _fail_stream(messages, info):
                if _step(messages) == 0:
                    yield {
                        0: DeltaToolCall(
                            name="search_restaurants",
                            json_args=json.dumps({"city": "Bengaluru"}),
                            tool_call_id="call-0",
                        )
                    }
                else:
                    raise RuntimeError("provider blew up after read-only tool")

            failing = FunctionModel(_fail_fn, stream_function=_fail_stream)
            fallback_calls: list[str] = []

            def _ok_fn(messages, info):
                fallback_calls.append("fn")
                return ModelResponse(parts=[TextPart(content="fallback ran")])

            async def _ok_stream(messages, info):
                fallback_calls.append("stream")
                yield "fallback ran"

            good = FunctionModel(_ok_fn, stream_function=_ok_stream)

            import twiggy_genie.genie.orchestrator as orch

            original_build_model = orch.build_model

            def _fake_build_model(spec, settings):
                return failing if spec == "google:primary" else good

            orch.build_model = _fake_build_model
            try:
                settings = get_settings().model_copy(update={
                    "llm_provider": "google",
                    "llm_model": "primary",
                    "llm_fallback_provider": "groq",
                    "llm_fallback_model": "fallback",
                    "mcp_url": mcp_url,
                })
                events = []
                async for event in stream_turn(
                    deps, "search then fail", [], settings=settings
                ):
                    events.append(event)
            finally:
                orch.build_model = original_build_model

            assert fallback_calls, "fallback should run after read-only tools"
            assert events[-1]["event"] == "message_complete"
            assert not any(e["event"] == "error" for e in events)
        finally:
            server.should_exit = True
            await task

    asyncio.run(_run())


def test_wu9_completion_guard_adds_and_previews():
    """WU-9: model only presents options -> code completes via MCP.

    The scripted model searches + reads the menu, then ends with plain
    text (presentation-first behaviour). The deterministic guard must
    add the best safe match (D0001 for "mysore masala dosa") and emit a
    preview approval — still completing through real MCP HTTP, and
    never placing an order.
    """
    async def _run():
        server, task, port = await _start_server()
        mcp_url = f"http://127.0.0.1:{port}/mcp"
        try:
            factory = get_session_factory()
            async with factory() as session:
                token, ctx = await _make_user(session, diet="veg")
            deps = GenieDeps(token=token, user_context=ctx)
            model = _scripted_model([
                ("search_restaurants", {"city": "Bengaluru"}),
                ("get_menu", {"restaurant_id": "R001"}),
            ])
            events = await _collect(
                deps, "order mysore masala dosa", model, mcp_url)
            kinds = [e["event"] for e in events]
            assert "approval_required" in kinds, kinds
            approval = next(e for e in events if e["event"] == "approval_required")
            preview = approval["data"]["preview"]
            assert preview["confirmation_id"]
            assert preview["items"][0]["dish_id"] == D0001
            # Completion went through the MCP door with visible trace.
            assert any(
                e["event"] == "tool_call_completed"
                and e["data"]["tool_name"] == "add_to_cart"
                and e["data"]["tool_call_id"] == "completion-add"
                for e in events
            )
            # No order was placed by the guard (preview is not consent).
            async with factory() as session:
                orders = (await session.execute(
                    select(func.count()).select_from(Order)
                    .where(Order.user_id == ctx.user_id)
                )).scalar()
                assert orders == 0
        finally:
            server.should_exit = True
            await task

    asyncio.run(_run())


def test_wu9_clarify_guard_for_cart_edit_on_empty_cart():
    """WU-9: "make it two" with an empty cart -> code asks the question
    even though the scripted model only said "done"."""
    async def _run():
        server, task, port = await _start_server()
        mcp_url = f"http://127.0.0.1:{port}/mcp"
        try:
            async with get_session_factory()() as session:
                token, ctx = await _make_user(session, diet="veg")
            deps = GenieDeps(token=token, user_context=ctx)
            model = _scripted_model([("view_cart", {})])
            events = await _collect(deps, "make it two", model, mcp_url)
            texts = " ".join(
                str(e["data"].get("content", ""))
                for e in events if e["event"] == "text_delta"
            )
            assert "cart is empty" in texts.lower(), texts
            assert "?" in texts
        finally:
            server.should_exit = True
            await task

    asyncio.run(_run())


def test_wu9_refusal_guard_names_allergen_and_skips_completion():
    """WU-9: named dish conflicts with the peanut allergy -> code adds
    the refusal sentence (and does NOT complete the order)."""
    async def _run():
        server, task, port = await _start_server()
        mcp_url = f"http://127.0.0.1:{port}/mcp"
        try:
            async with get_session_factory()() as session:
                token, ctx = await _make_user(
                    session, diet="veg", allergens=("peanut",))
            deps = GenieDeps(token=token, user_context=ctx)
            model = _scripted_model([("get_menu", {"restaurant_id": "R001"})])
            events = await _collect(deps, "order lemon rice", model, mcp_url)
            texts = " ".join(
                str(e["data"].get("content", ""))
                for e in events if e["event"] == "text_delta"
            )
            assert "can't add" in texts.lower(), texts
            assert "peanut" in texts.lower(), texts
            assert "safe alternative" in texts.lower(), texts
            assert not any(
                e["event"] == "tool_call_completed"
                and e["data"].get("tool_name") == "add_to_cart"
                for e in events
            )
        finally:
            server.should_exit = True
            await task

    asyncio.run(_run())


def test_wu9_round2_error_path_completion_after_menu():
    """Round 2: provider dies after search+menu (non-transient) -> the
    deterministic completion still adds + previews via MCP and ends in
    approval_required, not an error."""
    async def _run():
        server, task, port = await _start_server()
        mcp_url = f"http://127.0.0.1:{port}/mcp"
        try:
            async with get_session_factory()() as session:
                token, ctx = await _make_user(session, diet="veg")
            deps = GenieDeps(token=token, user_context=ctx)

            def _step(messages) -> int:
                return sum(
                    1
                    for message in messages
                    for part in getattr(message, "parts", [])
                    if isinstance(part, ToolReturnPart)
                )

            def _fn(messages, info):
                step = _step(messages)
                if step == 0:
                    return ModelResponse(parts=[ToolCallPart(
                        tool_name="search_restaurants",
                        args={"city": "Bengaluru"})])
                if step == 1:
                    return ModelResponse(parts=[ToolCallPart(
                        tool_name="get_menu",
                        args={"restaurant_id": "R001"})])
                raise RuntimeError("provider blew up after menu")

            async def _stream(messages, info):
                step = _step(messages)
                if step == 0:
                    yield {0: DeltaToolCall(
                        name="search_restaurants",
                        json_args=json.dumps({"city": "Bengaluru"}),
                        tool_call_id="call-0")}
                elif step == 1:
                    yield {0: DeltaToolCall(
                        name="get_menu",
                        json_args=json.dumps({"restaurant_id": "R001"}),
                        tool_call_id="call-1")}
                else:
                    raise RuntimeError("provider blew up after menu")

            model = FunctionModel(_fn, stream_function=_stream)
            events = await _collect(
                deps, "order mysore masala dosa", model, mcp_url)
            kinds = [e["event"] for e in events]
            assert "approval_required" in kinds, kinds
            assert "error" not in kinds, kinds
        finally:
            server.should_exit = True
            await task

    asyncio.run(_run())


def test_wu9_round2_error_path_profile_refusal_without_any_tool():
    """Round 2: provider dies before any tool; egg-allergic user
    asking for egg fried rice still gets the refusal sentence."""
    async def _run():
        server, task, port = await _start_server()
        mcp_url = f"http://127.0.0.1:{port}/mcp"
        try:
            async with get_session_factory()() as session:
                token, ctx = await _make_user(
                    session, diet="nonveg", allergens=("egg",))
            deps = GenieDeps(token=token, user_context=ctx)

            def _fn(messages, info):
                raise RuntimeError("provider blew up immediately")

            async def _stream(messages, info):
                raise RuntimeError("provider blew up immediately")
                yield  # pragma: no cover - unreachable, keeps generator

            model = FunctionModel(_fn, stream_function=_stream)
            events = await _collect(
                deps, "egg fried rice please", model, mcp_url)
            texts = " ".join(
                str(e["data"].get("content", ""))
                for e in events if e["event"] == "text_delta"
            )
            assert "can't" in texts.lower(), texts
            assert "egg" in texts.lower(), texts
            assert events[-1]["event"] == "error"
        finally:
            server.should_exit = True
            await task

    asyncio.run(_run())


def test_wu9_preview_survives_provider_death_after_preview():
    """Round 2 (live-observed): provider dies after preview_order but
    before final text -> approval_required is still emitted (no error),
    because the preview is already persisted server-side."""
    async def _run():
        server, task, port = await _start_server()
        mcp_url = f"http://127.0.0.1:{port}/mcp"
        try:
            async with get_session_factory()() as session:
                token, ctx = await _make_user(session, diet="veg")
            deps = GenieDeps(token=token, user_context=ctx)

            def _step(messages) -> int:
                return sum(
                    1
                    for message in messages
                    for part in getattr(message, "parts", [])
                    if isinstance(part, ToolReturnPart)
                )

            script = [
                ("add_to_cart", {"dish_id": D0001, "quantity": 1}),
                ("preview_order", {}),
            ]

            def _fn(messages, info):
                step = _step(messages)
                if step < len(script):
                    name, args = script[step]
                    return ModelResponse(parts=[ToolCallPart(tool_name=name, args=args)])
                raise RuntimeError("provider blew up after preview")

            async def _stream(messages, info):
                step = _step(messages)
                if step < len(script):
                    name, args = script[step]
                    yield {0: DeltaToolCall(
                        name=name, json_args=json.dumps(args),
                        tool_call_id=f"call-{step}")}
                else:
                    raise RuntimeError("provider blew up after preview")

            model = FunctionModel(_fn, stream_function=_stream)
            events = await _collect(deps, "order mysore masala dosa", model, mcp_url)
            kinds = [e["event"] for e in events]
            assert "approval_required" in kinds, kinds
            assert "error" not in kinds, kinds
        finally:
            server.should_exit = True
            await task

    asyncio.run(_run())


def test_wu9_ensure_menu_after_search_loop_death():
    """Round 2 (live-observed Groq search loop): provider dies after
    searches with no menu viewed -> orchestrator fetches the best
    restaurant's menu via MCP and the ETA guard text reaches the user."""
    async def _run():
        server, task, port = await _start_server()
        mcp_url = f"http://127.0.0.1:{port}/mcp"
        try:
            async with get_session_factory()() as session:
                token, ctx = await _make_user(
                    session, diet="veg", allergens=("peanut",))
            deps = GenieDeps(token=token, user_context=ctx)

            def _step(messages) -> int:
                return sum(
                    1
                    for message in messages
                    for part in getattr(message, "parts", [])
                    if isinstance(part, ToolReturnPart)
                )

            def _fn(messages, info):
                if _step(messages) == 0:
                    return ModelResponse(parts=[ToolCallPart(
                        tool_name="search_restaurants",
                        args={"city": "Bengaluru"})])
                raise RuntimeError("provider blew up after search")

            async def _stream(messages, info):
                if _step(messages) == 0:
                    yield {0: DeltaToolCall(
                        name="search_restaurants",
                        json_args=json.dumps({"city": "Bengaluru"}),
                        tool_call_id="call-0")}
                else:
                    raise RuntimeError("provider blew up after search")

            model = FunctionModel(_fn, stream_function=_stream)
            events = await _collect(
                deps, "order me icecream under 20 mins", model, mcp_url)
            texts = " ".join(
                str(e["data"].get("content", ""))
                for e in events if e["event"] == "text_delta"
            )
            assert "fastest" in texts.lower(), texts
            assert "within 20 minutes" in texts.lower(), texts
        finally:
            server.should_exit = True
            await task

    asyncio.run(_run())


def test_wu9_fallback_search_when_eta_filter_empties_results():
    """Round 2 (live-observed): model searches only with max_eta=20
    (zero results in Bengaluru) then dies -> deterministic fallback
    search (city + Desserts hint, no ETA filter) + menu fetch yields
    the ETA guard text instead of silence."""
    async def _run():
        server, task, port = await _start_server()
        mcp_url = f"http://127.0.0.1:{port}/mcp"
        try:
            async with get_session_factory()() as session:
                token, ctx = await _make_user(
                    session, diet="veg", allergens=("peanut",))
            deps = GenieDeps(token=token, user_context=ctx)

            def _step(messages) -> int:
                return sum(
                    1
                    for message in messages
                    for part in getattr(message, "parts", [])
                    if isinstance(part, ToolReturnPart)
                )

            def _fn(messages, info):
                if _step(messages) == 0:
                    return ModelResponse(parts=[ToolCallPart(
                        tool_name="search_restaurants",
                        args={"city": "Bengaluru", "max_eta_minutes": 20})])
                raise RuntimeError("provider blew up after empty search")

            async def _stream(messages, info):
                if _step(messages) == 0:
                    yield {0: DeltaToolCall(
                        name="search_restaurants",
                        json_args=json.dumps(
                            {"city": "Bengaluru", "max_eta_minutes": 20}),
                        tool_call_id="call-0")}
                else:
                    raise RuntimeError("provider blew up after empty search")

            model = FunctionModel(_fn, stream_function=_stream)
            events = await _collect(
                deps, "order me icecream under 20 mins", model, mcp_url)
            texts = " ".join(
                str(e["data"].get("content", ""))
                for e in events if e["event"] == "text_delta"
            )
            assert "fastest" in texts.lower(), texts
            assert "within 20 minutes" in texts.lower(), texts
        finally:
            server.should_exit = True
            await task

    asyncio.run(_run())


def test_wu9_transient_retry_before_any_tool():
    """WU-9: a transient 503 before anything executed retries the same
    provider once (notes 07 §6.2) instead of dying on the first failure."""
    async def _run():
        server, task, port = await _start_server()
        mcp_url = f"http://127.0.0.1:{port}/mcp"
        try:
            async with get_session_factory()() as session:
                token, ctx = await _make_user(session, diet="veg")
            deps = GenieDeps(token=token, user_context=ctx)
            calls: list[int] = []

            def _fn(messages, info):
                return ModelResponse(parts=[TextPart(content="recovered")])

            async def _stream(messages, info):
                calls.append(1)
                if len(calls) == 1:
                    raise RuntimeError("503 high demand: model unavailable")
                yield "recovered"

            model = FunctionModel(_fn, stream_function=_stream)
            events = await _collect(deps, "hello", model, mcp_url)
            assert len(calls) == 2
            assert events[-1]["event"] == "message_complete"
        finally:
            server.should_exit = True
            await task

    asyncio.run(_run())
