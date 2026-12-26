import copy
from pathlib import Path

import pytest

from twiggy_genie.catalogue.seeder import dish_row, plan_upserts, restaurant_row
from twiggy_genie.catalogue.validation import (
    load_catalogue,
    rupees_to_paise,
    validate_catalogue,
)

DATASET_DIR = Path(__file__).resolve().parents[3] / "project-docs" / "dataset"


@pytest.fixture(scope="module")
def catalogue():
    return load_catalogue(DATASET_DIR)


def test_real_dataset_is_valid(catalogue):
    restaurants, dishes = catalogue
    result = validate_catalogue(restaurants, dishes)
    assert result.errors == []
    assert result.restaurant_count == 120
    assert result.dish_count == 3000
    assert result.spice_zero_count == 430
    assert result.price_min_rupees == 92
    assert result.price_max_rupees == 706


def test_rupees_to_paise_exact():
    assert rupees_to_paise(343) == 34300
    assert rupees_to_paise("10.50") == 1050
    with pytest.raises(TypeError):
        rupees_to_paise(10.5)  # float money is rejected
    with pytest.raises(ValueError):
        rupees_to_paise("10.505")


def test_duplicate_restaurant_id_rejected(catalogue):
    restaurants, dishes = catalogue
    mutated = copy.deepcopy(restaurants)
    mutated.append(copy.deepcopy(mutated[0]))
    result = validate_catalogue(mutated, dishes)
    assert any("duplicate restaurant id" in e for e in result.errors)


def test_orphan_dish_rejected(catalogue):
    restaurants, dishes = catalogue
    mutated_dishes = copy.deepcopy(dishes)
    mutated_dishes[0]["restaurant_id"] = "R999"
    result = validate_catalogue(restaurants, mutated_dishes)
    assert any("orphan" in e for e in result.errors)


def test_spice_range_and_zero(catalogue):
    restaurants, dishes = catalogue
    for bad in (-1, 6):
        mutated = copy.deepcopy(dishes)
        mutated[0]["spice_level"] = bad
        result = validate_catalogue(restaurants, mutated)
        assert any("spice_level" in e for e in result.errors)
    # zero stays valid and counted
    mutated = copy.deepcopy(dishes)
    mutated[0]["spice_level"] = 0
    result = validate_catalogue(restaurants, mutated)
    assert not any("spice_level" in e for e in result.errors)


def test_unknown_allergen_and_bad_enum_rejected(catalogue):
    restaurants, dishes = catalogue
    mutated = copy.deepcopy(dishes)
    mutated[0]["allergens"] = ["peanut", "peanut"]
    mutated[1]["veg_type"] = "vegan"
    result = validate_catalogue(restaurants, mutated)
    assert any("duplicate allergens" in e for e in result.errors)
    assert any("veg_type" in e for e in result.errors)


def test_plan_upserts_diff():
    existing = {"R001": {"id": "R001", "name": "old"}, "R002": {"id": "R002", "name": "same"}}
    incoming = {"R001": {"id": "R001", "name": "new"}, "R002": {"id": "R002", "name": "same"},
                "R003": {"id": "R003", "name": "insert"}}
    to_insert, to_update, unchanged = plan_upserts(existing, incoming)
    assert set(to_insert) == {"R003"}
    assert set(to_update) == {"R001"}
    assert unchanged == 1


def test_row_conversion_uses_paise(catalogue):
    restaurants, dishes = catalogue
    dish = dish_row(dishes[0])
    assert dish["price_paise"] == dishes[0]["price"] * 100
    assert "price" not in dish
    restaurant = restaurant_row(restaurants[0])
    assert restaurant["id"] == restaurants[0]["id"]
