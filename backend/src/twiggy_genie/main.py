import asyncio
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from twiggy_genie.api.routes.auth import eval_token, login, logout, me, signup
from twiggy_genie.api.routes.cart import (
    clear_cart_route,
    delete_cart_item_route,
    get_cart_route,
    patch_cart_item_route,
)
from twiggy_genie.api.routes.chat import approve_route, chat_route, place_route
from twiggy_genie.api.routes.orders import (
    cancel_order_route,
    get_order_route,
    list_orders_route,
)
from twiggy_genie.api.routes.profile import get_profile_route, update_profile_route
from twiggy_genie.api.schemas.cart import CartResponse
from twiggy_genie.api.schemas.orders import OrderDetailResponse, OrderOut
from twiggy_genie.api.schemas.auth import EvalTokenResponse, ProfileResponse
from twiggy_genie.core.config import get_settings
from twiggy_genie.core.logging import configure_logging


@asynccontextmanager
async def lifespan(_app: FastAPI):
    configure_logging()
    stop_event = asyncio.Event()
    simulator_task: asyncio.Task | None = None
    try:
        settings = get_settings()
    except Exception:
        settings = None
    # MCP gateway owns a fresh server per lifespan (SDK session manager
    # run-once constraint, verified against mcp 2.4.1 in the Phase 6 spike).
    from twiggy_genie.mcp.server import mcp_gateway

    await mcp_gateway.start()
    if settings is not None and settings.simulator_enabled:
        from twiggy_genie.db.session import get_session_factory
        from twiggy_genie.simulator.worker import delays_from_settings, run_loop

        simulator_task = asyncio.create_task(
            run_loop(
                get_session_factory(),
                poll_seconds=settings.simulator_poll_seconds,
                stop_event=stop_event,
                delays_seconds=delays_from_settings(settings),
            )
        )
    try:
        yield
    finally:
        stop_event.set()
        if simulator_task is not None:
            try:
                await simulator_task
            except asyncio.CancelledError:
                pass
        await mcp_gateway.stop()


app = FastAPI(
    title="Twiggy + Genie",
    version="0.1.0",
    lifespan=lifespan,
)


def _cors_origins() -> list[str]:
    # DEC-019: explicit allowlist from settings (env/.env), localhost dev
    # default only when settings are unavailable (e.g. bare test imports).
    try:
        raw = get_settings().cors_allowed_origins
    except Exception:
        raw = os.environ.get("CORS_ALLOWED_ORIGINS", "http://localhost:5173")
    origins = [o.strip() for o in raw.split(",") if o.strip()]
    return origins or ["http://localhost:5173"]


_cors_origins_list = _cors_origins()
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins_list,
    allow_credentials=_cors_origins_list != ["*"],
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-CSRF-Token"],
)


app.post("/api/eval/token", response_model=EvalTokenResponse, tags=["auth"])(eval_token)
app.post(
    "/api/auth/signup", response_model=ProfileResponse, status_code=201, tags=["auth"]
)(signup)
app.post("/api/auth/login", response_model=ProfileResponse, tags=["auth"])(login)
app.post("/api/auth/logout", tags=["auth"])(logout)
app.get("/api/auth/me", response_model=ProfileResponse, tags=["auth"])(me)
app.get("/api/profile", response_model=ProfileResponse, tags=["profile"])(get_profile_route)
app.patch("/api/profile", response_model=ProfileResponse, tags=["profile"])(
    update_profile_route
)
app.get("/api/cart", response_model=CartResponse, tags=["cart"])(get_cart_route)
app.patch("/api/cart/items", response_model=CartResponse, tags=["cart"])(
    patch_cart_item_route
)
app.delete("/api/cart/items/{dish_id}", response_model=CartResponse, tags=["cart"])(
    delete_cart_item_route
)
app.delete("/api/cart/items", response_model=CartResponse, tags=["cart"])(
    clear_cart_route
)
app.get("/api/orders", response_model=list[OrderOut], tags=["orders"])(
    list_orders_route
)
app.get("/api/orders/{order_id}", response_model=OrderDetailResponse, tags=["orders"])(
    get_order_route
)
app.post("/api/orders/{order_id}/cancel", response_model=OrderOut, tags=["orders"])(
    cancel_order_route
)
app.post("/api/chat", tags=["genie"])(chat_route)
app.post("/api/checkout/approve", tags=["genie"])(approve_route)
app.post("/api/checkout/place", tags=["genie"])(place_route)


@app.get("/health", tags=["health"])
async def health_check():
    return {
        "status": "ok",
        "service": "twiggy-genie",
    }


@app.get("/ready", tags=["health"])
async def readiness_check():
    """Report DB readiness honestly; never fake a ready state.

    503/`not_configured` when DATABASE_URL is absent, 503/`unreachable`
    when the configured database does not answer SELECT 1 within 2s.
    """
    try:
        get_settings()
    except Exception:
        return JSONResponse(
            status_code=503,
            content={"status": "not_ready", "database": "not_configured"},
        )
    try:
        from twiggy_genie.db.session import get_engine

        async def _ping() -> None:
            async with get_engine().connect() as connection:
                await connection.execute(text("SELECT 1"))

        await asyncio.wait_for(_ping(), timeout=2)
    except Exception:
        return JSONResponse(
            status_code=503,
            content={"status": "not_ready", "database": "unreachable"},
        )
    return {"status": "ready", "database": "ok"}


# Mounted last, after all FastAPI routes. Gateway delegates /mcp (and
# /.well-known/) to a fresh MCPServer app per lifespan (DEC-014).
from twiggy_genie.mcp.server import mcp_gateway  # noqa: E402

app.mount("/", mcp_gateway)
