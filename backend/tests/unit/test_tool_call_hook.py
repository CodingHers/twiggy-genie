"""DEC-021 hook counters: the orchestrator-owned state counter must move
even though it is independent of deps identity and stream events."""

import asyncio
from types import SimpleNamespace

from twiggy_genie.genie.agent import _process_tool_call
from twiggy_genie.genie.deps import GenieDeps


def _ctx():
    deps = GenieDeps(token="dummy", user_context=None)
    return SimpleNamespace(deps=deps), deps


async def _fake_call(name, args):
    return {"confirmation_id": "conf-1"} if name == "preview_order" else "ok"


def test_hook_increments_state_and_deps_counters():
    ctx, deps = _ctx()
    state = {"tools_executed": 0}
    result = asyncio.run(
        _process_tool_call(
            ctx, _fake_call, "search_restaurants", {"city": "Pune"}, state=state
        )
    )
    assert result == "ok"
    assert state["tools_executed"] == 1
    assert state["tool_names"] == ["search_restaurants"]
    assert deps.tools_executed == 1


def test_hook_rejection_does_not_count_as_execution():
    ctx, deps = _ctx()
    state = {"tools_executed": 0}
    result = asyncio.run(
        _process_tool_call(
            ctx, _fake_call, "place_order", {"confirmation_id": "x"}, state=state
        )
    )
    assert "not available" in result.return_value["error"]
    assert state["tools_executed"] == 0
    assert deps.tools_executed == 0
    assert deps.rejected_calls == 1


def test_hook_captures_preview():
    ctx, deps = _ctx()
    result = asyncio.run(
        _process_tool_call(ctx, _fake_call, "preview_order", {}, state={})
    )
    assert result == {"confirmation_id": "conf-1"}
    assert deps.last_preview == {"confirmation_id": "conf-1"}
