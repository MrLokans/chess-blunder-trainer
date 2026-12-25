from http import HTTPStatus

"""Tests for system API endpoints."""


def test_get_engine_status_returns_engine_info(app):
    response = app.get("/api/system/engine")
    assert response.status_code == HTTPStatus.OK

    data = response.json()
    assert data["available"] is True
    assert data["name"] == "Stockfish 17"
    assert data["author"] == "Test"
    assert data["path"] == "/usr/bin/stockfish"
