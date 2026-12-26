"""POST /api/eval/token -- evaluator token issuance (gated, DEC-005).

Disabled by default (``eval_token_enabled=false``): while disabled the
endpoint responds 404 so it cannot be used as a public account-minting
endpoint. Rate limiting here is a simple in-memory per-IP window --
correct for a single-process MVP, not a distributed limiter.
"""

import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

from twiggy_genie.api.schemas.auth import EvalTokenRequest, EvalTokenResponse
from twiggy_genie.auth.tokens import issue_token
from twiggy_genie.catalogue.validation import rupees_to_paise
from twiggy_genie.core.config import get_settings
from twiggy_genie.db.models.user import User, UserProfile
from twiggy_genie.db.session import get_session_factory

RATE_LIMIT = 60  # requests per window per IP (ARCH §15.2 proposal)
RATE_WINDOW_SECONDS = 60

_hits: dict[str, deque[float]] = defaultdict(deque)


def _rate_limited(client_ip: str) -> bool:
    now = time.monotonic()
    bucket = _hits[client_ip]
    while bucket and bucket[0] <= now - RATE_WINDOW_SECONDS:
        bucket.popleft()
    if len(bucket) >= RATE_LIMIT:
        return True
    bucket.append(now)
    return False


async def eval_token(payload: EvalTokenRequest, request: Request) -> EvalTokenResponse:
    try:
        settings = get_settings()
    except Exception:
        settings = None
    if settings is None or not settings.eval_token_enabled:
        raise HTTPException(status_code=404, detail="not found")

    client_ip = request.client.host if request.client else "unknown"
    if _rate_limited(client_ip):
        raise HTTPException(status_code=429, detail="rate limit exceeded")

    async with get_session_factory()() as session:
        user = User(is_eval=True)
        session.add(user)
        await session.flush()
        session.add(
            UserProfile(
                user_id=user.id,
                diet=payload.diet,
                allergens=list(payload.allergens),
                city=payload.city,
                default_budget_paise=(
                    rupees_to_paise(payload.budget) if payload.budget is not None else None
                ),
            )
        )
        await session.flush()
        raw_token = await issue_token(session, user.id, settings.token_expiry_minutes)
        await session.commit()
    return EvalTokenResponse(token=raw_token)
