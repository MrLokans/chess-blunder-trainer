from __future__ import annotations

import argparse as _ap
import os as _os
from http import HTTPStatus
from pathlib import Path
from unittest.mock import AsyncMock

import httpx2
import pytest
from httpx2 import ASGITransport

from blunder_tutor.fetchers import ExistenceCheck
from blunder_tutor.web.app import create_app
from blunder_tutor.web.config import config_factory
from blunder_tutor.web.host_policy import _is_loopback_or_ip_host
from blunder_tutor.web.middleware import (
    _extract_host,
    _origin_matches_host,
)
from tests.helpers.engine import mock_engine_context
from tests.helpers.http import make_request


class TestExtractHost:
    @pytest.mark.parametrize(
        "url,expected",
        [
            ("http://example.com/path", "example.com"),
            ("https://example.com:8000/path", "example.com"),
            ("http://example.com", "example.com"),
            ("https://user:pass@example.com/", "example.com"),
            ("https://Example.COM/", "example.com"),
            ("no-scheme", None),
            ("", None),
        ],
    )
    def test_cases(self, url, expected):
        assert _extract_host(url) == expected


class TestOriginMatchesHost:
    def test_origin_matches(self):
        r = make_request(
            headers={"origin": "http://example.com:8000", "host": "example.com"}
        )
        assert _origin_matches_host(r) is True

    def test_origin_mismatch_rejected(self):
        r = make_request(headers={"origin": "https://evil.com", "host": "example.com"})
        assert _origin_matches_host(r) is False

    def test_referer_fallback(self):
        r = make_request(
            headers={"referer": "http://example.com/foo", "host": "example.com"}
        )
        assert _origin_matches_host(r) is True

    def test_referer_mismatch_rejected(self):
        r = make_request(
            headers={"referer": "https://evil.com/foo", "host": "example.com"}
        )
        assert _origin_matches_host(r) is False

    def test_neither_header_allowed(self):
        r = make_request(headers={"host": "example.com"})
        # Absent-both is the non-browser client path; SameSite=Lax on
        # the session cookie is the primary defense in that case.
        assert _origin_matches_host(r) is True

    def test_case_insensitive_host(self):
        r = make_request(
            headers={"origin": "http://EXAMPLE.com", "host": "Example.COM"}
        )
        assert _origin_matches_host(r) is True


@pytest.fixture
async def app_client(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("STOCKFISH_BINARY", "/fake/stockfish")
    monkeypatch.setenv("DB_PATH", str(tmp_path / "main.sqlite3"))
    monkeypatch.setenv("VITE_DEV", "true")
    monkeypatch.setenv("AUTH_MODE", "none")
    monkeypatch.setenv("ALLOWED_HOSTS", "testserver")
    monkeypatch.setattr(
        "blunder_tutor.web.api._profile_helpers.check_username_existence",
        AsyncMock(return_value=ExistenceCheck(exists=True, rate_limited=False)),
    )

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


class TestCsrfMiddleware:
    async def test_same_origin_post_allowed(self, app_client: httpx2.AsyncClient):
        r = await app_client.post(
            "/api/profiles/validate",
            json={"platform": "lichess", "username": "whoever"},
            headers={"Origin": "http://testserver"},
        )
        # May 400 on content validation but MUST NOT be the CSRF 403.
        assert r.status_code != HTTPStatus.FORBIDDEN or r.json().get("error") != "csrf"

    async def test_cross_origin_post_rejected_with_csrf_403(
        self, app_client: httpx2.AsyncClient
    ):
        r = await app_client.post(
            "/api/profiles/validate",
            json={"platform": "lichess", "username": "whoever"},
            headers={"Origin": "https://evil.com"},
        )
        assert r.status_code == HTTPStatus.FORBIDDEN
        assert r.json()["error"] == "csrf"

    async def test_get_requests_are_untouched(self, app_client: httpx2.AsyncClient):
        r = await app_client.get("/health", headers={"Origin": "https://evil.com"})
        assert r.status_code == HTTPStatus.OK

    async def test_absent_headers_allowed_by_default(
        self, app_client: httpx2.AsyncClient
    ):
        # Httpx doesn't set Origin — simulates CLI / programmatic access.
        r = await app_client.post(
            "/api/profiles/validate",
            json={"platform": "lichess", "username": "whoever"},
        )
        assert r.status_code != HTTPStatus.FORBIDDEN or r.json().get("error") != "csrf"


@pytest.fixture
async def host_pinned_client(tmp_path: Path, monkeypatch):
    """App booted with ALLOWED_HOSTS=trusted.example — proves that the
    TrustedHostMiddleware layer catches spoofed Host headers before
    CSRF even sees the request."""
    monkeypatch.setenv("STOCKFISH_BINARY", "/fake/stockfish")
    monkeypatch.setenv("DB_PATH", str(tmp_path / "main.sqlite3"))
    monkeypatch.setenv("VITE_DEV", "true")
    monkeypatch.setenv("AUTH_MODE", "none")
    monkeypatch.setenv("ALLOWED_HOSTS", "trusted.example")

    ns = _ap.Namespace(engine_path="/fake/stockfish", depth=20)
    config = config_factory(ns, dict(_os.environ))

    with mock_engine_context():
        app = create_app(config)
        async with app.router.lifespan_context(app):
            transport = ASGITransport(app=app)
            async with httpx2.AsyncClient(
                transport=transport, base_url="http://trusted.example"
            ) as client:
                yield client


class TestTrustedHostMiddleware:
    async def test_allowed_host_passes(self, host_pinned_client: httpx2.AsyncClient):
        r = await host_pinned_client.get("/health")
        assert r.status_code == HTTPStatus.OK

    async def test_spoofed_host_rejected(self, host_pinned_client: httpx2.AsyncClient):
        # Cross-origin attacker tries to pass Origin==Host by spoofing
        # the Host header. TrustedHostMiddleware returns 400 before
        # CsrfOriginMiddleware even runs.
        r = await host_pinned_client.get(
            "/health", headers={"host": "attacker.example"}
        )
        assert r.status_code == HTTPStatus.BAD_REQUEST

    @pytest.mark.parametrize("host", ["localhost:8000", "127.0.0.1:8000"])
    async def test_loopback_passes_for_container_healthcheck(
        self, host_pinned_client: httpx2.AsyncClient, host: str
    ):
        r = await host_pinned_client.get("/health", headers={"host": host})
        assert r.status_code == HTTPStatus.OK


async def _default_hosts_client(tmp_path: Path, monkeypatch, *, auth_mode: str):
    monkeypatch.setenv("STOCKFISH_BINARY", "/fake/stockfish")
    monkeypatch.setenv("DB_PATH", str(tmp_path / "main.sqlite3"))
    monkeypatch.setenv("VITE_DEV", "true")
    monkeypatch.setenv("AUTH_MODE", auth_mode)
    monkeypatch.setenv("SECRET_KEY", "x" * 64)
    monkeypatch.delenv("ALLOWED_HOSTS", raising=False)

    ns = _ap.Namespace(engine_path="/fake/stockfish", depth=20)
    config = config_factory(ns, dict(_os.environ))

    with mock_engine_context():
        app = create_app(config)
        async with app.router.lifespan_context(app):
            transport = ASGITransport(app=app)
            async with httpx2.AsyncClient(
                transport=transport, base_url="http://localhost"
            ) as client:
                yield client


@pytest.fixture
async def none_mode_default_hosts(tmp_path: Path, monkeypatch):
    async for client in _default_hosts_client(tmp_path, monkeypatch, auth_mode="none"):
        yield client


@pytest.fixture
async def credentials_default_hosts(tmp_path: Path, monkeypatch):
    async for client in _default_hosts_client(
        tmp_path, monkeypatch, auth_mode="credentials"
    ):
        yield client


class TestDefaultHostPolicy:
    @pytest.mark.parametrize(
        "host,allowed",
        [
            ("localhost", True),
            ("LOCALHOST", True),
            ("localhost.", True),
            ("127.0.0.1", True),
            ("192.168.1.20", True),
            ("::1", True),
            ("attacker.example", False),
            ("localhost.attacker.example", False),
            (None, False),
        ],
    )
    def test_is_loopback_or_ip_host(self, host: str | None, allowed: bool):
        assert _is_loopback_or_ip_host(host) is allowed

    @pytest.mark.parametrize(
        "host,expected",
        [
            ("localhost:8000", HTTPStatus.OK),
            ("192.168.1.20:8000", HTTPStatus.OK),
            ("[::1]:8000", HTTPStatus.OK),
            ("rebound.attacker.example", HTTPStatus.BAD_REQUEST),
        ],
    )
    async def test_none_mode_blocks_dns_rebinding_hostnames(
        self, none_mode_default_hosts: httpx2.AsyncClient, host: str, expected: int
    ):
        r = await none_mode_default_hosts.get("/health", headers={"host": host})
        assert r.status_code == expected

    async def test_credentials_mode_keeps_any_host(
        self, credentials_default_hosts: httpx2.AsyncClient
    ):
        r = await credentials_default_hosts.get(
            "/health", headers={"host": "chess.example.com"}
        )
        assert r.status_code == HTTPStatus.OK
