import pytest
from pydantic import ValidationError

from twiggy_genie.core.config import Settings, get_settings

DUMMY_URL = "postgresql+psycopg://user:dummy-password@localhost:5432/twiggy_genie"


@pytest.fixture(autouse=True)
def _clear_settings_cache():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_missing_database_url_fails_safely(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_dummy_database_url_loads(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", DUMMY_URL)
    settings = Settings(_env_file=None)
    assert settings.database_url.get_secret_value() == DUMMY_URL


def test_secret_is_masked_in_repr(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", DUMMY_URL)
    settings = Settings(_env_file=None)
    assert "dummy-password" not in repr(settings.database_url)


def test_eval_token_disabled_by_default(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", DUMMY_URL)
    settings = Settings(_env_file=None)
    assert settings.eval_token_enabled is False


def test_provider_key_settings_parse_and_mask(monkeypatch):
    # DEC-018: keys arrive via Settings (env/.env), never printed in repr.
    monkeypatch.setenv("DATABASE_URL", DUMMY_URL)
    monkeypatch.setenv("GOOGLE_API_KEY", "dummy-google-key")
    monkeypatch.setenv("GROQ_API_KEY", "dummy-groq-key")
    settings = Settings(_env_file=None)
    assert settings.google_api_key.get_secret_value() == "dummy-google-key"
    assert settings.groq_api_key.get_secret_value() == "dummy-groq-key"
    assert "dummy-google-key" not in repr(settings.google_api_key)
    assert "dummy-groq-key" not in repr(settings.groq_api_key)


def test_fast_failover_defaults_and_thinking_env(monkeypatch):
    # DEC-022 defaults: 30s primary budget, 12s first-event deadline.
    monkeypatch.setenv("DATABASE_URL", DUMMY_URL)
    monkeypatch.setenv("LLM_THINKING", "minimal")
    settings = Settings(_env_file=None)
    assert settings.genie_primary_timeout_seconds == 30.0
    assert settings.genie_first_event_timeout_seconds == 12.0
    assert settings.genie_turn_timeout_seconds == 90.0
    assert settings.llm_thinking == "minimal"


def test_provider_keys_default_to_none(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", DUMMY_URL)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    settings = Settings(_env_file=None)
    assert settings.google_api_key is None
    assert settings.groq_api_key is None
