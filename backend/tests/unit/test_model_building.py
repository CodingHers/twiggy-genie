"""DEC-018 model construction: provider-object keys, offline-safe.

Verified against pydantic-ai 2.84.0: GoogleModel/GroqModel take no
``api_key`` parameter -- the key goes on GoogleProvider/GroqProvider.
Construction with a dummy key makes no network call (DocsExplorer +
installed-package inspection, 2026-12-27).
"""

import pytest

from twiggy_genie.core.config import Settings
from twiggy_genie.genie.agent import ModelNotConfigured, build_model

DUMMY_URL = "postgresql+psycopg://user:dummy-password@localhost:5432/twiggy_genie"


def _settings(monkeypatch, **kwargs):
    monkeypatch.setenv("DATABASE_URL", DUMMY_URL)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    return Settings(_env_file=None, **kwargs)


def test_google_model_builds_with_settings_key(monkeypatch):
    from pydantic_ai.models.google import GoogleModel

    settings = _settings(monkeypatch, google_api_key="dummy-google-key")
    model = build_model("google:gemini-3.8-flash", settings)
    assert isinstance(model, GoogleModel)


def test_groq_model_builds_with_settings_key(monkeypatch):
    from pydantic_ai.models.groq import GroqModel

    settings = _settings(monkeypatch, groq_api_key="dummy-groq-key")
    model = build_model("groq:openai/gpt-oss-120b", settings)
    assert isinstance(model, GroqModel)


def test_google_model_builds_with_env_fallback_key(monkeypatch):
    from pydantic_ai.models.google import GoogleModel

    settings = _settings(monkeypatch)
    monkeypatch.setenv("GOOGLE_API_KEY", "dummy-env-key")
    model = build_model("google:gemini-3.8-flash", settings)
    assert isinstance(model, GoogleModel)


def test_missing_keys_raise_not_configured(monkeypatch):
    settings = _settings(monkeypatch)
    with pytest.raises(ModelNotConfigured, match="GOOGLE_API_KEY"):
        build_model("google:gemini-3.8-flash", settings)
    with pytest.raises(ModelNotConfigured, match="GROQ_API_KEY"):
        build_model("groq:openai/gpt-oss-120b", settings)


def test_google_thinking_setting_applies_and_validates(monkeypatch):
    from pydantic_ai.models.google import GoogleModel

    settings = _settings(
        monkeypatch, google_api_key="dummy-google-key", llm_thinking="minimal"
    )
    model = build_model("google:gemini-helium", settings)
    assert isinstance(model, GoogleModel)
    bad = _settings(
        monkeypatch, google_api_key="dummy-google-key", llm_thinking="turbo"
    )
    with pytest.raises(ModelNotConfigured, match="LLM_THINKING"):
        build_model("google:gemini-helium", bad)


def test_unknown_provider_and_non_string_specs_pass_through(monkeypatch):
    settings = _settings(monkeypatch)
    assert build_model("openai:gpt-example", settings) == "openai:gpt-example"
    sentinel = object()
    assert build_model(sentinel, settings) is sentinel
