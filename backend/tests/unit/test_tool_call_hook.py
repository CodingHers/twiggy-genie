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


def test_hook_blocks_duplicate_calls_within_a_turn():
    ctx, deps = _ctx()
    state = {"tools_executed": 0, "tool_names": []}
    calls: list[str] = []

    async def counting_call(name, args):
        calls.append(name)
        return "ok"

    first = asyncio.run(_process_tool_call(
        ctx, counting_call, "search_restaurants", {"city": "Pune"}, state=state
    ))
    second = asyncio.run(_process_tool_call(
        ctx, counting_call, "search_restaurants", {"city": "Pune"}, state=state
    ))
    # Same call as a JSON string (provider quirk) is also a duplicate.
    third = asyncio.run(_process_tool_call(
        ctx, counting_call, "search_restaurants", '{"city": "Pune"}', state=state
    ))
    assert first == "ok"
    assert "duplicate" in second.return_value["error"]
    assert "duplicate" in third.return_value["error"]
    assert calls == ["search_restaurants"]
    assert state["tools_executed"] == 1


def test_hook_caps_browsing_tools_per_turn():
    ctx, deps = _ctx()
    state = {"tools_executed": 0, "tool_names": []}
    calls: list[str] = []

    async def counting_call(name, args):
        calls.append(name)
        return "ok"

    for city in ("Pune", "Mumbai"):
        result = asyncio.run(_process_tool_call(
            ctx, counting_call, "search_restaurants", {"city": city}, state=state
        ))
        assert result == "ok"
    third = asyncio.run(_process_tool_call(
        ctx, counting_call, "search_restaurants", {"city": "Delhi"}, state=state
    ))
    assert "already called 2 times" in third.return_value["error"]
    assert calls == ["search_restaurants", "search_restaurants"]


def test_hook_captures_preview():
    ctx, deps = _ctx()
    result = asyncio.run(
        _process_tool_call(ctx, _fake_call, "preview_order", {}, state={})
    )
    assert result == {"confirmation_id": "conf-1"}
    assert deps.last_preview == {"confirmation_id": "conf-1"}
