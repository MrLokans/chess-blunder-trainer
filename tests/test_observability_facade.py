"""Facade no-op contract tests.

The contract this file protects: when telemetry is disabled (the default),
the facade functions in `blunder_tutor.observability` do not raise and do
not call into `sentry_sdk`. Call sites can be sprinkled across services
without conditional `if telemetry_enabled` guards because of this guarantee.
"""

from __future__ import annotations

from unittest.mock import call, patch

import pytest

from blunder_tutor.observability import (
    count,
    distribution,
    gauge,
    sentry_init,
    start_span,
)
from blunder_tutor.observability import metrics as metrics_facade
from blunder_tutor.observability import tracing as tracing_facade


@pytest.fixture(autouse=True)
def _facade_inactive(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sentry_init, "active", False)


class TestMetricsFacadeWhenInactive:
    def test_count_does_not_call_sentry(self) -> None:
        with patch.object(metrics_facade.sentry_sdk, "metrics") as sentry_metrics:
            count("engine.analyse.completed", tags={"outcome": "ok"})
            assert not sentry_metrics.count.called

    def test_gauge_does_not_call_sentry(self) -> None:
        with patch.object(metrics_facade.sentry_sdk, "metrics") as sentry_metrics:
            gauge("ws.connections.active", 7)
            assert not sentry_metrics.gauge.called

    def test_distribution_does_not_call_sentry(self) -> None:
        with patch.object(metrics_facade.sentry_sdk, "metrics") as sentry_metrics:
            distribution("engine.analyse.duration_ms", 12.5)
            assert not sentry_metrics.distribution.called


class TestStartSpanWhenInactive:
    def test_does_not_call_sentry_start_span(self) -> None:
        with (
            patch.object(tracing_facade.sentry_sdk, "start_span") as sentry_start,
            start_span("x", op="y") as span,
        ):
            span.set_tag("k", "v")
            span.set_data("d", 1)
            assert not sentry_start.called


class TestFacadeWhenActive:
    """Once `set_active(True)` flips the state, the facade forwards to sentry_sdk."""

    def test_span_forwards_op_and_attributes(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(sentry_init, "active", True)
        with patch.object(tracing_facade.sentry_sdk, "start_span") as sentry_start:
            with start_span("x", op="y") as span:
                span.set_tag("k", "v")
                span.set_data("d", 1)
            sentry_start.assert_called_once_with(
                name="x", attributes={"sentry.op": "y"}
            )
            inner = sentry_start.return_value.__enter__.return_value
            assert inner.set_attribute.call_args_list == [call("k", "v"), call("d", 1)]

    def test_count_forwards_to_sentry(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(sentry_init, "active", True)
        with patch.object(metrics_facade.sentry_sdk, "metrics") as sentry_metrics:
            count("job.completed", value=1, tags={"kind": "sync_games"})
            sentry_metrics.count.assert_called_once_with(
                "job.completed", 1, attributes={"kind": "sync_games"}
            )

    def test_gauge_forwards_to_sentry(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(sentry_init, "active", True)
        with patch.object(metrics_facade.sentry_sdk, "metrics") as sentry_metrics:
            gauge("ws.connections.active", 12.0, tags=None)
            sentry_metrics.gauge.assert_called_once_with(
                "ws.connections.active", 12.0, attributes=None
            )

    def test_distribution_forwards_to_sentry(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(sentry_init, "active", True)
        with patch.object(metrics_facade.sentry_sdk, "metrics") as sentry_metrics:
            distribution("engine.analyse.duration_ms", 15.5, tags={"depth": "20"})
            sentry_metrics.distribution.assert_called_once_with(
                "engine.analyse.duration_ms", 15.5, attributes={"depth": "20"}
            )
