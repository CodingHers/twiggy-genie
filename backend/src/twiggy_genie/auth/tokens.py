"""Opaque bearer tokens: raw value issued once, SHA-256 hash stored."""

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from twiggy_genie.db.models.auth_token import AuthToken


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_token() -> str:
    return secrets.token_urlsafe(32)


def is_token_usable(record: AuthToken, *, now: datetime | None = None) -> bool:
    """Pure expiry/revocation check (unit-testable without a DB)."""
    moment = now or datetime.now(timezone.utc)
    if record.revoked_at is not None:
        return False
    expires_at = record.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    return expires_at > moment


async def issue_token(
    session: AsyncSession, user_id: uuid.UUID, ttl_minutes: int
) -> str:
    """Create a token row; return the raw token exactly once.

    Caller owns the transaction (flush/commit), like other services.
    """
    raw_token = generate_token()
    session.add(
        AuthToken(
            token_hash=hash_token(raw_token),
            user_id=user_id,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=ttl_minutes),
        )
    )
    await session.flush()
    return raw_token


async def validate_token(session: AsyncSession, raw_token: str) -> AuthToken | None:
    if not raw_token:
        return None
    record = await session.get(AuthToken, hash_token(raw_token))
    if record is None or not is_token_usable(record):
        return None
    return record


async def revoke_token(session: AsyncSession, raw_token: str) -> bool:
    record = await session.get(AuthToken, hash_token(raw_token))
    if record is None or record.revoked_at is not None:
        return False
    record.revoked_at = datetime.now(timezone.utc)
    await session.flush()
    return True
