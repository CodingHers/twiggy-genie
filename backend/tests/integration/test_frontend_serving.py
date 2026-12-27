"""Same-origin frontend serving (DEC-024).

The catch-all is registered before the MCP gateway mount, so these
tests pin the precedence contract: SPA/assets served, API routes and
/mcp delegation untouched, plain 404 when no dist is configured.
"""

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from twiggy_genie.core.config import get_settings
from twiggy_genie.db.session import reset_engine
from twiggy_genie.main import app

INDEX_HTML = '<html><body><div id="root">spa-marker</div></body></html>'
APP_JS = "console.log('asset-marker');"


@pytest.fixture()
def dist_dir(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text(INDEX_HTML)
    (tmp_path / "assets" / "app.js").write_text(APP_JS)
    return tmp_path


@pytest.fixture()
def client_with_dist(monkeypatch, dist_dir):
    monkeypatch.setenv("FRONTEND_DIST_DIR", str(dist_dir))
    get_settings.cache_clear()
    reset_engine()
    with TestClient(app) as client:
        yield client
    get_settings.cache_clear()
    reset_engine()


@pytest.fixture()
def client_without_dist(monkeypatch):
    monkeypatch.delenv("FRONTEND_DIST_DIR", raising=False)
    get_settings.cache_clear()
    reset_engine()
    with TestClient(app) as client:
        yield client
    get_settings.cache_clear()
    reset_engine()


def test_spa_route_serves_index_for_html_accept(client_with_dist):
    response = client_with_dist.get(
        "/login", headers={"Accept": "text/html,application/xhtml+xml"}
    )
    assert response.status_code == 200
    assert "spa-marker" in response.text


def test_root_serves_index(client_with_dist):
    response = client_with_dist.get("/", headers={"Accept": "text/html"})
    assert response.status_code == 200
    assert "spa-marker" in response.text


def test_static_asset_served(client_with_dist):
    response = client_with_dist.get("/assets/app.js")
    assert response.status_code == 200
    assert "asset-marker" in response.text


def test_api_route_not_swallowed(client_with_dist):
    # Unauthenticated API call must hit the API (401), never the SPA.
    response = client_with_dist.get("/api/cart")
    assert response.status_code == 401
    assert "spa-marker" not in response.text


def test_mcp_path_delegated_not_swallowed(client_with_dist):
    response = client_with_dist.get("/mcp")
    assert "spa-marker" not in response.text
    assert response.status_code != 200


def test_no_dist_configured_is_404(client_without_dist):
    response = client_without_dist.get(
        "/", headers={"Accept": "text/html"}
    )
    assert response.status_code == 404


def test_non_html_accept_without_asset_is_404(client_with_dist):
    response = client_with_dist.get(
        "/some/route", headers={"Accept": "application/json"}
    )
    assert response.status_code == 404
    assert "spa-marker" not in response.text
