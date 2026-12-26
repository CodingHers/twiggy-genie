"""Validate the supplied catalogue JSON (read-only).

Usage (from backend/):
    uv run python scripts/validate_dataset.py [--dataset-dir PATH]
Exits 1 if any validation error is found.
"""

import argparse
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from twiggy_genie.catalogue.validation import load_catalogue, validate_catalogue

DEFAULT_DATASET_DIR = (
    Path(__file__).resolve().parents[2] / "project-docs" / "dataset"
)


def csv_id_mismatches(dataset_dir: Path, restaurants: list, dishes: list) -> list[str]:
    """Cross-check JSON IDs against the CSV files (counts + ID sets)."""
    errors = []
    for filename, records in (("restaurants.csv", restaurants), ("dishes.csv", dishes)):
        path = dataset_dir / filename
        if not path.is_file():
            errors.append(f"{filename}: missing")
            continue
        with path.open(newline="") as handle:
            csv_ids = {row["id"] for row in csv.DictReader(handle)}
        json_ids = {r["id"] for r in records}
        if csv_ids != json_ids:
            errors.append(
                f"{filename}: ID set differs from JSON "
                f"(csv-only={sorted(csv_ids - json_ids)[:5]}, "
                f"json-only={sorted(json_ids - csv_ids)[:5]})"
            )
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-dir", type=Path, default=DEFAULT_DATASET_DIR)
    args = parser.parse_args()

    restaurants, dishes = load_catalogue(args.dataset_dir)
    result = validate_catalogue(restaurants, dishes)
    errors = list(result.errors) + csv_id_mismatches(
        args.dataset_dir, restaurants, dishes
    )

    print(f"restaurants: {result.restaurant_count}")
    print(f"dishes:      {result.dish_count}")
    print(f"spice_zero:  {result.spice_zero_count}")
    print(f"price_range: Rs {result.price_min_rupees}-{result.price_max_rupees}")
    if errors:
        print(f"INVALID ({len(errors)} error(s)):")
        for error in errors[:20]:
            print(f"  - {error}")
        return 1
    print("VALID: no errors (JSON and CSV id sets agree)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
