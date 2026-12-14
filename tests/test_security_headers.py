from __future__ import annotations

import argparse as _ap
import os as _os
from http import HTTPStatus
from pathlib import Path

import httpx2
import pytest
from httpx2 import ASGITransport

from blunder_tutor.web.app import create_app
from blunder_tutor.web.config import config_factory
from tests.helpers.auth import TEST_BCRYPT_COST
from tests.helpers.engine import mock_engine_context


async def _client(monkeypatch, tmp_path: Path, auth_mode: str):
    monkeypatch.setenv("STOCKFISH_BINARY", "/fake/stockfish")
    monkeypatch.setenv("DB_PATH", str(tmp_path / "main.sqlite3"))
    monkeypatch.setenv("VITE_DEV", "true")
    monkeypatch.setenv("AUTH_MODE", auth_mode)
    monkeypatch.setenv("ALLOWED_HOSTS", "testserver")
    monkeypatch.delenv("AUTH_COOKIE_SECURE", raising=False)
    if auth_mode == "credentials":
        monkeypatch.setenv("SECRET_KEY", "x" * 64)
        monkeypatch.setenv("AUTH_BCRYPT_COST", str(TEST_BCRYPT_COST))

    ns = _ap.Namespace(engine_path="/fake/stockfish", depth=20)
    config = config_factory(ns, dict(_os.environ))

    with mock_engine_context():
        app = create_app(config)
        async with app.router.lifespan_context(app):
            transport = ASGITransport(app=app)
            async with httpx2.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as client:
                yield client


@pytest.fixture
async def none_mode_client(tmp_path: Path, monkeypatch):
    async for client in _client(monkeypatch, tmp_path, "none"):
        yield client


@pytest.fixture
async def trusted_proxy_client(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AUTH_TRUST_PROXY", "true")
    async for client in _client(monkeypatch, tmp_path, "none"):
        yield client


@pytest.fixture
async def credentials_client(tmp_path: Path, monkeypatch):
    async for client in _client(monkeypatch, tmp_path, "credentials"):
        yield client


def _assert_baseline_headers(response: httpx2.Response) -> None:
    assert response.headers.get("X-Frame-Options") == "DENY"
    assert response.headers.get("X-Content-Type-Options") == "nosniff"
    assert response.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"


class TestSecurityHeaders:
    async def test_baseline_headers_on_every_response(
        self, none_mode_client: httpx2.AsyncClient
    ):
        r = await none_mode_client.get("/health")
        assert r.headers.get("X-Frame-Options") == "DENY"
        assert r.headers.get("X-Content-Type-Options") == "nosniff"
        assert r.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"

    async def test_hsts_absent_on_plain_http(
        self, none_mode_client: httpx2.AsyncClient
    ):
        r = await none_mode_client.get("/health")
        # Never emit HSTS on a plain-HTTP response — poisons browser HSTS cache.
        assert "Strict-Transport-Security" not in r.headers

    async def test_hsts_absent_when_untrusted_proxy_claims_https(
        self, none_mode_client: httpx2.AsyncClient
    ):
        r = await none_mode_client.get(
            "/health", headers={"X-Forwarded-Proto": "https"}
        )
        assert "Strict-Transport-Security" not in r.headers

    async def test_hsts_present_when_trusted_proxy_reports_https(
        self, trusted_proxy_client: httpx2.AsyncClient
    ):
        r = await trusted_proxy_client.get(
            "/health", headers={"X-Forwarded-Proto": "https"}
        )
        assert (
            r.headers.get("Strict-Transport-Security")
            == "max-age=31536000; includeSubDomains"
        )

    async def test_html_response_has_no_store(
        self, none_mode_client: httpx2.AsyncClient
    ):
        r = await none_mode_client.get("/", follow_redirects=True)
        assert "text/html" in r.headers["content-type"]
        assert r.headers["cache-control"] == "no-store"


class TestSecurityHeadersOnRejections:
    """Responses produced by outer middleware (auth, CSRF, host checks) never reach
    the app, so they carry the headers only if the security-headers layer is outermost."""

    async def test_unauthenticated_page_redirect(
        self, credentials_client: httpx2.AsyncClient
    ):
        r = await credentials_client.get("/", follow_redirects=False)
        assert r.status_code == HTTPStatus.FOUND
        _assert_baseline_headers(r)

    async def test_unauthenticated_api_401(
        self, credentials_client: httpx2.AsyncClient
    ):
        r = await credentials_client.get("/api/stats")
        assert r.status_code == HTTPStatus.UNAUTHORIZED
        _assert_baseline_headers(r)

    async def test_cross_origin_mutation_403(
        self, none_mode_client: httpx2.AsyncClient
    ):
        r = await none_mode_client.post(
            "/api/settings", headers={"Origin": "https://evil.example"}, json={}
        )
        assert r.status_code == HTTPStatus.FORBIDDEN
        _assert_baseline_headers(r)

    async def test_disallowed_host_400(self, none_mode_client: httpx2.AsyncClient):
        r = await none_mode_client.get("/health", headers={"Host": "evil.example"})
        assert r.status_code == HTTPStatus.BAD_REQUEST
        _assert_baseline_headers(r)
