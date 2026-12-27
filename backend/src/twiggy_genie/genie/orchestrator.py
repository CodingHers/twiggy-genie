"""Bounded turn orchestration over PydanticAI (DEC-015).

stream_turn yields typed event dicts: message_start, text_delta,
tool_call_started, tool_call_completed, approval_required,
message_complete, error. Provider fallback (Gemini -> Groq) retries
only when no mutating tool has executed and no answer text has been
emitted yet (DEC-022); a retry after a cart mutation could duplicate
it, so it never happens. Read-only tools and previews may safely redo.
"""

import dataclasses
import time
import uuid
from collections.abc import AsyncIterator
from datetime import datetime
from decimal import Decimal
from typing import Any

import structlog
from pydantic_ai import UsageLimits
from pydantic_ai.messages import (
    ModelRequest,
    ModelResponse,
    TextPart,
    TextPartDelta,
    UserPromptPart,
)

from twiggy_genie.core.config import get_settings
from twiggy_genie.genie.agent import (
    ModelNotConfigured,
    build_agent,
    build_model,
    model_specs,
)
from twiggy_genie.genie.deps import GenieDeps

log = structlog.get_logger(__name__)


def _jsonable(value: Any, depth: int = 0) -> Any:
    if depth > 4:
        return "..."
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime, uuid.UUID)):
        return str(value)
    if isinstance(value, dict):
        return {str(k): _jsonable(v, depth + 1) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v, depth + 1) for v in value]
    if hasattr(value, "model_dump"):
        return _jsonable(value.model_dump(mode="json"), depth + 1)
    if dataclasses.is_dataclass(value):
        return _jsonable(dataclasses.asdict(value), depth + 1)
    text = str(value)
    return text[:2000]


def _usage_dict_from_usage(usage) -> dict | None:
    if usage is None:
        return None
    return {
        "input_tokens": int(usage.input_tokens or 0),
        "output_tokens": int(usage.output_tokens or 0),
        "total_tokens": int(usage.total_tokens or 0),
        "requests": int(usage.requests or 0),
        "tool_calls": int(usage.tool_calls or 0),
        "cost": str(usage.cost) if usage.cost is not None else None,
    }


def _usage_dict(result) -> dict | None:
    """Run usage from the final result (DEC-018).

    ``result.usage`` is a property in pydantic-ai 2.84 (never call it);
    fields are input/output tokens, total (property), requests, tool
    calls, and best-effort cost. Returns None when unavailable so event
    shapes stay additive-only.
    """
    try:
        usage = result.usage
    except Exception:
        return None
    return _usage_dict_from_usage(usage)


def _handle_usage(handle) -> dict | None:
    """Best-effort usage from a still-running/failed stream handle.

    DEC-021: failed turns should still report what they spent. The
    handle exposes ``result`` (None until complete) and a live
    ``usage`` property that raises before iteration starts; either may
    be unavailable after cancellation, hence the defensive fallback.
    """
    try:
        result = handle.result
        if result is not None:
            return _usage_dict(result)
        return _usage_dict_from_usage(handle.usage)
    except Exception:
        return None


def _history_messages(history: list[dict] | None):
    messages = []
    for item in history or []:
        role, content = item.get("role"), item.get("content", "")
        if role == "user":
            messages.append(ModelRequest(parts=[UserPromptPart(content=content)]))
        elif role == "assistant":
            messages.append(ModelResponse(parts=[TextPart(content=content)]))
    return messages or None


def _profile_context(deps: GenieDeps) -> str:
    """Verified profile defaults for the system prompt (DEC-026).

    Built server-side from the authenticated UserContext — never from
    model or client input — so the model can default to the user's
    diet/allergens/city/budget/address instead of asking for them.
    Backend services still enforce every rule regardless of prompting.
    """
    ctx = deps.user_context
    if ctx.default_budget_paise is None:
        budget = "not set"
    else:
        budget = f"Rs {ctx.default_budget_paise / 100:g}"
    allergens = ", ".join(sorted(ctx.allergens)) or "none"
    address = ctx.address_line or "not set"
    return "\n".join(
        [
            f"- diet: {ctx.diet}",
            f"- allergens: {allergens}",
            f"- city: {ctx.city}",
            f"- default budget: {budget}",
            f"- delivery address: {address}",
        ]
    )


def _fresh_deps(base: GenieDeps) -> GenieDeps:
    return GenieDeps(
        token=base.token,
        user_context=base.user_context,
        tool_timeout_seconds=base.tool_timeout_seconds,
        api_base_url=base.api_base_url,
    )


async def stream_turn(
    deps: GenieDeps,
    prompt: str,
    history: list[dict] | None = None,
    *,
    model=None,
    settings=None,
) -> AsyncIterator[dict]:
    """Run one bounded turn. `model` injects a model instance (tests)."""
    settings = settings or get_settings()
    specs = [model] if model is not None else model_specs(settings)
    yield {"event": "message_start", "data": {}}
    if not specs:
        yield {"event": "error", "data": {"code": "model_not_configured",
                                          "message": "no LLM provider configured"}}
        return

    emitted_content = False
    emitted_text = False
    profile_context = _profile_context(deps)
    turn_started = time.monotonic()
    last_error: Exception | None = None
    for attempt_index, spec in enumerate(specs):
        attempt_deps = _fresh_deps(deps)
        # DEC-021/DEC-022: orchestrator-owned execution record,
        # incremented by the toolset hook itself (agent._process_tool_call).
        # The fallback gate must not rely on deps identity or on stream
        # events having been consumed before a provider error.
        attempt_state: dict = {
            "tools_executed": 0,
            "tool_names": [],
            "tool_fingerprints": set(),
        }
        # DEC-022 fast failover: primary attempt (when a fallback exists)
        # gets a short whole-run budget, a first-event deadline, and no
        # SDK retries; the fallback attempt gets the remaining budget.
        model_settings = None
        if attempt_index == 0 and len(specs) > 1:
            model_settings = {
                "first_event_timeout": settings.genie_first_event_timeout_seconds,
                "max_retries": 0,
            }
        try:
            agent = build_agent(
                build_model(spec, settings),
                settings.mcp_url,
                settings.genie_tool_timeout_seconds,
                state=attempt_state,
                model_settings=model_settings,
                profile_context=profile_context,
            )
        except ModelNotConfigured as exc:
            yield {"event": "error", "data": {"code": "model_not_configured",
                                              "message": str(exc)}}
            return
        final_text: str | None = None
        final_usage: dict | None = None
        stream_handle = None
        total_budget = settings.genie_turn_timeout_seconds
        if attempt_index == 0 and len(specs) > 1:
            attempt_timeout = min(
                settings.genie_primary_timeout_seconds, total_budget
            )
        else:
            attempt_timeout = max(
                total_budget - (time.monotonic() - turn_started), 5.0
            )
        try:
            stream_handle = agent.run_stream_events(
                prompt,
                deps=attempt_deps,
                message_history=_history_messages(history),
                usage_limits=UsageLimits(
                    tool_calls_limit=settings.genie_max_tool_steps,
                    request_limit=settings.genie_max_tool_steps + 2,
                ),
                timeout=attempt_timeout,
            )
            async with stream_handle as events:
                async for event in events:
                    kind = getattr(event, "event_kind", "")
                    if kind == "part_delta" and isinstance(
                        getattr(event, "delta", None), TextPartDelta
                    ):
                        text = event.delta.content_delta
                        if text:
                            emitted_content = True
                            emitted_text = True
                            yield {"event": "text_delta", "data": {"content": text}}
                    elif kind == "function_tool_call":
                        part = event.part
                        emitted_content = True
                        yield {
                            "event": "tool_call_started",
                            "data": {
                                "tool_name": part.tool_name,
                                "tool_call_id": part.tool_call_id,
                                "args": _jsonable(part.args),
                            },
                        }
                    elif kind == "function_tool_result":
                        part = event.part
                        emitted_content = True
                        yield {
                            "event": "tool_call_completed",
                            "data": {
                                "tool_name": getattr(part, "tool_name", None),
                                "tool_call_id": part.tool_call_id,
                                "content": _jsonable(part.content),
                            },
                        }
                    elif kind == "agent_run_result":
                        output = event.result.output
                        final_text = output if isinstance(output, str) else None
                        final_usage = _usage_dict(event.result)
            # attempt finished without raising
            if final_text and not emitted_content:
                yield {"event": "text_delta", "data": {"content": final_text}}
            if attempt_deps.last_preview is not None:
                yield {
                    "event": "approval_required",
                    "data": {
                        "preview": _jsonable(attempt_deps.last_preview),
                        "usage": final_usage,
                    },
                }
            else:
                yield {
                    "event": "message_complete",
                    "data": {"usage": final_usage},
                }
            return
        except Exception as exc:  # provider/transport/usage errors
            last_error = exc
            log.warning("genie_turn_failed", attempt=attempt_index,
                        error_type=type(exc).__name__, error=str(exc))
            if final_usage is None and stream_handle is not None:
                final_usage = _handle_usage(stream_handle)
            # DEC-022 refined gate: redoing read-only tools (search,
            # menu, view cart, track) or a preview (a fresh preview
            # invalidates the old one) is safe; a mutating add/cancel or
            # already-streamed answer text blocks fallback. Any counter
            # signal without tool names also blocks (defensive).
            tool_names = attempt_state.get("tool_names", [])
            usage_tool_calls = (final_usage or {}).get("tool_calls", 0)
            blocked = (
                emitted_text
                or bool(set(tool_names) & {"add_to_cart", "cancel_order",
                                            "set_cart_item_quantity",
                                            "remove_cart_item",
                                            "update_profile_preference"})
                or (attempt_deps.tools_executed > 0 and not tool_names)
                or (usage_tool_calls > 0 and not tool_names)
            )
            can_fallback = attempt_index + 1 < len(specs) and not blocked
            if can_fallback:
                continue
            code = "provider_error"
            if type(exc).__name__ == "UsageLimitExceeded":
                code = "tool_step_limit"
            elif set(tool_names) & {"add_to_cart", "cancel_order",
                                     "set_cart_item_quantity",
                                     "remove_cart_item",
                                     "update_profile_preference"}:
                # DEC-027: provider died after a mutating step; fallback
                # is correctly blocked, but the turn is recoverable by
                # continuing in the next message (cart state persisted).
                code = "provider_error_recoverable"
            yield {"event": "error", "data": {"code": code,
                                              "message": "model provider error",
                                              "usage": final_usage}}
            return
    yield {"event": "error", "data": {"code": "provider_error",
                                      "message": "model provider error"}}
