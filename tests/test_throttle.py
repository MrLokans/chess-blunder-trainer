from __future__ import annotations

from http import HTTPStatus
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from blunder_tutor.web.config import AppConfig, DataConfig, EngineConfig, ThrottleConfig
from tests.conftest import stub_puzzles
from tests.helpers.engine import make_test_client

SUBMIT_PAYLOAD = {"move": "e2e4", "game_id": "g1", "ply": 1}


@pytest.fixture
def throttled_config(db_path: Path) -> AppConfig:
    return AppConfig(
        username="testuser",
        engine_path="/usr/bin/stockfish",
        engine=EngineConfig(path="/usr/bin/stockfish", depth=10, time_limit=1.0),
        data=DataConfig(
            db_path=db_path,
            template_dir=Path(__file__).parent.parent / "templates",
        ),
        demo_mode=True,
        throttle=ThrottleConfig(engine_requests=3, engine_window_seconds=60),
    )


@pytest.fixture
def throttled_app(throttled_config: AppConfig):
    yield from make_test_client(throttled_config)


def test_throttle_returns_429_after_limit(throttled_app: TestClient):

    for _ in range(3):
        resp = throttled_app.post("/api/submit", json=SUBMIT_PAYLOAD)
        assert resp.status_code != HTTPStatus.TOO_MANY_REQUESTS

    resp = throttled_app.post("/api/submit", json=SUBMIT_PAYLOAD)
    assert resp.status_code == HTTPStatus.TOO_MANY_REQUESTS


def test_throttle_shared_across_engine_endpoints(throttled_app: TestClient):
    for _ in range(3):
        throttled_app.post("/api/submit", json=SUBMIT_PAYLOAD)

    resp = throttled_app.get("/api/puzzle")
    assert resp.status_code == HTTPStatus.TOO_MANY_REQUESTS


def test_throttle_adds_rate_limit_headers(throttled_app: TestClient):
    with stub_puzzles(throttled_app):
        resp = throttled_app.post("/api/submit", json=SUBMIT_PAYLOAD)
    assert resp.status_code == HTTPStatus.OK
    assert "x-ratelimit-limit" in resp.headers
    assert "x-ratelimit-remaining" in resp.headers


def test_normal_mode_no_throttle(app: TestClient):
    for _ in range(10):
        resp = app.post("/api/submit", json=SUBMIT_PAYLOAD)
        assert resp.status_code != HTTPStatus.TOO_MANY_REQUESTS


def test_spoofed_forwarded_for_does_not_reset_bucket(throttled_app: TestClient):
    for i in range(3):
        throttled_app.post(
            "/api/submit",
            json=SUBMIT_PAYLOAD,
            headers={"X-Forwarded-For": f"10.0.0.{i}"},
        )

    resp = throttled_app.post(
        "/api/submit", json=SUBMIT_PAYLOAD, headers={"X-Forwarded-For": "10.0.0.99"}
    )
    assert resp.status_code == HTTPStatus.TOO_MANY_REQUESTS
