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


def test_hook_caps_come_from_turn_state_when_provided():
    """WU-9: orchestrator-provided per-turn caps (3) replace the default
    per-attempt caps (2) so fallback attempts share one budget."""
    ctx, deps = _ctx()
    state = {
        "tools_executed": 0,
        "tool_names": [],
        "caps": {"search_restaurants": 3, "get_menu": 3},
    }
    calls: list[str] = []

    async def counting_call(name, args):
        calls.append(name)
        return "ok"

    for city in ("Pune", "Mumbai", "Delhi"):
        result = asyncio.run(_process_tool_call(
            ctx, counting_call, "search_restaurants", {"city": city}, state=state
        ))
        assert result == "ok"
    fourth = asyncio.run(_process_tool_call(
        ctx, counting_call, "search_restaurants", {"city": "Chennai"}, state=state
    ))
    assert "already called 3 times" in fourth.return_value["error"]
    assert len(calls) == 3


def test_hook_tracks_seen_dishes_and_empty_cart():
    """WU-9: hook records backend-verified menu dishes and cart
    emptiness into state for the orchestrator guards."""
    ctx, deps = _ctx()
    state = {"tools_executed": 0, "tool_names": [], "dishes_seen": {}}

    async def menu_call(name, args):
        return {"result": [
            {"id": "D0001", "name": "Mysore Masala Dosa",
             "diet_ok": True, "allergen_conflict": False, "price_paise": 34300},
        ]}

    asyncio.run(_process_tool_call(
        ctx, menu_call, "get_menu", {"restaurant_id": "R001"}, state=state
    ))
    assert state["dishes_seen"]["D0001"]["name"] == "Mysore Masala Dosa"

    async def cart_call(name, args):
        return {"items": []}

    asyncio.run(_process_tool_call(ctx, cart_call, "view_cart", {}, state=state))
    assert state["view_cart_empty"] is True


def test_wu9_round2_profile_allergen_guard_without_menu():
    """Round 2: provider died before any menu; the user's own words +
    verified profile allergens still produce a refusal sentence."""
    from types import SimpleNamespace

    from twiggy_genie.genie.orchestrator import _guard_texts

    ctx = SimpleNamespace(
        allergens=frozenset({"shellfish"}), diet="nonveg",
        default_budget_paise=None,
    )
    texts = _guard_texts("I want prawn curry", {}, ctx, "", settled=False)
    assert texts and "shellfish" in texts[0]
    assert "allergic" in texts[0]
    assert "can't" in texts[0]


def test_wu9_round2_budget_quantity_guard():
    """Round 2: 10 x dish over the Rs 400 profile budget -> confirm text
    mentioning the estimated total, budget and confirmation."""
    from types import SimpleNamespace

    from twiggy_genie.genie.orchestrator import _guard_texts

    ctx = SimpleNamespace(
        allergens=frozenset(), diet="veg", default_budget_paise=40000,
    )
    state = {"dishes_seen": {"D1": {
        "id": "D1", "name": "Paneer Biryani", "price_paise": 25000,
        "diet_ok": True, "allergen_conflict": False, "allergens": [],
    }}}
    texts = _guard_texts(
        "order 10 paneer biryanis for the office", state, ctx, "done",
        settled=False,
    )
    assert texts and "above" in texts[0] and "budget" in texts[0]
    assert "confirm" in texts[0].lower()


def test_hook_captures_preview():
    ctx, deps = _ctx()
    result = asyncio.run(
        _process_tool_call(ctx, _fake_call, "preview_order", {}, state={})
    )
    assert result == {"confirmation_id": "conf-1"}
    assert deps.last_preview == {"confirmation_id": "conf-1"}
