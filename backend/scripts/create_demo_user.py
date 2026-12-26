"""Create a local demo user + profile and print a bearer token once.

Usage (from backend/):
    uv run python scripts/create_demo_user.py [--diet veg] [--city Bengaluru]
        [--budget 500] [--allergens peanut,dairy]

The raw token is printed to YOUR terminal only. It is stored only as a
SHA-256 hash in the database -- never commit it, log it elsewhere, or
share it. Local development use only.
"""

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from twiggy_genie.auth.tokens import issue_token
from twiggy_genie.catalogue.validation import rupees_to_paise
from twiggy_genie.core.config import get_settings
from twiggy_genie.db.models.user import User, UserProfile
from twiggy_genie.db.session import get_session_factory
from twiggy_genie.services.profiles import validate_profile_fields


async def _main(args) -> int:
    allergens = [a.strip() for a in args.allergens.split(",") if a.strip()]
    validate_profile_fields(diet=args.diet, allergens=allergens, city=args.city,
                            default_budget_rupees=args.budget)
    settings = get_settings()
    async with get_session_factory()() as session:
        user = User(is_eval=False)
        session.add(user)
        await session.flush()
        session.add(
            UserProfile(
                user_id=user.id,
                diet=args.diet,
                allergens=allergens,
                city=args.city,
                default_budget_paise=(
                    rupees_to_paise(args.budget) if args.budget is not None else None
                ),
            )
        )
        raw_token = await issue_token(session, user.id, settings.token_expiry_minutes)
        await session.commit()
    print(f"user_id: {user.id}")
    print(f"token (shown once, store it securely): {raw_token}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--diet", default="veg")
    parser.add_argument("--city", default="Bengaluru")
    parser.add_argument("--budget", type=int, default=None, help="rupees, optional")
    parser.add_argument("--allergens", default="", help="comma-separated, optional")
    return asyncio.run(_main(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
