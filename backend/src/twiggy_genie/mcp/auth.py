"""MCP token verifier: DB-backed opaque tokens (DEC-005/DEC-014).

The raw bearer token is hashed and looked up in ``auth_tokens``; the
resulting ``AccessToken`` carries the token *hash* (never the raw
value) and the user UUID in ``subject``. Handlers must derive identity
from ``subject`` only -- never from headers or arguments.
"""

from mcp.server.auth.provider import AccessToken, TokenVerifier

from twiggy_genie.auth.tokens import hash_token, is_token_usable, validate_token
from twiggy_genie.db.session import get_session_factory


class DbTokenVerifier(TokenVerifier):
    async def verify_token(self, token: str) -> AccessToken | None:
        if not token:
            return None
        async with get_session_factory()() as session:
            record = await validate_token(session, token)
            if record is None or not is_token_usable(record):
                return None
            return AccessToken(
                token=record.token_hash,
                client_id=str(record.user_id),
                scopes=[],
                expires_at=int(record.expires_at.timestamp()),
                subject=str(record.user_id),
            )
