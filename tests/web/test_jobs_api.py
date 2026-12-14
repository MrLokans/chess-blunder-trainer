from __future__ import annotations

import asyncio
from collections.abc import Generator
from http import HTTPStatus
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from blunder_tutor.constants import (
    JOB_STATUS_COMPLETED,
    JOB_STATUS_FAILED,
    JOB_STATUS_PENDING,
    JOB_STATUS_RUNNING,
    JOB_TYPE_ANALYZE,
    JOB_TYPE_BACKFILL_ECO,
    JOB_TYPE_BACKFILL_PHASES,
    JOB_TYPE_BACKFILL_TACTICS,
    JOB_TYPE_BACKFILL_TRAPS,
)
from blunder_tutor.events.event_bus import EventBus
from blunder_tutor.events.event_types import Event, EventType
from blunder_tutor.repositories.analysis import AnalysisRepository
from blunder_tutor.repositories.job_repository import JobRepository
from blunder_tutor.repositories.job_types import Job
from blunder_tutor.web.dependencies import get_event_bus
from tests.helpers.engine import fastapi_app
from tests.helpers.factories import make_analyzed_move, write_analysis
from tests.helpers.seeding import insert_game_index_row


class RecordingBus(EventBus):
    """Records instead of delivering, so no job actually runs."""

    def __init__(self) -> None:
        super().__init__()
        self.published: list[Event] = []

    async def publish(self, event: Event) -> None:
        self.published.append(event)

    def execution_requests(self) -> list[dict]:
        return [
            event.data
            for event in self.published
            if event.type == EventType.JOB_EXECUTION_REQUESTED
        ]


@pytest.fixture
def bus(app: TestClient) -> Generator[RecordingBus]:
    recording = RecordingBus()
    overrides = fastapi_app(app).dependency_overrides
    overrides[get_event_bus] = lambda: recording
    yield recording
    overrides.pop(get_event_bus, None)


async def _create_job(db_path: Path, job_type: str, status: str) -> str:
    repo = JobRepository(db_path)
    job_id = await repo.create_job(job_type)
    if status == JOB_STATUS_COMPLETED:
        await repo.complete_job(job_id, {})
    elif status != JOB_STATUS_PENDING:
        await repo.update_job_status(job_id, status)
    await repo.close()
    return job_id


async def _seed_analyzed_blunder(db_path: Path, *, eco_done: bool = False) -> None:
    """One analyzed game whose blunder still lacks a phase and a tactic."""
    insert_game_index_row(db_path, game_id="g1", analyzed=1)
    repo = AnalysisRepository(db_path)
    await write_analysis(
        repo,
        "g1",
        [make_analyzed_move(1, classification=3)],
        eco_code="C44" if eco_done else None,
    )
    if eco_done:
        await repo.mark_steps_completed("g1", ["eco"])
    await repo.close()


async def _get_job(db_path: Path, job_id: str) -> Job | None:
    repo = JobRepository(db_path)
    job = await repo.get_job(job_id)
    await repo.close()
    return job


STATUS_ENDPOINTS = [
    ("/api/analysis/status", JOB_TYPE_ANALYZE),
    ("/api/backfill-phases/status", JOB_TYPE_BACKFILL_PHASES),
    ("/api/backfill-eco/status", JOB_TYPE_BACKFILL_ECO),
    ("/api/backfill-tactics/status", JOB_TYPE_BACKFILL_TACTICS),
    ("/api/backfill-traps/status", JOB_TYPE_BACKFILL_TRAPS),
]


class TestStartJobs:
    def test_start_analysis_requests_a_job_for_the_unanalyzed_games(
        self, app: TestClient, bus: RecordingBus, db_path: Path
    ):
        insert_game_index_row(db_path, game_id="todo")
        insert_game_index_row(db_path, game_id="done", analyzed=1)

        resp = app.post("/api/analysis/start")

        assert resp.status_code == HTTPStatus.OK
        requested = [
            (request["job_id"], request["job_type"], request["kwargs"])
            for request in bus.execution_requests()
        ]
        assert requested == [
            (resp.json()["job_id"], JOB_TYPE_ANALYZE, {"game_ids": ["todo"]})
        ]

    @pytest.mark.parametrize(
        "path",
        [
            "/api/analysis/start",
            "/api/backfill-phases/start",
            "/api/backfill-eco/start",
            "/api/backfill-tactics/start",
        ],
    )
    def test_start_with_nothing_to_do_creates_no_job(
        self, app: TestClient, bus: RecordingBus, path: str
    ):
        resp = app.post(path)

        assert resp.status_code == HTTPStatus.BAD_REQUEST
        assert not bus.execution_requests()
        assert not app.get("/api/jobs").json()

    @pytest.mark.parametrize(
        ("path", "job_type", "kwargs"),
        [
            ("/api/backfill-phases/start", JOB_TYPE_BACKFILL_PHASES, {}),
            ("/api/backfill-eco/start", JOB_TYPE_BACKFILL_ECO, {"force": False}),
            ("/api/backfill-tactics/start", JOB_TYPE_BACKFILL_TACTICS, {}),
        ],
    )
    def test_start_backfill_requests_a_job_when_games_need_it(
        self,
        app: TestClient,
        bus: RecordingBus,
        db_path: Path,
        path: str,
        job_type: str,
        kwargs: dict,
    ):
        asyncio.run(_seed_analyzed_blunder(db_path))

        resp = app.post(path)

        assert resp.status_code == HTTPStatus.OK
        requested = [
            (request["job_id"], request["job_type"], request["kwargs"])
            for request in bus.execution_requests()
        ]
        assert requested == [(resp.json()["job_id"], job_type, kwargs)]

    def test_eco_force_starts_even_when_every_game_has_an_opening(
        self, app: TestClient, bus: RecordingBus, db_path: Path
    ):
        asyncio.run(_seed_analyzed_blunder(db_path, eco_done=True))

        assert app.post("/api/backfill-eco/start").status_code == HTTPStatus.BAD_REQUEST
        resp = app.post("/api/backfill-eco/start?force=true")

        assert resp.status_code == HTTPStatus.OK
        assert [request["kwargs"] for request in bus.execution_requests()] == [
            {"force": True}
        ]


class TestStopAndDelete:
    @pytest.mark.parametrize(
        ("status", "expected"),
        [
            (JOB_STATUS_PENDING, HTTPStatus.OK),
            (JOB_STATUS_RUNNING, HTTPStatus.OK),
            (JOB_STATUS_COMPLETED, HTTPStatus.BAD_REQUEST),
            (JOB_STATUS_FAILED, HTTPStatus.BAD_REQUEST),
        ],
    )
    def test_stop_cancels_only_unfinished_jobs(
        self,
        app: TestClient,
        bus: RecordingBus,
        db_path: Path,
        status: str,
        expected: int,
    ):
        job_id = asyncio.run(_create_job(db_path, JOB_TYPE_ANALYZE, status))

        resp = app.post(f"/api/analysis/stop/{job_id}")

        assert resp.status_code == expected
        job = asyncio.run(_get_job(db_path, job_id))
        assert job is not None
        if expected == HTTPStatus.OK:
            assert (job.status, job.error_message) == (
                JOB_STATUS_FAILED,
                "Cancelled by user",
            )
        else:
            assert job.status == status

    @pytest.mark.parametrize(
        ("status", "expected", "remains"),
        [
            (JOB_STATUS_RUNNING, HTTPStatus.BAD_REQUEST, True),
            (JOB_STATUS_COMPLETED, HTTPStatus.OK, False),
            (JOB_STATUS_PENDING, HTTPStatus.OK, False),
        ],
    )
    def test_delete_refuses_running_jobs(
        self,
        app: TestClient,
        bus: RecordingBus,
        db_path: Path,
        status: str,
        expected: int,
        remains: bool,
    ):
        job_id = asyncio.run(_create_job(db_path, JOB_TYPE_ANALYZE, status))

        resp = app.delete(f"/api/jobs/{job_id}")

        assert resp.status_code == expected
        assert (asyncio.run(_get_job(db_path, job_id)) is not None) == remains

    @pytest.mark.parametrize(
        "method_path",
        [("post", "/api/analysis/stop/missing"), ("delete", "/api/jobs/missing")],
    )
    def test_unknown_job_is_not_found(
        self, app: TestClient, bus: RecordingBus, method_path: tuple[str, str]
    ):
        method, path = method_path

        assert app.request(method, path).status_code == HTTPStatus.NOT_FOUND


class TestJobStatus:
    @pytest.mark.parametrize("status", [JOB_STATUS_RUNNING, JOB_STATUS_COMPLETED])
    @pytest.mark.parametrize(("path", "job_type"), STATUS_ENDPOINTS)
    def test_status_reports_the_job_of_its_own_type(
        self,
        app: TestClient,
        bus: RecordingBus,
        db_path: Path,
        path: str,
        job_type: str,
        status: str,
    ):
        job_ids = {
            other: asyncio.run(_create_job(db_path, other, status))
            for _, other in STATUS_ENDPOINTS
        }

        body = app.get(path).json()

        assert (body["job_id"], body["job_type"]) == (job_ids[job_type], job_type)

    def test_status_prefers_a_running_job_over_a_newer_finished_one(
        self, app: TestClient, bus: RecordingBus, db_path: Path
    ):
        running = asyncio.run(
            _create_job(db_path, JOB_TYPE_ANALYZE, JOB_STATUS_RUNNING)
        )
        asyncio.run(_create_job(db_path, JOB_TYPE_ANALYZE, JOB_STATUS_COMPLETED))

        assert app.get("/api/analysis/status").json()["job_id"] == running
