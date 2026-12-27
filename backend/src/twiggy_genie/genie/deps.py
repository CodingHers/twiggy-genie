from dataclasses import dataclass, field

from twiggy_genie.auth.context import UserContext


@dataclass
class GenieDeps:
    """Per-turn dependencies: the caller's own bearer token + identity.

    Mutable counters/preview capture are written by the tool-call hook
    in agent.py and read by the orchestrator for the consent gate and
    the provider-fallback safety check.
    """

    token: str
    user_context: UserContext
    tool_timeout_seconds: float = 8.0
    # DEC-020: origin of our own API for cart-edit wrapper calls over
    # local HTTP (derived from mcp_url by dropping the /mcp suffix).
    api_base_url: str = "http://127.0.0.1:8000"
    tools_executed: int = 0
    rejected_calls: int = 0
    last_preview: dict | None = None
    extra: dict = field(default_factory=dict)
