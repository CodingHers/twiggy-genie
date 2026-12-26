"""Pure order state machine (no I/O).

Lifecycle: PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY ->
DELIVERED. CANCELLED and DELIVERED are terminal. The simulator advances
exactly one step per tick per order, however overdue an order is, so
states can never be jumped.
"""

TRANSITIONS: dict[str, str] = {
    "PLACED": "ACCEPTED",
    "ACCEPTED": "PREPARING",
    "PREPARING": "OUT_FOR_DELIVERY",
    "OUT_FOR_DELIVERY": "DELIVERED",
}
TERMINAL_STATUSES = frozenset({"DELIVERED", "CANCELLED"})
NON_TERMINAL_STATUSES = frozenset(TRANSITIONS)


def next_status(status: str) -> str | None:
    """Successor status, or None for terminal/unknown states."""
    return TRANSITIONS.get(status)


def is_terminal(status: str) -> bool:
    return status in TERMINAL_STATUSES


def delay_after(status_from: str, delays_seconds: dict[str, int]) -> int | None:
    """Seconds to wait in ``status_from`` before advancing, or None if terminal."""
    if status_from not in TRANSITIONS:
        return None
    return delays_seconds[status_from]
