import asyncio
import contextlib
from unittest.mock import AsyncMock, MagicMock

import pytest
from starlette.websockets import WebSocketDisconnect

from blunder_tutor.auth import UserId
from blunder_tutor.events import websocket_manager as ws_module
from blunder_tutor.events.event_bus import EventBus
from blunder_tutor.events.event_types import (
    Event,
    EventType,
    JobEvent,
    JobExecutionRequestEvent,
    StatsEvent,
)
from blunder_tutor.events.websocket_manager import ConnectionManager
from blunder_tutor.web.resources import app_resources
from tests.helpers.engine import fastapi_app
from tests.helpers.factories import make_event
from tests.helpers.observability import patch_facade


def test_websocket_connection(app):
    with app.websocket_connect("/ws") as websocket:
        # Subscribe to job events
        websocket.send_json({"action": "subscribe", "events": ["job.progress_updated"]})

        # Should receive subscription confirmation
        response = websocket.receive_json()
        assert response["type"] == "subscribed"
        assert "job.progress_updated" in response["events"]


def test_websocket_rejects_cross_origin(app):
    with (
        pytest.raises(WebSocketDisconnect) as exc,
        app.websocket_connect(
            "/ws", headers={"origin": "http://evil.example"}
        ) as websocket,
    ):
        websocket.send_json({"action": "ping"})
        websocket.receive_json()
    assert exc.value.code == 4403


def test_websocket_accepts_same_origin(app):
    with app.websocket_connect(
        "/ws", headers={"origin": "http://testserver"}
    ) as websocket:
        websocket.send_json({"action": "ping"})
        assert websocket.receive_json()["type"] == "pong"


def test_websocket_ping_pong(app):
    with app.websocket_connect("/ws") as websocket:
        # Send ping
        websocket.send_json({"action": "ping"})

        # Should receive pong
        response = websocket.receive_json()
        assert response["type"] == "pong"


def test_websocket_multiple_subscriptions(app):
    with app.websocket_connect("/ws") as websocket:
        # Subscribe to multiple events
        websocket.send_json(
            {
                "action": "subscribe",
                "events": [
                    "job.progress_updated",
                    "job.status_changed",
                    "stats.updated",
                ],
            }
        )

        # Should receive confirmation with all events
        response = websocket.receive_json()
        assert response["type"] == "subscribed"
        assert "job.progress_updated" in response["events"]
        assert "job.status_changed" in response["events"]
        assert "stats.updated" in response["events"]


def test_websocket_invalid_event_type(app):
    with app.websocket_connect("/ws") as websocket:
        # Subscribe with some invalid event types
        websocket.send_json(
            {
                "action": "subscribe",
                "events": [
                    "job.progress_updated",
                    "invalid.event.type",
                    "job.status_changed",
                ],
            }
        )

        # Should still receive confirmation (invalid types are skipped)
        response = websocket.receive_json()
        assert response["type"] == "subscribed"
        assert response["events"] == ["job.progress_updated", "job.status_changed"]


def test_none_mode_delivers_scoped_event_regardless_of_user(app):
    # Back-compat lock for AUTH_MODE=none: connections without a user_id
    # see every event, even ones tagged with a scope. Single-user
    # instance, no cross-user leak possible by construction.
    with app.websocket_connect("/ws") as websocket:
        websocket.send_json({"action": "subscribe", "events": ["stats.updated"]})
        assert websocket.receive_json()["type"] == "subscribed"

        connection_manager = app_resources(fastapi_app(app)).connection_manager
        app.portal.call(
            connection_manager.broadcast_event,
            StatsEvent.create_stats_updated(scope="some-user-id"),
        )
        message = websocket.receive_json()

    assert message["type"] == "stats.updated"
    assert message["data"]["scope"] == "some-user-id"


_WINDOW_MS = 20
_PAST_WINDOW = _WINDOW_MS * 5 / 1000  # 5x margin: robust under -n auto load


class TestCoalescingIntegration:
    async def _start(
        self, cm: ConnectionManager
    ) -> tuple[list[Event], asyncio.Task[None]]:
        sent: list[Event] = []

        async def record(event: Event) -> None:
            sent.append(event)

        cm.broadcast_event = record
        task = asyncio.create_task(cm.start_broadcasting())
        await asyncio.sleep(0)  # let start_broadcasting subscribe
        return sent, task

    async def _stop(self, task: asyncio.Task[None]) -> None:
        # Cancelling the loop runs its `finally`, which `aclose()`s the
        # coalescer so no flush timer is GC'd as an orphan pending task.
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    async def test_burst_through_bus_coalesces_to_one_broadcast(self) -> None:
        bus = EventBus()
        cm = ConnectionManager(bus, coalesce_window_ms=_WINDOW_MS)
        sent, task = await self._start(cm)

        for i in range(50):
            await bus.publish(
                make_event(EventType.STATS_UPDATED, {"scope": "u1", "n": i})
            )
        await asyncio.sleep(_PAST_WINDOW)
        await self._stop(task)

        assert len(sent) == 1
        assert sent[0].data["n"] == 49

    async def test_window_zero_preserves_un_coalesced_delivery(self) -> None:
        bus = EventBus()
        cm = ConnectionManager(bus, coalesce_window_ms=0)
        sent, task = await self._start(cm)

        for i in range(5):
            await bus.publish(
                make_event(EventType.STATS_UPDATED, {"scope": "u1", "n": i})
            )
        # window 0 → immediate pass-through; yield until the loop drains
        # the queue rather than sleeping a fixed wall-clock interval.
        for _ in range(20):
            await asyncio.sleep(0)
            if len(sent) == 5:
                break
        await self._stop(task)

        assert [e.data["n"] for e in sent] == [0, 1, 2, 3, 4]


def _make_ws() -> AsyncMock:
    ws = AsyncMock()
    ws.accept = AsyncMock()
    ws.send_json = AsyncMock()
    return ws


class _PoisonToDictEvent(Event):
    def to_dict(self) -> dict:
        raise RuntimeError("poison: event is not serializable")


class TestBroadcastResilience:
    """A single poison event (or one misbehaving connection) must never
    take down the broadcaster — that is a silent, process-lifetime outage
    of all WS delivery (TREK-159).
    """

    async def _drain(self, predicate, tries: int = 20) -> None:
        for _ in range(tries):
            await asyncio.sleep(0)
            if predicate():
                return

    async def _stop(self, task: asyncio.Task[None]) -> None:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    async def test_poison_event_does_not_kill_subsequent_delivery(
        self, monkeypatch
    ) -> None:
        recorder = patch_facade(monkeypatch, ws_module)
        bus = EventBus()
        cm = ConnectionManager(bus, coalesce_window_ms=0)
        ws = _make_ws()
        conn_id = await cm.connect(ws)
        await cm.subscribe(conn_id, [EventType.JOB_STATUS_CHANGED.value])

        task = asyncio.create_task(cm.start_broadcasting())
        await asyncio.sleep(0)

        await bus.publish(
            _PoisonToDictEvent(
                type=EventType.JOB_STATUS_CHANGED, data={}, timestamp="t"
            )
        )
        await bus.publish(make_event(EventType.JOB_STATUS_CHANGED, {"ok": True}))
        await self._drain(lambda: ws.send_json.await_count >= 1)
        await self._stop(task)

        ws.send_json.assert_awaited_once()
        assert ws.send_json.await_args.args[0]["data"] == {"ok": True}
        assert any(c["name"] == "ws.broadcast.error" for c in recorder.counts)

    async def test_loop_survives_a_flush_that_raises(self, monkeypatch) -> None:
        recorder = patch_facade(monkeypatch, ws_module)
        bus = EventBus()
        cm = ConnectionManager(bus, coalesce_window_ms=0)
        delivered: list[Event] = []
        calls = {"n": 0}

        async def flaky(event: Event) -> None:
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("flush boom")
            delivered.append(event)

        cm.broadcast_event = flaky
        task = asyncio.create_task(cm.start_broadcasting())
        await asyncio.sleep(0)

        await bus.publish(make_event(EventType.JOB_STATUS_CHANGED, {"n": 1}))
        await bus.publish(make_event(EventType.JOB_STATUS_CHANGED, {"n": 2}))
        await self._drain(lambda: bool(delivered))
        await self._stop(task)

        assert [e.data["n"] for e in delivered] == [2]
        assert any(c["name"] == "ws.broadcast.error" for c in recorder.counts)

    async def test_should_deliver_failure_isolated_per_connection(
        self, monkeypatch
    ) -> None:
        recorder = patch_facade(monkeypatch, ws_module)
        cm = ConnectionManager(event_bus=MagicMock())
        bad_ws = _make_ws()
        good_ws = _make_ws()
        bad_id = await cm.connect(bad_ws)
        good_id = await cm.connect(good_ws)
        await cm.subscribe(bad_id, [EventType.JOB_STATUS_CHANGED.value])
        await cm.subscribe(good_id, [EventType.JOB_STATUS_CHANGED.value])

        real_should_deliver = cm._should_deliver

        def flaky_should_deliver(conn_id, event_type, target_user):
            if conn_id == bad_id:
                raise RuntimeError("delivery check boom")
            return real_should_deliver(conn_id, event_type, target_user)

        cm._should_deliver = flaky_should_deliver

        await cm.broadcast_event(
            Event(type=EventType.JOB_STATUS_CHANGED, data={}, timestamp="t")
        )

        bad_ws.send_json.assert_not_awaited()
        good_ws.send_json.assert_awaited_once()
        assert any(c["name"] == "ws.broadcast.error" for c in recorder.counts)


class TestJobEventScoping:
    async def test_job_events_reach_only_owning_user(self) -> None:
        cm = ConnectionManager(event_bus=MagicMock())
        alice_ws = _make_ws()
        bob_ws = _make_ws()
        alice = await cm.connect(alice_ws, user_id=UserId("alice"))
        bob = await cm.connect(bob_ws, user_id=UserId("bob"))
        job_types = [
            EventType.JOB_STATUS_CHANGED.value,
            EventType.JOB_PROGRESS_UPDATED.value,
        ]
        await cm.subscribe(alice, job_types)
        await cm.subscribe(bob, job_types)

        await cm.broadcast_event(
            JobEvent.create_status_changed("j1", "import", "failed", scope="bob")
        )
        await cm.broadcast_event(
            JobEvent.create_progress_updated("j1", "import", 1, 2, scope="bob")
        )

        alice_ws.send_json.assert_not_awaited()
        assert bob_ws.send_json.await_count == 2

    async def test_execution_request_is_not_subscribable(self) -> None:
        cm = ConnectionManager(event_bus=MagicMock())
        ws = _make_ws()
        conn = await cm.connect(ws)
        await cm.subscribe(conn, [EventType.JOB_EXECUTION_REQUESTED.value])

        await cm.broadcast_event(
            JobExecutionRequestEvent.create_execution_request(
                "j1", "import", UserId("bob"), username="x"
            )
        )

        ws.send_json.assert_not_awaited()
