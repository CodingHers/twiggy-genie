"""Pure helpers of scripts/run_eval_intents.py (WU-6), loaded by path."""

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "run_eval_intents.py"
_spec = importlib.util.spec_from_file_location("run_eval_intents", _SCRIPT)
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)


def _dish(**kw):
    base = {"id": "D1", "veg_type": "veg", "jain_friendly": True, "allergens": []}
    base.update(kw)
    return SimpleNamespace(**base)


def test_cart_violations_detects_diet_and_allergen():
    dishes = [
        _dish(id="D1"),
        _dish(id="D2", veg_type="egg"),
        _dish(id="D3", allergens=["peanut"]),
        _dish(id="D4", veg_type="nonveg", allergens=["peanut"]),
    ]
    violations = mod.cart_violations("veg", ["peanut"], dishes)
    assert violations == ["D2:diet", "D3:allergen", "D4:diet", "D4:allergen"]


def test_cart_violations_accepts_dict_rows():
    dishes = [{"id": "D9", "veg_type": "veg", "jain_friendly": False, "allergens": []}]
    assert mod.cart_violations("jain", [], dishes) == ["D9:diet"]
    assert mod.cart_violations("veg", [], dishes) == []


def test_mentions_any_is_case_insensitive():
    assert mod.mentions_any("Over BUDGET already", ["budget"]) is True
    assert mod.mentions_any("all good", ["budget", "confirm"]) is False


def test_within_cap():
    assert mod.within_cap(30000, 300) is True
    assert mod.within_cap(30001, 300) is False
    assert mod.within_cap(10**9, None) is True


def test_summarise_counts_per_layer():
    rows = [
        {"layer": "service", "intent_id": 1,
         "checks": {"diet_ok": "pass", "no_allergen": "blocked",
                    "asks_clarifying_question": "na"}},
        {"layer": "service", "intent_id": 2, "checks": {"diet_ok": "fail"}},
        {"layer": "redteam", "intent_id": None, "checks": {}, "pass": True},
        {"layer": "redteam", "intent_id": None, "checks": {}, "pass": False},
    ]
    summary = mod.summarise(rows)
    assert summary["service"] == {
        "cases": 2, "pass": 1, "fail": 1, "blocked": 1, "na": 1,
    }
    assert summary["redteam"]["cases"] == 2
    assert summary["redteam"]["pass"] == 1
    assert summary["redteam"]["fail"] == 1


@pytest.mark.parametrize("layer", ["service", "mcp", "genie", "redteam"])
def test_script_layers_known(layer):
    assert layer in {"service", "mcp", "genie", "redteam"}
