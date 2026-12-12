import asyncio
from http import HTTPStatus

import pytest

from blunder_tutor.web.api._settings_schemas import DEFAULT_THEME
from tests.helpers.settings import write_settings

"""Tests for settings and stats API endpoints."""


def test_get_settings_returns_defaults(app):
    response = app.get("/api/settings")
    assert response.status_code == HTTPStatus.OK

    data = response.json()
    assert data["auto_sync"] is False
    assert data["sync_interval"] == 24
    assert data["max_games"] == 100
    assert data["auto_analyze"] is True
    assert data["spaced_repetition_days"] == 30


def test_post_settings_persists_and_get_retrieves(app):
    response = app.post(
        "/api/settings",
        json={
            "auto_sync": True,
            "sync_interval": 6,
            "max_games": 2000,
            "auto_analyze": False,
            "spaced_repetition_days": 14,
        },
    )
    assert response.status_code == HTTPStatus.OK

    response = app.get("/api/settings")
    assert response.status_code == HTTPStatus.OK

    data = response.json()
    assert data["auto_sync"] is True
    assert data["sync_interval"] == 6
    assert data["max_games"] == 2000
    assert data["auto_analyze"] is False
    assert data["spaced_repetition_days"] == 14


def test_get_features_returns_all_defaults_true(app):
    response = app.get("/api/settings/features")
    assert response.status_code == HTTPStatus.OK
    data = response.json()
    assert "features" in data
    assert data["features"]["page.dashboard"] is True
    assert data["features"]["trainer.tactics"] is True


class TestThemeSettings:
    def test_omits_legacy_dark_preset(self, app):
        response = app.get("/api/settings/theme/presets")
        assert response.status_code == HTTPStatus.OK
        assert "dark" not in {preset["id"] for preset in response.json()["presets"]}

    def test_defaults_match_theme(self, app):
        response = app.get("/api/settings/theme")
        assert response.status_code == HTTPStatus.OK
        assert response.json() == dict(DEFAULT_THEME)

    @pytest.mark.parametrize("color", ["blue", "#123", "#gg0000", "#12345678"])
    def test_rejects_invalid_color(self, app, color):
        response = app.post(
            "/api/settings",
            json={"theme": {"primary": color}},
        )
        assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY

    @pytest.mark.parametrize("color", ["blue", "#123", ""])
    def test_falls_back_when_a_stored_color_predates_validation(
        self, app, db_path, color
    ):
        asyncio.run(write_settings(db_path, theme_primary=color))

        response = app.get("/api/settings/theme")

        assert response.status_code == HTTPStatus.OK
        assert response.json()["primary"] == DEFAULT_THEME["primary"]


def test_post_features_persists(app):
    response = app.post(
        "/api/settings/features",
        json={"features": {"page.dashboard": False, "trainer.threats": False}},
    )
    assert response.status_code == HTTPStatus.OK

    response = app.get("/api/settings/features")
    data = response.json()
    assert data["features"]["page.dashboard"] is False
    assert data["features"]["trainer.threats"] is False
    assert data["features"]["page.management"] is True


def test_post_features_toggle_back(app):
    app.post(
        "/api/settings/features",
        json={"features": {"dashboard.heatmap": False}},
    )
    app.post(
        "/api/settings/features",
        json={"features": {"dashboard.heatmap": True}},
    )
    response = app.get("/api/settings/features")
    assert response.json()["features"]["dashboard.heatmap"] is True


class TestSetupComplete:
    def test_marks_setup_completed(self, app):
        response = app.post("/api/setup/complete", json={})
        assert response.status_code == HTTPStatus.OK
        assert response.json() == {"success": True}

    def test_idempotent_on_repeated_calls(self, app):
        first = app.post("/api/setup/complete", json={})
        second = app.post("/api/setup/complete", json={})
        assert first.status_code == HTTPStatus.OK
        assert second.status_code == HTTPStatus.OK
