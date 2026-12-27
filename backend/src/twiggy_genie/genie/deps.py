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
    tools_executed: int = 0
    rejected_calls: int = 0
    last_preview: dict | None = None
    extra: dict = field(default_factory=dict)
