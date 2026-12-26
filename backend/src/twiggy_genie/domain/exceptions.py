"""Service-layer errors, mapped to HTTP/MCP errors by adapters (Phase 6+)."""


class CommerceError(Exception):
    """Base class for expected business-rule failures."""


class NotFoundError(CommerceError):
    """Resource does not exist or is not owned by the caller."""


class RuleViolationError(CommerceError):
    """A deterministic guardrail (diet/allergen/budget/availability) failed."""


class ConflictError(CommerceError):
    """State conflict: stale version, expired/consumed confirmation, replay."""
