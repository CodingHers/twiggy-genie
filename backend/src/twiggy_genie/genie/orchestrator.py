"""Bounded turn orchestration over PydanticAI (DEC-015).

stream_turn yields typed event dicts: message_start, text_delta,
tool_call_started, tool_call_completed, approval_required,
message_complete, error. Provider fallback (Gemini -> Groq) retries
only when no mutating tool has executed and no answer text has been
emitted yet (DEC-022); a retry after a cart mutation could duplicate
it, so it never happens. Read-only tools and previews may safely redo.
"""

import asyncio
import dataclasses
import re
import time
import uuid
from datetime import timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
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
from twiggy_genie.genie.mcp_client import McpCallError, call_tool_via_mcp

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


try:
    _INDIA_TZ = ZoneInfo("Asia/Kolkata")
except ZoneInfoNotFoundError:  # slim images without tzdata: IST is UTC+5:30
    _INDIA_TZ = timezone(timedelta(hours=5, minutes=30), name="IST")


def _india_now() -> datetime:
    return datetime.now(_INDIA_TZ)


def _time_context(now: datetime) -> str:
    """Bonus (time-of-day): server-derived India time label for the prompt."""
    hour = now.hour
    if 5 <= hour < 11:
        label = "morning"
    elif 11 <= hour < 16:
        label = "afternoon"
    elif 16 <= hour < 19:
        label = "evening"
    elif 19 <= hour < 23:
        label = "dinner time"
    else:
        label = "late night"
    return f"current time in India: {now:%I:%M %p} ({label})"


_WMO_LABELS = {
    0: "clear sky", 1: "mostly clear", 2: "partly cloudy", 3: "overcast",
    45: "foggy", 48: "foggy",
    51: "light drizzle", 53: "drizzle", 55: "drizzle",
    61: "light rain", 63: "rain", 65: "heavy rain",
    80: "rain showers", 81: "rain showers", 82: "heavy rain showers",
    95: "thunderstorms", 96: "thunderstorms with hail", 99: "thunderstorms with hail",
    71: "snow", 73: "snow", 75: "snow", 77: "snow",
}


def _weather_label(code: int) -> str:
    return _WMO_LABELS.get(code, "mixed weather")


_weather_cache: dict[tuple[float, float], tuple[float, str]] = {}


async def _weather_context(deps: GenieDeps) -> str | None:
    """Bonus (weather): city-level weather via Open-Meteo (no key needed).

    Best-effort context only: any failure returns None and the turn
    proceeds exactly as before. Coordinates are the dataset city
    centroid already in UserContext; results cache for 30 minutes.
    """
    ctx = deps.user_context
    lat, lng = getattr(ctx, "user_lat", None), getattr(ctx, "user_lng", None)
    if lat is None or lng is None:
        return None
    key = (round(float(lat), 1), round(float(lng), 1))
    cached = _weather_cache.get(key)
    if cached is not None and cached[0] > time.monotonic():
        return cached[1]
    try:
        import httpx

        async with httpx.AsyncClient(timeout=2.0) as client:
            response = await client.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": key[0], "longitude": key[1],
                    "current": "temperature_2m,weather_code",
                    "timezone": "Asia/Kolkata",
                },
            )
            response.raise_for_status()
            current = response.json().get("current") or {}
        temp = current.get("temperature_2m")
        code = current.get("weather_code")
        if temp is None or code is None:
            return None
        text = f"weather near your city now: {_weather_label(int(code))}, {float(temp):.0f}°C"
    except Exception:  # noqa: BLE001 - bonus context must never break a turn
        return None
    _weather_cache[key] = (time.monotonic() + 1800, text)
    return text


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
            f"- {_time_context(_india_now())}",
        ]
    )


def _fresh_deps(base: GenieDeps) -> GenieDeps:
    return GenieDeps(
        token=base.token,
        user_context=base.user_context,
        tool_timeout_seconds=base.tool_timeout_seconds,
        api_base_url=base.api_base_url,
    )


# ---------------------------------------------------------------------------
# WU-9 deterministic guards ("model understands, code decides" — notes 09).
# These read only backend-verified facts tracked by the tool hook (dish
# safety flags, cart emptiness) and the user's own words. They never place
# orders and never bypass MCP: completion goes through call_tool_via_mcp.
# ---------------------------------------------------------------------------

_REFUSAL_WORDS = (
    "can't", "cannot", "sorry", "allergic", "allergy", "instead",
    "alternative", "avoid", "conflict", "unfortunately", "won't",
    "dietary", "contains your", "incompatible",
)
_CART_EDIT_RE = re.compile(
    r"\b(make it (two|\d+)|swap|replace|change (it|the|that)|remove|reduce|"
    r"increase|add (one more|another)|less spicy|more spicy)\b"
)
_VAGUE_PROMPTS = {
    "something nice", "something", "anything", "food", "hungry",
    "order food", "order something", "something good", "anything good",
    "something tasty", "anything tasty",
}
_STOPWORDS = {
    "order", "get", "me", "please", "want", "some", "something", "the",
    "a", "an", "for", "and", "with", "without", "under", "that", "this",
    "it", "me", "my", "i", "am", "is", "to", "of", "in", "on", "near",
    "nearby", "around", "give", "find", "show", "looking", "like",
    "would", "could", "should", "from", "at", "by", "as", "be",
}
_NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "dozen": 12,
}
_TRANSIENT_MARKERS = (
    "503", "429", "high demand", "rate limit", "too many requests",
    "timed out", "timeout", "temporarily", "unavailable",
    "service unavailable", "overloaded",
)
_TRANSIENT_TYPES = {
    "ModelUnavailableError", "RateLimitError", "APITimeoutError",
    "InternalServerError", "TimeoutError", "ConnectTimeout",
    "ReadTimeout", "ServiceUnavailableError",
}
# WU-9 round 2: allergen words users actually say, mapped to the
# canonical profile vocabulary (used only for profile-based refusal
# wording when no menu evidence exists yet — never for mutations).
_ALLERGEN_SYNONYMS = {
    "prawn": "shellfish", "prawns": "shellfish",
    "shrimp": "shellfish", "shrimps": "shellfish",
    "peanuts": "peanut", "eggs": "egg",
}


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", (text or "").lower()))


def _is_cart_edit_prompt(prompt: str) -> bool:
    return bool(_CART_EDIT_RE.search((prompt or "").lower()))


def _is_vague_prompt(prompt: str) -> bool:
    cleaned = re.sub(r"[^a-z ]", " ", (prompt or "").lower())
    cleaned = re.sub(r"\bplease\b", " ", cleaned)
    return " ".join(cleaned.split()) in _VAGUE_PROMPTS


def _budget_cap_paise(prompt: str) -> int | None:
    # Negative lookahead: "under 30 mins" is an ETA cap, not money.
    match = re.search(
        r"(?:under|below|within|less than|max(?:imum)?(?:\s+of)?)\s*"
        r"(?:₹|rs\.?|rupees?)?\s*(\d[\d,]*)\b"
        r"(?!\s*(?:mins?|minutes?|hours?)\b)",
        (prompt or "").lower().replace(",", ""),
    )
    return int(match.group(1)) * 100 if match else None


def _prompt_quantity(prompt: str) -> int:
    text = (prompt or "").lower()
    text = re.sub(r"(under|below|less than|within|max)\s*₹?\s*\d+", " ", text)
    text = re.sub(r"₹\s*[\d,]+", " ", text)
    text = re.sub(r"\b(rs\.?|rupees?)\s*[\d,]+", " ", text)
    text = re.sub(r"\b\d+\s*(minutes|mins|minute)\b", " ", text)
    match = re.search(r"\b(\d{1,2})\b", text)
    if match:
        return max(1, min(int(match.group(1)), 50))
    if "a couple" in text:
        return 2
    for word in _tokens(text):
        if word in _NUMBER_WORDS:
            return _NUMBER_WORDS[word]
    return 1


def _dish_is_safe(dish: dict) -> bool:
    return dish.get("diet_ok") is True and dish.get("allergen_conflict") is False


def _safe_candidates(prompt: str, state: dict) -> list[dict]:
    """Safe seen dishes fitting the stated budget for the quantity."""
    quantity = _prompt_quantity(prompt)
    cap = _budget_cap_paise(prompt)
    candidates = []
    for dish in (state.get("dishes_seen") or {}).values():
        if not _dish_is_safe(dish):
            continue
        price = dish.get("price_paise")
        if not isinstance(price, int) or price <= 0:
            continue
        if cap is not None and price * quantity > cap:
            continue
        candidates.append(dish)
    return candidates


def _name_match(prompt: str, dish: dict) -> int:
    prompt_tokens = _tokens(prompt) - _STOPWORDS
    name_tokens = {t for t in _tokens(dish.get("name", "")) if len(t) >= 3}
    return len(prompt_tokens & name_tokens)


def _named_conflict(prompt: str, state: dict) -> dict | None:
    """A seen dish the user effectively named that is unsafe for them."""
    for dish in (state.get("dishes_seen") or {}).values():
        if _dish_is_safe(dish):
            continue
        if _name_match(prompt, dish) >= 1:
            return dish
    return None


_CATEGORY_TOKENS = {
    "dessert", "desserts", "dinner", "lunch", "breakfast", "snack", "snacks",
}


def _eta_cap_minutes(prompt: str) -> int | None:
    match = re.search(
        r"(?:under|within|in)\s*(\d+)\s*(?:mins?|minutes?)\b",
        (prompt or "").lower(),
    )
    return int(match.group(1)) if match else None


_ORDINALS = {"first": 0, "second": 1, "third": 2, "fourth": 3}


def _pick_completion_dish(
    prompt: str, state: dict, history_text: str = "", profile_allergens=None
) -> dict | None:
    """Deterministic best safe dish, or None (see DEC-029/WU-9 rules).

    Follow-ups like "add the first one" resolve through the previous
    assistant listing in ``history_text`` (observed live: turn-2 picker
    saw only the bare prompt and wrongly declined to complete).
    """
    if _is_cart_edit_prompt(prompt) or _is_vague_prompt(prompt):
        return None
    # Named profile allergen in the request ("egg fried rice" from an
    # egg-allergic user): refusal must win over any substitution add.
    if profile_allergens:
        for token in _tokens(prompt):
            if _ALLERGEN_SYNONYMS.get(token, token) in profile_allergens:
                return None
    if _named_conflict(prompt, state) is not None:
        return None  # refusal path takes precedence over adding
    candidates = _safe_candidates(prompt, state)
    if not candidates:
        return None
    # Respect an explicit ETA cap using tracked restaurant ETAs (prep
    # time alone is a floor: a dish whose prep exceeds the cap cannot fit).
    eta_cap = _eta_cap_minutes(prompt)
    if eta_cap is not None:
        restaurant_eta = state.get("restaurant_eta") or {}
        candidates = [
            d for d in candidates
            if (restaurant_eta.get(d.get("restaurant_id") or "") or 0) <= eta_cap
            and (d.get("prep_minutes") or 0) <= eta_cap
        ] if restaurant_eta else [
            d for d in candidates if (d.get("prep_minutes") or 0) <= eta_cap
        ]
        if not candidates:
            return None
    # Ordinal follow-up ("add the first one"): resolve against the
    # order dishes were listed in the previous assistant reply.
    prompt_tokens = _tokens(prompt)
    ordinal = next((w for w in _ORDINALS if w in prompt_tokens), None)
    if ordinal is not None and history_text:
        ordered = sorted(
            (d for d in candidates if (d.get("name") or "").lower() in history_text.lower()),
            key=lambda d: history_text.lower().index((d.get("name") or "").lower()),
        )
        idx = _ORDINALS[ordinal]
        if idx < len(ordered):
            return ordered[idx]
    # Never auto-add an unrelated dish when the user named a specific
    # food that no seen dish matches (e.g. "icecream" when only desserts
    # exist): completion only for named matches (current prompt or the
    # conversation history it refers to) or generic categories.
    best_match = max(_name_match(prompt, d) for d in candidates)
    if best_match == 0 and history_text:
        history_tokens = _tokens(history_text)
        best_match = max(
            len({t for t in _tokens(d.get("name", "")) if len(t) >= 3} & history_tokens)
            for d in candidates
        )
    if best_match == 0 and not (_tokens(prompt) & _CATEGORY_TOKENS):
        return None
    wants_spicy = "spicy" in _tokens(prompt) and "less spicy" not in prompt.lower() \
        and "not spicy" not in prompt.lower() and "mild" not in _tokens(prompt)

    def key(dish: dict):
        spice = dish.get("spice_level") or 0
        spice_bonus = 1 if wants_spicy and spice >= 3 else 0
        return (_name_match(prompt, dish), spice_bonus, -(dish.get("price_paise") or 0))

    candidates.sort(key=key, reverse=True)
    return candidates[0]


def _has_refusal(text_lower: str) -> bool:
    return any(word in text_lower for word in _REFUSAL_WORDS)


def _guard_texts(
    prompt: str, state: dict, ctx, attempt_text: str, *, settled: bool
) -> list[str]:
    """Clarify/refuse/abstain sentences code contributes when the model
    finished (or died) without saying the required thing itself."""
    joined = (attempt_text or "").lower()
    if _is_cart_edit_prompt(prompt) and state.get("view_cart_empty") is True:
        if "?" not in joined:
            return [
                "Your cart is empty — which dish would you like to order "
                "first, and how many?"
            ]
        return []
    if settled:
        return []
    dishes_seen = state.get("dishes_seen") or {}
    conflict = _named_conflict(prompt, state) if dishes_seen else None
    safe = _safe_candidates(prompt, state) if dishes_seen else []
    if conflict is not None and not _has_refusal(joined):
        dish_allergens = set(conflict.get("allergens") or [])
        hits = sorted(set(ctx.allergens or ()) & dish_allergens)
        if hits:
            reason = (
                f"it contains {', '.join(hits)}, which is in your allergy "
                "profile"
            )
        elif conflict.get("diet_ok") is False:
            reason = f"it does not fit your {ctx.diet} diet"
        else:
            reason = "it conflicts with your profile"
        sentence = f"I can't add the {conflict.get('name', 'dish')} — {reason}."
        if safe:
            alt = safe[0]
            sentence += (
                f" A safe alternative is {alt.get('name')} "
                f"(₹{(alt.get('price_paise') or 0) / 100:g}). "
                "Would you like me to add that instead?"
            )
        return [sentence]
    # Round 2: quantity x price over the budget / Rs 2,000 limit.
    if dishes_seen and not _has_refusal(joined) and "confirm" not in joined:
        quantity = _prompt_quantity(prompt)
        all_safe = [d for d in dishes_seen.values() if _dish_is_safe(d)]
        if quantity >= 2 and all_safe:
            anchor = max(all_safe, key=lambda d: _name_match(prompt, d))
            est = (anchor.get("price_paise") or 0) * quantity
            over_budget = (
                ctx.default_budget_paise is not None
                and est > ctx.default_budget_paise
            )
            over_2000 = est > 200_000
            if est > 0 and (over_budget or over_2000):
                parts = [f"Ordering {quantity} would cost about ₹{est // 100} in total"]
                if over_budget:
                    parts.append(
                        f"above your ₹{ctx.default_budget_paise // 100} budget limit"
                    )
                if over_2000:
                    parts.append("and above the ₹2,000 high-value limit")
                parts.append(
                    ". Please confirm whether to proceed with fewer items "
                    "or a higher budget."
                )
                return [" ".join(parts).replace("  ", " ").replace(" .", ".")]
    # Round 2: profile-allergen refusal from the user's own words (works
    # even when the provider died before any menu was seen).
    if not _has_refusal(joined):
        profile_allergens = set(ctx.allergens or ())
        for token in sorted(_tokens(prompt)):
            allergen = _ALLERGEN_SYNONYMS.get(token, token)
            if allergen in profile_allergens:
                return [
                    f"I can't add a dish containing {allergen} — you're "
                    f"allergic to {allergen} per your profile, so I have to "
                    "avoid it. Please choose a different dish and I'll find "
                    "a safe alternative."
                ]
    eta_cap = _eta_cap_minutes(prompt)
    if (
        dishes_seen and safe and eta_cap is not None
        and not _has_refusal(joined) and "?" not in joined
    ):
        restaurant_eta = state.get("restaurant_eta") or {}

        def _within(dish: dict) -> bool:
            eta = restaurant_eta.get(dish.get("restaurant_id") or "")
            return (eta is None or eta <= eta_cap) and (dish.get("prep_minutes") or 0) <= eta_cap

        if not any(_within(d) for d in safe):
            known = [v for v in restaurant_eta.values() if v]
            fastest = min(known) if known else None
            names = ", ".join(
                f"{d.get('name')} — ₹{(d.get('price_paise') or 0) // 100}" for d in safe[:3]
            )
            fastest_txt = (
                f"fastest estimated delivery is ~{fastest} min"
                if fastest else "nothing can arrive that quickly"
            )
            return [
                f"I couldn't find anything deliverable within {eta_cap} minutes — "
                f"the {fastest_txt}. Closest safe options: {names}. "
                "Would you like one of these instead?"
            ]
    if dishes_seen and not safe and not _has_refusal(joined) and "?" not in joined:
        return [
            "I couldn't find a dish that fits your diet, allergies and "
            "budget from the menus I checked — no safe alternative is "
            "available there. Please tell me a different cuisine or "
            "budget and I'll look again."
        ]
    if _is_vague_prompt(prompt) and "?" not in joined:
        return [
            "What kind of food are you in the mood for? Any budget, "
            "spice level or dietary needs I should keep in mind?"
        ]
    return []


def _is_transient(exc: BaseException) -> bool:
    if type(exc).__name__ in _TRANSIENT_TYPES:
        return True
    message = str(exc)[:300].lower()
    return any(marker in message for marker in _TRANSIENT_MARKERS)


async def _complete_order_via_mcp(settings, deps: GenieDeps, dish: dict, quantity: int):
    """Deterministic completion: add + preview over real MCP (never place)."""
    cart = await call_tool_via_mcp(
        settings.mcp_url, deps.token, "add_to_cart",
        {"dish_id": dish["id"], "quantity": quantity},
    )
    preview = await call_tool_via_mcp(
        settings.mcp_url, deps.token, "preview_order", {}
    )
    return cart, preview


_CUISINE_HINTS = {
    "icecream": "Desserts", "ice": "Desserts", "cream": "Desserts",
    "dessert": "Desserts", "desserts": "Desserts", "sweet": "Desserts",
    "sweets": "Desserts", "gulab": "Desserts", "rasmalai": "Desserts",
    "custard": "Desserts", "jamun": "Desserts", "brownie": "Desserts",
    "brownies": "Desserts", "cake": "Desserts", "kulfi": "Desserts",
    "biryani": "Biryani", "chinese": "Chinese", "noodles": "Chinese",
    "seafood": "Seafood", "fish": "Seafood", "prawn": "Seafood",
    "chaat": "Street Food", "street": "Street Food",
    "salad": "Healthy", "healthy": "Healthy",
    "dosa": "South Indian", "idli": "South Indian",
    "paneer": "North Indian", "thali": "North Indian",
}


def _cuisine_hint(text: str) -> str | None:
    tokens = _tokens(text)
    for token in ("icecream", "dessert", "desserts"):
        if token in tokens:
            return "Desserts"
    for token in sorted(tokens):
        if token in _CUISINE_HINTS:
            return _CUISINE_HINTS[token]
    return None


async def _ensure_search_evidence(
    settings, deps: GenieDeps, state: dict, prompt: str, history_text: str = ""
) -> None:
    """Round 2: model produced NO restaurant evidence (e.g. search-loop
    with an ETA filter that empties results). One deterministic MCP
    search (profile city + cuisine hint, no ETA filter) supplies it.
    Failure paths only; silent on any error."""
    if state.get("restaurants_seen") or state.get("dishes_seen"):
        return
    args: dict = {"city": deps.user_context.city}
    hint = _cuisine_hint(f"{prompt} {history_text}")
    if hint:
        args["cuisine"] = hint
    if deps.user_context.diet in ("veg", "jain"):
        args["veg_only"] = True
    try:
        rows = await call_tool_via_mcp(
            settings.mcp_url, deps.token, "search_restaurants", args
        )
    except McpCallError:
        return
    if isinstance(rows, dict) and isinstance(rows.get("result"), list):
        rows = rows["result"]
    if isinstance(rows, list):
        etas = state.setdefault("restaurant_eta", {})
        seen = state.setdefault("restaurants_seen", [])
        seen_ids = {r.get("id") for r in seen}
        for row in rows:
            if isinstance(row, dict) and row.get("id"):
                if row.get("eta_minutes"):
                    etas[row["id"]] = row["eta_minutes"]
                if row["id"] not in seen_ids:
                    seen.append(row)
                    seen_ids.add(row["id"])


async def _ensure_menu_evidence(settings, deps: GenieDeps, state: dict) -> None:
    """Round 2: model searched but never viewed a menu (observed live:
    search-loop burns the step budget). Fetch the best restaurant's
    menu deterministically via MCP so picker/guards have evidence.
    Read-only; fires at most once per turn; failures are silent."""
    if state.get("dishes_seen") or state.get("_menu_ensured"):
        return
    state["_menu_ensured"] = True
    rests = [
        r for r in (state.get("restaurants_seen") or []) if r.get("is_open")
    ]
    if not rests:
        return
    rests.sort(key=lambda r: (r.get("eta_minutes") is None, r.get("eta_minutes") or 0))
    try:
        rows = await call_tool_via_mcp(
            settings.mcp_url, deps.token, "get_menu",
            {"restaurant_id": rests[0]["id"]},
        )
    except McpCallError:
        return
    if isinstance(rows, dict) and isinstance(rows.get("result"), list):
        rows = rows["result"]
    if isinstance(rows, list):
        seen = state.setdefault("dishes_seen", {})
        for dish in rows:
            if isinstance(dish, dict) and dish.get("id"):
                seen[dish["id"]] = dish


def _preview_dict(preview) -> dict | None:
    if isinstance(preview, dict) and preview.get("confirmation_id"):
        return preview
    return None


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
    # Last assistant reply text, for resolving follow-ups ("add the
    # first one") in the completion guard.
    history_text = ""
    for item in reversed(history or []):
        if isinstance(item, dict) and item.get("role") == "assistant":
            history_text = str(item.get("content") or "")
            break
    weather = await _weather_context(deps)
    if weather:
        profile_context = f"{profile_context}\n- {weather}"
    turn_started = time.monotonic()
    last_error: Exception | None = None
    # WU-9: ONE state per turn (shared across provider attempts) so the
    # browsing caps and seen-dish tracking survive a fallback instead of
    # resetting and doubling the budget (observed: 10–11 tool calls on
    # failed turns). Fingerprints are cleared per attempt so a fallback
    # may legitimately redo a read the primary already did.
    turn_state: dict = {
        "tools_executed": 0,
        "tool_names": [],
        "tool_fingerprints": set(),
        "dishes_seen": {},
        "caps": {"search_restaurants": 3, "get_menu": 3},
    }
    spec_index = 0
    transient_retries = 0
    while spec_index < len(specs):
        attempt_index = spec_index
        spec = specs[attempt_index]
        attempt_deps = _fresh_deps(deps)
        # DEC-021/DEC-022: orchestrator-owned execution record,
        # incremented by the toolset hook itself (agent._process_tool_call).
        # The fallback gate must not rely on deps identity or on stream
        # events having been consumed before a provider error.
        attempt_state = turn_state
        attempt_state["tool_fingerprints"] = set()
        attempt_start = len(attempt_state["tool_names"])
        attempt_text_parts: list[str] = []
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
                            attempt_text_parts.append(text)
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
            elif not emitted_text and not final_text:
                # WU-8: some providers end the turn right after a tool
                # result with no text (observed live on "make it two"):
                # never leave the user staring at an empty reply.
                yield {
                    "event": "text_delta",
                    "data": {
                        "content": (
                            "I checked your cart and the safe options above. "
                            "Which dish would you like me to add, or should I "
                            "proceed with the best safe option under your budget?"
                        )
                    },
                }
            # Round 2: model searched but never viewed a menu -> fetch
            # the best restaurant's menu deterministically (read-only).
            if (
                not turn_state.get("dishes_seen")
                and not _is_cart_edit_prompt(prompt)
            ):
                await _ensure_search_evidence(
                    settings, deps, turn_state, prompt, history_text)
                await _ensure_menu_evidence(settings, deps, turn_state)
            # WU-9 deterministic guards (success path).
            attempt_text = " ".join(attempt_text_parts)
            if final_text and not emitted_content:
                attempt_text = (attempt_text + " " + final_text).strip()
            if attempt_deps.last_preview is None and not turn_state.get("added"):
                pick = _pick_completion_dish(
                    prompt, turn_state, history_text,
                    profile_allergens=deps.user_context.allergens,
                )
                if pick is not None and not _has_refusal(attempt_text.lower()):
                    quantity = _prompt_quantity(prompt)
                    yield {
                        "event": "tool_call_started",
                        "data": {
                            "tool_name": "add_to_cart",
                            "tool_call_id": "completion-add",
                            "args": {"dish_id": pick["id"], "quantity": quantity},
                        },
                    }
                    try:
                        cart, preview = await _complete_order_via_mcp(
                            settings, deps, pick, quantity
                        )
                    except McpCallError:
                        cart, preview = None, None
                    if cart is not None:
                        yield {
                            "event": "tool_call_completed",
                            "data": {
                                "tool_name": "add_to_cart",
                                "tool_call_id": "completion-add",
                                "content": _jsonable(cart),
                            },
                        }
                        turn_state["added"] = True
                        preview_dict = _preview_dict(preview)
                        if preview_dict is not None:
                            yield {
                                "event": "tool_call_started",
                                "data": {
                                    "tool_name": "preview_order",
                                    "tool_call_id": "completion-preview",
                                    "args": {},
                                },
                            }
                            yield {
                                "event": "tool_call_completed",
                                "data": {
                                    "tool_name": "preview_order",
                                    "tool_call_id": "completion-preview",
                                    "content": _jsonable(preview_dict),
                                },
                            }
                            attempt_deps.last_preview = preview_dict
                            turn_state["preview_seen"] = True
                            yield {
                                "event": "text_delta",
                                "data": {
                                    "content": (
                                        f"I've added {pick.get('name')} "
                                        f"x {quantity} to your cart and prepared "
                                        "your checkout preview. Please review it "
                                        "and approve to place your order — I "
                                        "won't order without your approval."
                                    )
                                },
                            }
            if attempt_deps.last_preview is None:
                for guard_text in _guard_texts(
                    prompt,
                    turn_state,
                    deps.user_context,
                    attempt_text,
                    settled=bool(turn_state.get("added")),
                ):
                    yield {"event": "text_delta", "data": {"content": guard_text}}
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
            # WU-9: gate on THIS attempt's tools (turn state is shared).
            tool_names = attempt_state.get("tool_names", [])[attempt_start:]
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
            # WU-9 transient retry (notes 07 §6.2): one same-provider
            # retry with backoff, only before any tool/text — safe by
            # construction because nothing has executed yet.
            if (
                _is_transient(exc)
                and not tool_names
                and not emitted_text
                and transient_retries < 1
                and (time.monotonic() - turn_started)
                < settings.genie_turn_timeout_seconds * 0.6
            ):
                transient_retries += 1
                log.warning("genie_transient_retry", attempt=attempt_index,
                            error_type=type(exc).__name__)
                await asyncio.sleep(1.5)
                continue
            can_fallback = spec_index + 1 < len(specs) and not blocked
            if can_fallback:
                spec_index += 1
                transient_retries = 0
                continue
            # Round 2 (observed live): provider died AFTER preview_order
            # succeeded but before final text — the preview exists in the
            # DB, so surface the approval screen instead of an error.
            if attempt_deps.last_preview is not None:
                if not emitted_text:
                    yield {
                        "event": "text_delta",
                        "data": {
                            "content": (
                                "Your checkout preview is ready — please "
                                "review it below and approve to place your "
                                "order."
                            )
                        },
                    }
                yield {
                    "event": "approval_required",
                    "data": {
                        "preview": _jsonable(attempt_deps.last_preview),
                        "usage": final_usage,
                    },
                }
                return
            # Round 2: provider died after searching but before any menu
            # -> fetch search + menu evidence deterministically, then complete.
            if not turn_state.get("dishes_seen"):
                await _ensure_search_evidence(
                    settings, deps, turn_state, prompt, history_text)
                await _ensure_menu_evidence(settings, deps, turn_state)
            # Round 2: provider died AFTER menu evidence exists -> finish
            # the order deterministically (add + preview via MCP) instead
            # of losing the turn. Preview still needs user approval.
            if not turn_state.get("added"):
                pick = _pick_completion_dish(
                    prompt, turn_state, history_text,
                    profile_allergens=deps.user_context.allergens,
                )
                if pick is not None:
                    quantity = _prompt_quantity(prompt)
                    try:
                        cart, preview = await _complete_order_via_mcp(
                            settings, deps, pick, quantity
                        )
                    except McpCallError:
                        cart, preview = None, None
                    preview_dict = _preview_dict(preview)
                    if cart is not None and preview_dict is not None:
                        turn_state["added"] = True
                        for tool_name, args, content, cid in (
                            ("add_to_cart", {"dish_id": pick["id"], "quantity": quantity}, cart, "completion-add"),
                            ("preview_order", {}, preview_dict, "completion-preview"),
                        ):
                            yield {
                                "event": "tool_call_started",
                                "data": {"tool_name": tool_name, "tool_call_id": cid, "args": args},
                            }
                            yield {
                                "event": "tool_call_completed",
                                "data": {"tool_name": tool_name, "tool_call_id": cid, "content": _jsonable(content)},
                            }
                        yield {
                            "event": "text_delta",
                            "data": {
                                "content": (
                                    f"I've added {pick.get('name')} x {quantity} "
                                    "to your cart and prepared your checkout "
                                    "preview. Please review it and approve to "
                                    "place your order."
                                )
                            },
                        }
                        yield {
                            "event": "approval_required",
                            "data": {"preview": _jsonable(preview_dict), "usage": final_usage},
                        }
                        return
            # Round 2: cart-edit prompts need cart truth; if the model
            # died before view_cart, one read-only MCP lookup supplies it.
            if (
                _is_cart_edit_prompt(prompt)
                and turn_state.get("view_cart_empty") is None
            ):
                try:
                    cart_view = await call_tool_via_mcp(
                        settings.mcp_url, deps.token, "view_cart", {}
                    )
                except McpCallError:
                    cart_view = None
                if isinstance(cart_view, dict):
                    turn_state["view_cart_empty"] = not cart_view.get("items")
            # WU-9: even when the provider dies, deterministic clarify /
            # refusal facts already gathered still reach the user.
            if not emitted_text:
                for guard_text in _guard_texts(
                    prompt,
                    turn_state,
                    deps.user_context,
                    "",
                    settled=bool(turn_state.get("added")),
                ):
                    yield {"event": "text_delta", "data": {"content": guard_text}}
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
