"""Init wiring tests.

Verifies `init_observability` constructs `sentry_sdk.init` with the right
parameters, that calling it twice is idempotent, and that the
`_traces_sampler` closure drops noise paths correctly. The actual Sentry
transport is never started — these are parameter-inspection tests only.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any
from unittest.mock import patch

import pytest
from sentry_sdk.integrations.asyncio import AsyncioIntegration
from sentry_sdk.integrations.fastapi import FastApiIntegration
from sentry_sdk.integrations.httpx2 import Httpx2Integration
from sentry_sdk.integrations.logging import LoggingIntegration
from sentry_sdk.integrations.starlette import StarletteIntegration

from blunder_tutor.observability import sentry_init
from blunder_tutor.observability.config import ObservabilityConfig
from blunder_tutor.observability.scrubbing import (
    PROJECT_DENYLIST,
    build_data_collection,
    scrub,
)
from blunder_tutor.observability.sentry_init import (
    _build_traces_sampler,
    init_observability,
    shutdown_observability,
)

_TEST_DSN = "https://abc@example.ingest.sentry.io/123"

_TracesSampler = Callable[[dict[str, Any]], float]


def _enabled_config(**overrides: Any) -> ObservabilityConfig:
    return ObservabilityConfig(
        sentry_enabled=True,
        sentry_dsn=_TEST_DSN,
        **overrides,
    )


@pytest.fixture(autouse=True)
def _reset_observability_state(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sentry_init, "active", False)


class TestInitObservabilityWhenDisabled:
    def test_disabled_config_starts_nothing(self) -> None:
        with patch.object(sentry_init.sentry_sdk, "init") as sentry_init_mock:
            init_observability(ObservabilityConfig())
            sentry_init_mock.assert_not_called()
        assert sentry_init.active is False


class TestInitObservabilityWhenEnabled:
    def test_passes_the_config_to_sentry(self) -> None:
        config = _enabled_config(
            sentry_environment="staging",
            sentry_release="abc1234",
            traces_sample_rate=0.25,
            send_default_pii=True,
        )
        with patch.object(sentry_init.sentry_sdk, "init") as sentry_init_mock:
            init_observability(config)
            kwargs = sentry_init_mock.call_args.kwargs
        assert kwargs["dsn"] == _TEST_DSN
        assert kwargs["environment"] == "staging"
        assert kwargs["release"] == "abc1234"
        assert kwargs["traces_sample_rate"] == 0.25
        assert kwargs["data_collection"]["user_info"] is True

    def test_events_and_spans_go_through_the_scrubber(self) -> None:
        with patch.object(sentry_init.sentry_sdk, "init") as sentry_init_mock:
            init_observability(_enabled_config())
            kwargs = sentry_init_mock.call_args.kwargs
        assert kwargs["before_send"] is scrub
        assert kwargs["before_send_span"] is scrub

    def test_error_logs_become_events_and_info_logs_are_not_shipped(self) -> None:
        with patch.object(sentry_init, "LoggingIntegration") as integration_mock:
            sentry_init._build_integrations()
            integration_mock.assert_called_once_with(
                level=None, event_level=logging.ERROR
            )

    def test_includes_all_default_integrations(self) -> None:
        config = _enabled_config()
        with patch.object(sentry_init.sentry_sdk, "init") as sentry_init_mock:
            init_observability(config)
            integration_types = {
                type(integration)
                for integration in sentry_init_mock.call_args.kwargs["integrations"]
            }
            assert FastApiIntegration in integration_types
            assert StarletteIntegration in integration_types
            assert Httpx2Integration in integration_types
            assert AsyncioIntegration in integration_types
            assert LoggingIntegration in integration_types


class TestPrivacy:
    @pytest.mark.parametrize(
        "key", [*PROJECT_DENYLIST, "Password", "X-Api-Key", "authorization"]
    )
    def test_scrubs_denylisted_keys_at_any_depth(self, key: str) -> None:
        event = {"extra": {"items": [{key: "hunter2", "depth": 14}]}}
        assert scrub(event, {}) == {
            "extra": {"items": [{key: "[Filtered]", "depth": 14}]}
        }

    def test_scrubs_raw_asgi_scope_in_stack_variables(self) -> None:
        scope = {
            "path": "/api/x",
            "query_string": "b'token=hunter2'",
            "headers": [["b'cookie'", "b'session_token=hunter2'"]],
        }
        assert scrub({"vars": {"scope": scope}}, {}) == {
            "vars": {
                "scope": {
                    "path": "/api/x",
                    "query_string": "[Filtered]",
                    "headers": "[Filtered]",
                }
            }
        }

    def test_default_config_collects_no_identity_or_bodies(self) -> None:
        options = build_data_collection(send_default_pii=False)
        assert options["user_info"] is False
        assert options["http_bodies"] == []
        assert options["cookies"] == {"mode": "off"}
        assert options["database_query_data"] is False


class TestIdempotency:
    def test_second_call_is_noop(self) -> None:
        config = _enabled_config()
        with patch.object(sentry_init.sentry_sdk, "init") as sentry_init_mock:
            init_observability(config)
            init_observability(config)
            assert sentry_init_mock.call_count == 1

    def test_shutdown_after_init_resets_state(self) -> None:
        config = _enabled_config()
        with (
            patch.object(sentry_init.sentry_sdk, "init"),
            patch.object(sentry_init.sentry_sdk, "flush") as flush_mock,
        ):
            init_observability(config)
            shutdown_observability()
            flush_mock.assert_called_once_with(timeout=2.0)
            assert sentry_init.active is False

    def test_shutdown_without_init_is_noop(self) -> None:
        with patch.object(sentry_init.sentry_sdk, "flush") as flush_mock:
            shutdown_observability()
            assert not flush_mock.called


class TestTracesSampler:
    @pytest.fixture
    def sampler(self) -> _TracesSampler:
        return _build_traces_sampler(0.5, trace_health=False)

    @pytest.mark.parametrize(
        "noise_path",
        ["/health", "/favicon.ico", "/static/css/x.css", "/static/js/app.js"],
    )
    def test_drops_noise_paths(
        self,
        sampler: _TracesSampler,
        noise_path: str,
    ) -> None:
        assert sampler({"asgi_scope": {"path": noise_path}}) == 0.0

    @pytest.mark.parametrize(
        "real_path",
        ["/api/puzzle", "/api/games", "/dashboard", "/trainer"],
    )
    def test_uses_configured_rate_for_real_paths(
        self,
        sampler: _TracesSampler,
        real_path: str,
    ) -> None:
        assert sampler({"asgi_scope": {"path": real_path}}) == 0.5

    def test_trace_health_includes_health_endpoint(self) -> None:
        sampler = _build_traces_sampler(0.5, trace_health=True)
        assert sampler({"asgi_scope": {"path": "/health"}}) == 0.5
        assert sampler({"asgi_scope": {"path": "/static/x"}}) == 0.5

    def test_zero_rate_returns_zero_for_real_paths(self) -> None:
        sampler = _build_traces_sampler(0.0, trace_health=False)
        assert sampler({"asgi_scope": {"path": "/api/puzzle"}}) == 0.0

    def test_parent_sampled_true_overrides_configured_rate(self) -> None:
        sampler = _build_traces_sampler(0.1, trace_health=False)
        decision = sampler(
            {"asgi_scope": {"path": "/api/x"}, "parent_sampled": True},
        )
        assert decision == 1.0

    def test_parent_sampled_false_drops_trace(self) -> None:
        # Honor parent's "no" decision rather than up-sampling via the
        # configured rate. See the comment in `_build_traces_sampler`.
        sampler = _build_traces_sampler(1.0, trace_health=False)
        decision = sampler(
            {"asgi_scope": {"path": "/api/x"}, "parent_sampled": False},
        )
        assert decision == 0.0

    def test_missing_asgi_scope_uses_configured_rate(self) -> None:
        sampler = _build_traces_sampler(0.5, trace_health=False)
        assert sampler({}) == 0.5
