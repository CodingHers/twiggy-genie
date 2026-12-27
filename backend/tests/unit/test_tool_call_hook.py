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


def test_wu9_picker_skips_unmatched_specific_food():
    """Completion must not auto-add an unrelated dish when the user named
    a specific food no seen dish matches (icecream vs desserts)."""
    from twiggy_genie.genie.orchestrator import _pick_completion_dish

    state = {"dishes_seen": {"D1": {
        "id": "D1", "name": "Gulab Jamun", "restaurant_id": "R9",
        "price_paise": 10000, "prep_minutes": 10,
        "diet_ok": True, "allergen_conflict": False, "allergens": [],
    }}}
    assert _pick_completion_dish("order me icecream under 20 mins", state) is None
    # Generic category requests may still complete with the cheapest safe.
    pick = _pick_completion_dish("a dessert under 150", state)
    assert pick is not None and pick["id"] == "D1"


def test_wu9_picker_respects_eta_cap():
    """ETA cap: restaurant ETA 23 min cannot satisfy "under 20 mins"."""
    from twiggy_genie.genie.orchestrator import _eta_cap_minutes, _pick_completion_dish

    assert _eta_cap_minutes("order ice cream under 20 mins") == 20
    assert _eta_cap_minutes("vegetarian dinner in 30 minutes") == 30
    state = {
        "dishes_seen": {"D1": {
            "id": "D1", "name": "Vanilla Ice Cream", "restaurant_id": "R1",
            "price_paise": 15000, "prep_minutes": 5,
            "diet_ok": True, "allergen_conflict": False, "allergens": [],
        }},
        "restaurant_eta": {"R1": 23},
    }
    assert _pick_completion_dish("order ice cream under 20 mins", state) is None
    assert _pick_completion_dish("order ice cream under 30 mins", state)["id"] == "D1"


def test_hook_tracks_restaurant_eta():
    """Hook records per-restaurant ETA from search results for guards."""
    ctx, deps = _ctx()
    state = {"tools_executed": 0, "tool_names": [], "restaurant_eta": {}}

    async def search_call(name, args):
        return {"result": [{"id": "R1", "eta_minutes": 23, "name": "Dessert Co"}]}

    asyncio.run(_process_tool_call(
        ctx, search_call, "search_restaurants", {"city": "Bengaluru"}, state=state
    ))
    assert state["restaurant_eta"] == {"R1": 23}
    assert state["restaurants_seen"][0]["id"] == "R1"


def test_wu9_eta_guard_text_when_nothing_within_cap():
    """Round 2: every safe option exceeds the ETA cap -> deterministic
    fastest-estimate sentence with closest safe options."""
    from types import SimpleNamespace

    from twiggy_genie.genie.orchestrator import _guard_texts

    ctx = SimpleNamespace(
        allergens=frozenset({"peanut"}), diet="veg", default_budget_paise=None,
    )
    state = {
        "dishes_seen": {"D1": {
            "id": "D1", "name": "Gulab Jamun", "restaurant_id": "R1",
            "price_paise": 18600, "prep_minutes": 10,
            "diet_ok": True, "allergen_conflict": False, "allergens": [],
        }},
        "restaurant_eta": {"R1": 23},
    }
    texts = _guard_texts(
        "order me icecream under 20 mins", state, ctx, "", settled=False)
    assert texts and "within 20 minutes" in texts[0]
    assert "fastest" in texts[0] and "23" in texts[0]
    assert "Gulab Jamun" in texts[0]


def test_bonus_time_context_labels():
    """Bonus time-of-day: hour ranges map to meal-period labels."""
    from datetime import datetime

    from twiggy_genie.genie.orchestrator import _time_context

    assert "morning" in _time_context(datetime(2026, 12, 27, 8, 30))
    assert "afternoon" in _time_context(datetime(2026, 12, 27, 13, 0))
    assert "evening" in _time_context(datetime(2026, 12, 27, 17, 45))
    assert "dinner" in _time_context(datetime(2026, 12, 27, 20, 15))
    assert "late night" in _time_context(datetime(2026, 12, 27, 2, 0))


def test_bonus_weather_label_mapping():
    """Bonus weather: WMO codes map to plain labels, unknown is safe."""
    from twiggy_genie.genie.orchestrator import _weather_label

    assert _weather_label(0) == "clear sky"
    assert _weather_label(61) == "light rain"
    assert _weather_label(95) == "thunderstorms"
    assert _weather_label(999) == "mixed weather"


def test_bonus_profile_context_includes_india_time(monkeypatch):
    """Bonus: every Genie turn's profile block carries India time."""
    from datetime import datetime, timezone
    from types import SimpleNamespace

    import twiggy_genie.genie.orchestrator as orch

    monkeypatch.setattr(
        orch, "_india_now",
        lambda: datetime(2026, 12, 27, 17, 45, tzinfo=timezone.utc),
    )
    ctx = SimpleNamespace(
        diet="veg", allergens=frozenset({"peanut"}), city="Bengaluru",
        default_budget_paise=50000, address_line=None,
    )
    deps = SimpleNamespace(user_context=ctx)
    block = orch._profile_context(deps)
    assert "05:45 PM" in block
    assert "evening" in block


def test_wu9_picker_resolves_ordinal_followup_from_history():
    """Live-observed: turn-2 "add the first one" must complete with the
    first listed dish from the previous assistant reply."""
    from twiggy_genie.genie.orchestrator import _pick_completion_dish

    def dish(did, name, price):
        return {
            "id": did, "name": name, "restaurant_id": "R9",
            "price_paise": price, "prep_minutes": 10,
            "diet_ok": True, "allergen_conflict": False, "allergens": [],
        }

    state = {"dishes_seen": {
        "D1": dish("D1", "Gulab Jamun", 18700),
        "D2": dish("D2", "Fruit Custard", 12400),
        "D3": dish("D3", "Rasmalai", 15600),
    }}
    history = (
        "dessert options:\n- Gulab Jamun — ₹187\n"
        "- Fruit Custard — ₹124\n- Rasmalai — ₹156\n"
        "Would you like to order one of these instead?"
    )
    pick = _pick_completion_dish("add the first one", state, history)
    assert pick is not None and pick["id"] == "D1"
    pick2 = _pick_completion_dish("add the second one", state, history)
    assert pick2 is not None and pick2["id"] == "D2"


def test_hook_captures_preview():
    ctx, deps = _ctx()
    result = asyncio.run(
        _process_tool_call(ctx, _fake_call, "preview_order", {}, state={})
    )
    assert result == {"confirmation_id": "conf-1"}
    assert deps.last_preview == {"confirmation_id": "conf-1"}
