"""Tests for demo mode middleware and configuration."""

from __future__ import annotations

from http import HTTPStatus
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from blunder_tutor.web.config import AppConfig, DataConfig, EngineConfig
from tests.helpers.engine import make_test_client


@pytest.fixture
def demo_config(db_path: Path) -> AppConfig:
    return AppConfig(
        username="testuser",
        engine_path="/usr/bin/stockfish",
        engine=EngineConfig(path="/usr/bin/stockfish", depth=10, time_limit=1.0),
        data=DataConfig(
            db_path=db_path,
            template_dir=Path(__file__).parent.parent / "templates",
        ),
        demo_mode=True,
    )


@pytest.fixture
def demo_app(demo_config: AppConfig):
    yield from make_test_client(demo_config)


BLOCKED_ENDPOINTS = [
    ("POST", "/api/import/start"),
    ("POST", "/api/analysis/start"),
    ("POST", "/api/analysis/stop/123"),
    ("DELETE", "/api/jobs/123"),
    ("POST", "/api/backfill-phases/start"),
    ("POST", "/api/backfill-eco/start"),
    ("POST", "/api/backfill-tactics/start"),
    ("POST", "/api/settings"),
    ("POST", "/api/settings/board"),
    ("POST", "/api/settings/board/reset"),
    ("POST", "/api/settings/theme/reset"),
    ("POST", "/api/settings/features"),
    ("DELETE", "/api/data/all"),
    ("POST", "/api/cache/clear"),
]


@pytest.mark.parametrize("method,path", BLOCKED_ENDPOINTS)
def test_demo_mode_blocks_mutations(demo_app: TestClient, method: str, path: str):
    response = demo_app.request(method, path)
    assert response.status_code == HTTPStatus.FORBIDDEN
    body = response.json()
    assert body["error"] == "demo_mode"


def test_demo_mode_allows_get_endpoints(demo_app: TestClient):
    response = demo_app.get("/api/jobs/html")
    assert response.status_code != HTTPStatus.FORBIDDEN


def test_demo_mode_allows_locale_change(demo_app: TestClient):
    response = demo_app.post("/api/settings/locale", json={"locale": "ru"})
    assert response.status_code != HTTPStatus.FORBIDDEN


def test_demo_mode_allows_setup_complete(demo_app: TestClient):
    # The new SetupApp flow flips this flag after creating profiles in
    # the in-memory demo repo. Blocking it would leave the demo trapped
    # on /setup forever once a visitor "completes" setup.
    response = demo_app.post("/api/setup/complete", json={})
    assert response.status_code != HTTPStatus.FORBIDDEN


def test_normal_mode_allows_mutations(app: TestClient):
    response = app.post("/api/settings", json={})
    # May return 422 (validation error) but NOT 403
    assert response.status_code != HTTPStatus.FORBIDDEN


def test_demo_mode_skips_setup_redirect(demo_app: TestClient):
    response = demo_app.get("/", follow_redirects=False)
    # Should NOT redirect to /setup
    assert (
        response.status_code != HTTPStatus.SEE_OTHER
        or "/setup" not in response.headers.get("location", "")
    )


def test_demo_banner_present_in_html(demo_app: TestClient):
    response = demo_app.get("/")
    assert "demo-banner" in response.text


@pytest.mark.parametrize(
    "path",
    [
        "/",
        "/dashboard",
        "/import",
        "/starred",
        "/settings",
        "/traps",
        "/management",
        "/profiles",
        "/game/abc",
    ],
)
def test_demo_banner_rendered_once(demo_app: TestClient, path: str):
    response = demo_app.get(path)
    assert response.status_code == HTTPStatus.OK
    assert response.text.count('class="demo-banner"') == 1


def test_normal_mode_no_demo_banner(app: TestClient):
    response = app.get("/", follow_redirects=False)
    if response.status_code == HTTPStatus.OK:
        assert "demo-banner" not in response.text
