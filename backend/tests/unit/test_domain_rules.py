import pytest

from twiggy_genie.domain.rules import (
    allergen_conflict,
    compute_totals,
    diet_allows,
    effective_max_total_paise,
    estimate_eta,
    is_high_value,
    is_orderable,
    within_budget,
)


@pytest.mark.parametrize(
    "diet,veg_type,jain,expected",
    [
        # veg: veg only
        ("veg", "veg", True, True),
        ("veg", "veg", False, True),
        ("veg", "egg", False, False),
        ("veg", "nonveg", False, False),
        # jain: veg AND jain_friendly (egg never, even if flagged)
        ("jain", "veg", True, True),
        ("jain", "veg", False, False),
        ("jain", "egg", True, False),
        ("jain", "nonveg", False, False),
        # eggetarian (DEC-002): veg + egg, not nonveg
        ("eggetarian", "veg", False, True),
        ("eggetarian", "egg", False, True),
        ("eggetarian", "nonveg", False, False),
        # nonveg: any known type
        ("nonveg", "veg", False, True),
        ("nonveg", "egg", False, True),
        ("nonveg", "nonveg", False, True),
        # unknown values are conservative
        ("vegan", "veg", True, False),
        ("veg", "vegan", True, False),
        ("", "veg", True, False),
    ],
)
def test_diet_matrix(diet, veg_type, jain, expected):
    assert diet_allows(diet, veg_type, jain) is expected


def test_allergen_conflict():
    assert allergen_conflict(["peanut"], ["peanut", "dairy"]) is True
    assert allergen_conflict(["peanut"], ["dairy"]) is False
    assert allergen_conflict([], ["peanut"]) is False
    assert allergen_conflict(["peanut"], []) is False
    assert allergen_conflict(None, None) is False


def test_is_orderable_uses_flag_only():
    assert is_orderable(True) is True
    assert is_orderable(False) is False


def test_compute_totals_integer_paise():
    totals = compute_totals([(34300, 2), (15000, 1)])
    assert totals.subtotal_paise == 83600
    assert totals.fee_paise == 0
    assert totals.tax_paise == 0
    assert totals.total_paise == 83600
    assert compute_totals([]).total_paise == 0


@pytest.mark.parametrize(
    "lines",
    [[(100, 0)], [(100, -1)], [(-5, 1)], [(10.5, 1)], [(100, True)]],
)
def test_compute_totals_rejects_bad_lines(lines):
    with pytest.raises(ValueError):
        compute_totals(lines)


def test_high_value_boundary():
    assert is_high_value(200_000) is False  # exactly Rs 2,000 is not above
    assert is_high_value(200_001) is True
    assert is_high_value(199_999) is False


def test_within_budget():
    assert within_budget(50000, 50000) is True
    assert within_budget(50001, 50000) is False
    assert within_budget(10**12, None) is True


def test_effective_max_total_paise_is_stricter_of_both_caps():
    # DEC-017 hard cap: explicit preview maximum and profile budget.
    assert effective_max_total_paise(None, None) is None
    assert effective_max_total_paise(30000, None) == 30000
    assert effective_max_total_paise(None, 50000) == 50000
    assert effective_max_total_paise(30000, 50000) == 30000
    assert effective_max_total_paise(60000, 50000) == 50000


def test_eta_prep_only_without_coordinates():
    eta = estimate_eta(15, 13.0, 77.0, None, None)
    assert eta.travel_unavailable is True
    assert eta.travel_minutes is None
    assert eta.eta_minutes == 15


def test_eta_same_location_zero_travel():
    eta = estimate_eta(10, 13.0, 77.0, 13.0, 77.0)
    assert eta.travel_unavailable is False
    assert eta.travel_minutes == 0
    assert eta.eta_minutes == 10


def test_eta_partial_coordinates_unavailable():
    eta = estimate_eta(10, 13.0, None, 12.9, 77.5)
    assert eta.travel_unavailable is True
    assert eta.eta_minutes == 10


@pytest.mark.parametrize("prep", [0, -1, True, 1.5])
def test_eta_rejects_bad_prep(prep):
    with pytest.raises(ValueError):
        estimate_eta(prep, 13.0, 77.0, 13.0, 77.0)


def test_eta_rejects_out_of_range_coordinates():
    with pytest.raises(ValueError):
        estimate_eta(10, 999.0, 77.0, 13.0, 77.0)


def test_eta_basis_labels_travel_source():
    # DEC-017: default trusted coordinates, explicit proxy label honoured,
    # and missing coordinates always relabel as travel_unavailable.
    assert estimate_eta(10, 13.0, 77.0, 13.0, 77.0).basis == "user_coordinates"
    proxy = estimate_eta(
        10, 13.0, 77.0, 13.1, 77.1, basis="city_centroid_proxy"
    )
    assert proxy.basis == "city_centroid_proxy"
    assert proxy.travel_unavailable is False
    missing = estimate_eta(10, 13.0, 77.0, None, None, basis="city_centroid_proxy")
    assert missing.basis == "travel_unavailable"
