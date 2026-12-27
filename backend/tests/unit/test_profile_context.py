"""DEC-026: verified profile defaults injected into the system prompt."""

import uuid

from twiggy_genie.auth.context import build_context
from twiggy_genie.genie.deps import GenieDeps
from twiggy_genie.genie.orchestrator import _profile_context


def _deps(**kw):
    defaults = {
        "user_id": uuid.uuid4(),
        "diet": "veg",
        "allergens": ["peanut", "dairy"],
        "city": "Bengaluru",
        "address_line": "MG Road",
        "default_budget_paise": 50000,
        "profile_version": 1,
    }
    defaults.update(kw)
    ctx = build_context(**defaults)
    return GenieDeps(token="dummy", user_context=ctx)


def test_profile_context_lists_verified_defaults():
    text = _profile_context(_deps())
    assert "- diet: veg" in text
    assert "- allergens: dairy, peanut" in text
    assert "- city: Bengaluru" in text
    assert "- default budget: Rs 500" in text
    assert "- delivery address: MG Road" in text


def test_profile_context_marks_unset_fields():
    text = _profile_context(
        _deps(allergens=[], default_budget_paise=None, address_line=None)
    )
    assert "- allergens: none" in text
    assert "- default budget: not set" in text
    assert "- delivery address: not set" in text
