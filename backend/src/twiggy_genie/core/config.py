from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "development"

    database_url: SecretStr

    # DEC-018: provider keys live here (gitignored backend/.env) and are
    # passed explicitly to PydanticAI provider objects. GOOGLE_API_KEY is
    # primary; PydanticAI also accepts the legacy GEMINI_API_KEY name for
    # the same Google key via its own env fallback when this is unset.
    google_api_key: SecretStr | None = None
    groq_api_key: SecretStr | None = None

    llm_model: str | None = None

    # Phase 1A scaffold placeholders. Defaults are not evaluator contract
    # values (see DEC-005/DEC-006); they exist so config validation can be
    # tested before the auth phase implements the real behaviour.
    llm_provider: str | None = None
    eval_token_enabled: bool = False
    token_expiry_minutes: int = 60
    mcp_allowed_hosts: str | None = None
    # MCP AuthSettings values (DEC-014): local defaults; deployed hosts
    # must set these to the public MCP origin at deployment time.
    mcp_issuer_url: str = "http://127.0.0.1:8000"
    mcp_resource_url: str = "http://127.0.0.1:8000/mcp"

    # Genie orchestration (Phase 7, DEC-015; keys wired per DEC-018).
    # Provider/model are env-driven; e.g. primary google:<gemini model>,
    # fallback groq:<groq model>. Keys live only in gitignored .env
    # (GOOGLE_API_KEY, GROQ_API_KEY above).
    llm_fallback_provider: str | None = None
    llm_fallback_model: str | None = None

    # DEC-019 (WU-3): browser session + CORS. Expiry is a working
    # assumption (7 days); CORS origins are an explicit allowlist.
    browser_session_expiry_hours: int = 168
    browser_cookie_name: str = "twiggy_session"
    cors_allowed_origins: str = "http://localhost:5173"
    # DEC-024 (WU-5): when set, the built frontend in this directory is
    # served same-origin (index.html SPA fallback + static assets).
    # Unset (default) = API-only serving as before.
    frontend_dist_dir: str | None = None
    mcp_url: str = "http://127.0.0.1:8000/mcp"
    genie_max_tool_steps: int = 6
    genie_tool_timeout_seconds: float = 8.0
    # DEC-021 (WU-2C): raised from 30s after the 2026-12-27 live smoke,
    # where free-tier Gemini timed out mid-turn on large tool contexts.
    # Still a hard bound per attempt; tool timeouts stay at 8s.
    genie_turn_timeout_seconds: float = 90.0
    # DEC-022 (WU-2D): fast failover — the primary attempt gets a short
    # budget plus a first-event deadline; the fallback gets the remainder
    # of the turn budget. Optional unified thinking effort for Google
    # models (minimal|low|medium|high|xhigh) via LLM_THINKING.
    genie_primary_timeout_seconds: float = 30.0
    genie_first_event_timeout_seconds: float = 12.0
    llm_thinking: str | None = None
    confirmation_ttl_minutes: int = 5  # DEC-006 working assumption, not contract

    # Order simulator (Phase 5, DEC-010 working assumptions, not contract).
    simulator_enabled: bool = True
    simulator_poll_seconds: float = 2.0
    order_accepted_delay_seconds: int = 30
    order_preparing_delay_seconds: int = 60
    order_out_for_delivery_delay_seconds: int = 90
    order_delivered_delay_seconds: int = 120

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()