"""Browser session lifecycle (DEC-019).

Raw session ids and CSRF tokens are returned to the caller exactly
once (cookie / login response); only their SHA-256 hashes are stored,
reusing the token-hash helper from auth.tokens.
"""

import secrets
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from twiggy_genie.auth.tokens import hash_token
from twiggy_genie.db.models.browser_auth import BrowserSession


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def create_session(
    session: AsyncSession, user_id: uuid.UUID, *, expiry_hours: int
) -> tuple[str, str, BrowserSession]:
    """Create a session row; returns (raw_id, csrf_token, row). Caller commits."""
    raw_id = secrets.token_urlsafe(32)
    csrf_token = secrets.token_urlsafe(32)
    row = BrowserSession(
        user_id=user_id,
        session_hash=hash_token(raw_id),
        csrf_hash=hash_token(csrf_token),
        expires_at=_now() + timedelta(hours=expiry_hours),
    )
    session.add(row)
    await session.flush()
    return raw_id, csrf_token, row


async def validate_session(
    session: AsyncSession, raw_id: str
) -> BrowserSession | None:
    row = (
        await session.execute(
            select(BrowserSession).where(
                BrowserSession.session_hash == hash_token(raw_id)
            )
        )
    ).scalar_one_or_none()
    if row is None or row.revoked_at is not None or row.expires_at <= _now():
        return None
    return row


async def revoke_session(session: AsyncSession, row: BrowserSession) -> None:
    row.revoked_at = _now()
    await session.flush()
