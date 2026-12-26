import pytest
from fastapi.testclient import TestClient

from twiggy_genie.core.config import get_settings
from twiggy_genie.db.session import reset_engine
from twiggy_genie.main import app


@pytest.fixture(autouse=True)
def _no_database_configured(monkeypatch, tmp_path):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    # Settings reads ".env" relative to cwd; run from an empty dir so a
    # developer's real backend/.env cannot leak into these tests.
    monkeypatch.chdir(tmp_path)
    get_settings.cache_clear()
    reset_engine()
    yield
    get_settings.cache_clear()
    reset_engine()


def test_health_ok_without_database():
    with TestClient(app) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "twiggy-genie"}


def test_ready_reports_not_configured_without_database():
    with TestClient(app) as client:
        response = client.get("/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "not_ready", "database": "not_configured"}
