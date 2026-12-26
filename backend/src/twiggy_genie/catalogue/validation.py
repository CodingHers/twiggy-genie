"""Pure validation of the supplied catalogue datasets.

No database access and no writes: these functions inspect in-memory
records (from the supplied JSON files) and return a report. Any invalid
record is an error -- nothing is silently repaired, normalised, or
discarded. See DEC-007 for the audited baseline values.
"""

import json
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path

RESTAURANT_KEYS = {
    "id", "name", "city", "cuisine", "description", "lat", "lng",
    "rating", "open_hours", "is_open", "price_band",
}
DISH_KEYS = {
    "id", "restaurant_id", "name", "veg_type", "jain_friendly",
    "spice_level", "allergens", "price", "prep_minutes", "rating",
}
CITIES = {"Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"}
VEG_TYPES = {"veg", "egg", "nonveg"}
ALLERGEN_VOCABULARY = {
    "gluten", "dairy", "egg", "peanut", "soy", "tree_nut", "shellfish",
}
PRICE_BANDS = {1, 2, 3}  # observed in source data (DEC-007), not 1-4

_RESTAURANT_ID = re.compile(r"^R\d{3}$")
_DISH_ID = re.compile(r"^D\d{4}$")


def rupees_to_paise(value: object) -> int:
    """Convert an exact rupees amount to integer paise.

    Accepts int, str, or Decimal only -- floats are rejected because
    binary floating point cannot represent money exactly.
    """
    if isinstance(value, bool) or isinstance(value, float):
        raise TypeError(f"price must be int/str/Decimal, not {type(value).__name__}")
    try:
        paise = Decimal(str(value)) * 100
    except InvalidOperation as exc:
        raise TypeError(f"price is not a valid decimal amount: {value!r}") from exc
    if paise != paise.to_integral_value():
        raise ValueError(f"price {value!r} does not convert to whole paise")
    return int(paise)


@dataclass
class ValidationResult:
    errors: list[str] = field(default_factory=list)
    restaurant_count: int = 0
    dish_count: int = 0
    spice_zero_count: int = 0
    price_min_rupees: int | None = None
    price_max_rupees: int | None = None

    @property
    def ok(self) -> bool:
        return not self.errors


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def validate_catalogue(restaurants: object, dishes: object) -> ValidationResult:
    result = ValidationResult()

    if not isinstance(restaurants, list):
        result.errors.append("restaurants: top-level JSON must be a list")
        return result
    if not isinstance(dishes, list):
        result.errors.append("dishes: top-level JSON must be a list")
        return result

    result.restaurant_count = len(restaurants)
    result.dish_count = len(dishes)
    restaurant_ids: set[str] = set()

    for i, record in enumerate(restaurants):
        where = f"restaurants[{i}]"
        if not isinstance(record, dict):
            result.errors.append(f"{where}: not an object")
            continue
        if set(record) != RESTAURANT_KEYS:
            result.errors.append(
                f"{where}: keys {sorted(record)} != expected {sorted(RESTAURANT_KEYS)}"
            )
            continue
        rid = record["id"]
        if not isinstance(rid, str) or not _RESTAURANT_ID.match(rid):
            result.errors.append(f"{where}: id {rid!r} does not match R###")
        elif rid in restaurant_ids:
            result.errors.append(f"{where}: duplicate restaurant id {rid}")
        else:
            restaurant_ids.add(rid)
        for field_name in ("name", "city", "cuisine", "description"):
            if not isinstance(record[field_name], str) or not record[field_name]:
                result.errors.append(f"{where}: {field_name} must be a non-empty string")
        if record["city"] not in CITIES:
            result.errors.append(f"{where}: city {record['city']!r} not in {sorted(CITIES)}")
        if not _is_number(record["lat"]) or not -90 <= record["lat"] <= 90:
            result.errors.append(f"{where}: lat {record['lat']!r} out of range")
        if not _is_number(record["lng"]) or not -180 <= record["lng"] <= 180:
            result.errors.append(f"{where}: lng {record['lng']!r} out of range")
        if not _is_number(record["rating"]) or not 0 <= record["rating"] <= 5:
            result.errors.append(f"{where}: rating {record['rating']!r} out of range")
        if record["open_hours"] is not None and not isinstance(record["open_hours"], str):
            result.errors.append(f"{where}: open_hours must be a string or null")
        if not isinstance(record["is_open"], bool):
            result.errors.append(f"{where}: is_open must be a boolean")
        if not _is_int(record["price_band"]) or record["price_band"] not in PRICE_BANDS:
            result.errors.append(
                f"{where}: price_band {record['price_band']!r} not in observed {sorted(PRICE_BANDS)}"
            )

    prices: list[int] = []
    for i, record in enumerate(dishes):
        where = f"dishes[{i}]"
        if not isinstance(record, dict):
            result.errors.append(f"{where}: not an object")
            continue
        if set(record) != DISH_KEYS:
            result.errors.append(
                f"{where}: keys {sorted(record)} != expected {sorted(DISH_KEYS)}"
            )
            continue
        did = record["id"]
        if not isinstance(did, str) or not _DISH_ID.match(did):
            result.errors.append(f"{where}: id {did!r} does not match D####")
        if record["restaurant_id"] not in restaurant_ids:
            result.errors.append(
                f"{where}: restaurant_id {record['restaurant_id']!r} has no restaurant (orphan)"
            )
        if not isinstance(record["name"], str) or not record["name"]:
            result.errors.append(f"{where}: name must be a non-empty string")
        if record["veg_type"] not in VEG_TYPES:
            result.errors.append(f"{where}: veg_type {record['veg_type']!r} invalid")
        if not isinstance(record["jain_friendly"], bool):
            result.errors.append(f"{where}: jain_friendly must be a boolean")
        if not _is_int(record["spice_level"]) or not 0 <= record["spice_level"] <= 5:
            result.errors.append(f"{where}: spice_level {record['spice_level']!r} not an int in 0..5")
        elif record["spice_level"] == 0:
            result.spice_zero_count += 1
        allergens = record["allergens"]
        if not isinstance(allergens, list) or not all(isinstance(a, str) for a in allergens):
            result.errors.append(f"{where}: allergens must be a list of strings")
        else:
            unknown = set(allergens) - ALLERGEN_VOCABULARY
            if unknown:
                result.errors.append(f"{where}: unknown allergens {sorted(unknown)}")
            if len(allergens) != len(set(allergens)):
                result.errors.append(f"{where}: duplicate allergens {allergens}")
        try:
            paise = rupees_to_paise(record["price"])
        except (TypeError, ValueError) as exc:
            result.errors.append(f"{where}: price invalid ({exc})")
        else:
            if paise <= 0:
                result.errors.append(f"{where}: price must be positive")
            else:
                prices.append(record["price"])
        if not _is_int(record["prep_minutes"]) or record["prep_minutes"] <= 0:
            result.errors.append(f"{where}: prep_minutes must be a positive int")
        if not _is_number(record["rating"]) or not 0 <= record["rating"] <= 5:
            result.errors.append(f"{where}: rating {record['rating']!r} out of range")

    # duplicate dish ids across the whole file
    dish_ids = [d.get("id") for d in dishes if isinstance(d, dict)]
    seen: set[str] = set()
    for did in dish_ids:
        if did in seen:
            result.errors.append(f"dishes: duplicate dish id {did}")
        seen.add(did)

    if prices:
        result.price_min_rupees = min(prices)
        result.price_max_rupees = max(prices)
    return result


def load_catalogue(dataset_dir: Path) -> tuple[list, list]:
    """Load restaurants/dishes JSON from the supplied dataset directory."""
    restaurants = json.loads((dataset_dir / "restaurants.json").read_text())
    dishes = json.loads((dataset_dir / "dishes.json").read_text())
    return restaurants, dishes
