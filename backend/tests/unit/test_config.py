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
