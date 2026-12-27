"""Genie chat (SSE), trusted consent, and fixed MCP placement routes.

Auth is the Phase 3 bearer dependency everywhere. The orchestrator's
model calls go through the MCP toolset; placement here is a fixed
server-side MCP call made only after the UI approval route recorded
approval (DEC-011 Genie path). The model itself can never place orders.
"""

import json
from typing import Literal

import structlog
from fastapi import Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from twiggy_genie.auth.context import UserContext
from twiggy_genie.auth.dependencies import get_user_context, require_csrf
from twiggy_genie.auth.tokens import issue_token, revoke_token
from twiggy_genie.core.config import get_settings
from twiggy_genie.db.session import get_session_factory
from twiggy_genie.domain.exceptions import CommerceError, ConflictError, NotFoundError, RuleViolationError
from twiggy_genie.genie.deps import GenieDeps
from twiggy_genie.genie.mcp_client import McpCallError, place_order_via_mcp
from twiggy_genie.genie.orchestrator import stream_turn
from twiggy_genie.services.checkout import record_approval

log = structlog.get_logger(__name__)

# DEC-025: cookie-authenticated browser calls carry no Bearer token, but
# Genie->MCP internal calls must present the caller's bearer. For those
# requests we mint a short-lived per-user token (same machinery as any
# evaluator token) and revoke it when the turn/placement finishes.
_INTERNAL_TOKEN_TTL_MINUTES = 15


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)
    history: list[ChatMessage] = Field(default_factory=list)


class ApproveRequest(BaseModel):
    confirmation_id: str = Field(min_length=1)
    high_value_ack: bool = False


class PlaceRequest(BaseModel):
    confirmation_id: str = Field(min_length=1)
    high_value_ack: bool = False


def _bearer_token(request: Request) -> str:
    # get_user_context already validated this header; extract the raw value.
    return request.headers.get("Authorization", "").removeprefix("Bearer ").strip()


async def _bearer_for_request(request: Request, ctx: UserContext) -> tuple[str, bool]:
    """Presented bearer if any, else a fresh short-lived internal token.

    Returns (token, issued_by_us). Issued tokens are revoked by the
    caller in a finally block (see _revoke_if_issued).
    """
    presented = _bearer_token(request)
    if presented:
        return presented, False
    async with get_session_factory()() as session:
        raw = await issue_token(session, ctx.user_id, _INTERNAL_TOKEN_TTL_MINUTES)
        await session.commit()
    return raw, True


async def _revoke_if_issued(raw_token: str, issued: bool) -> None:
    if not issued:
        return
    try:
        async with get_session_factory()() as session:
            await revoke_token(session, raw_token)
            await session.commit()
    except Exception:
        # Short TTL bounds the exposure if revocation itself fails.
        log.warning("internal_token_revoke_failed")


async def chat_route(
    payload: ChatRequest,
    request: Request,
    ctx: UserContext = Depends(get_user_context),
    _csrf: UserContext = Depends(require_csrf),
):
    settings = get_settings()
    token, issued = await _bearer_for_request(request, ctx)
    deps = GenieDeps(
        token=token,
        user_context=ctx,
        tool_timeout_seconds=settings.genie_tool_timeout_seconds,
        api_base_url=settings.mcp_url.removesuffix("/mcp") or "http://127.0.0.1:8000",
    )
    history = [m.model_dump() for m in payload.history]

    async def _generate():
        try:
            async for event in stream_turn(deps, payload.message, history, settings=settings):
                yield f"data: {json.dumps(event)}\n\n"
        finally:
            await _revoke_if_issued(token, issued)

    return StreamingResponse(_generate(), media_type="text/event-stream")


async def approve_route(
    payload: ApproveRequest,
    ctx: UserContext = Depends(get_user_context),
    _csrf: UserContext = Depends(require_csrf),
):
    async with get_session_factory()() as session:
        try:
            approval = await record_approval(
                session, ctx, payload.confirmation_id,
                high_value_ack=payload.high_value_ack,
            )
            await session.commit()
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except RuleViolationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "approval_id": str(approval.id),
        "confirmation_id": payload.confirmation_id,
        "high_value": approval.high_value_ack_at is not None,
    }


async def place_route(
    payload: PlaceRequest,
    request: Request,
    ctx: UserContext = Depends(get_user_context),
    _csrf: UserContext = Depends(require_csrf),
):
    settings = get_settings()
    token, issued = await _bearer_for_request(request, ctx)
    try:
        placed = await place_order_via_mcp(
            settings.mcp_url,
            token,
            payload.confirmation_id,
            high_value_ack=payload.high_value_ack,
        )
    except McpCallError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except CommerceError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        await _revoke_if_issued(token, issued)
    return placed
