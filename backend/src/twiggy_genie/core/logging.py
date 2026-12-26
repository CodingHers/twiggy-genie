"""Structured logging setup with secret redaction.

Any log event key whose name looks secret-bearing is replaced with
``"***"`` before rendering, so tokens, passwords, API keys, and database
URLs can be passed through logging call sites without leaking values.
"""

import structlog

_SECRET_MARKERS = (
    "token",
    "secret",
    "password",
    "api_key",
    "apikey",
    "authorization",
    "database_url",
    "dsn",
)


def _redact(_logger, _method_name, event_dict):
    for key in list(event_dict):
        lowered = key.lower()
        if any(marker in lowered for marker in _SECRET_MARKERS):
            event_dict[key] = "***"
    return event_dict


def configure_logging() -> None:
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            _redact,
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(0),
        cache_logger_on_first_use=True,
    )
