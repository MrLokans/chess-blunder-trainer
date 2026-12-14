from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from unittest.mock import MagicMock, patch

import pytest

from blunder_tutor.analysis.engine_pool import WorkCoordinator
from blunder_tutor.analysis.logic import GameAnalyzer
from blunder_tutor.analysis.pipeline.executor import PipelineReport
from blunder_tutor.background.jobs.analyze_games import AnalyzeGamesJob
from blunder_tutor.constants import (
    DEFAULT_ENGINE_TASK_TIMEOUT,
    JOB_STATUS_COMPLETED,
    JOB_STATUS_FAILED,
    JOB_TYPE_ANALYZE,
)
from blunder_tutor.events.event_bus import EventBus
from blunder_tutor.repositories.analysis import AnalysisRepository
from blunder_tutor.repositories.game_repository import GameRepository
from blunder_tutor.repositories.job_repository import JobRepository
from blunder_tutor.services.job_service import JobService
from tests.helpers.engine import make_pool_engine
from tests.helpers.factories import make_game_metadata, write_analysis


class FakeAnalyzer(GameAnalyzer):
    def __init__(
        self,
        analysis_repo: AnalysisRepository,
        game_repo: GameRepository,
        fail: frozenset[str] = frozenset(),
        on_analyze: Callable[[], Awaitable[object]] | None = None,
    ) -> None:
        super().__init__(analysis_repo, game_repo, engine_path="")
        self.analyzed: list[str] = []
        self._fail = fail
        self._on_analyze = on_analyze

    async def analyze_game(self, game_id: str, *args, **kwargs) -> PipelineReport:
        self.analyzed.append(game_id)
        if self._on_analyze is not None:
            await self._on_analyze()
        if game_id in self._fail:
            raise RuntimeError("analysis failed")
        return PipelineReport(game_id=game_id)


class WatchedEventBus(EventBus):
    """Lets a test wait for the job's cancellation watcher instead of sleeping."""

    def __init__(self) -> None:
        super().__init__()
        self.subscribed = asyncio.Event()
        self.unsubscribed = asyncio.Event()
        self._queue: asyncio.Queue | None = None

    async def subscribe(self, event_type=None) -> asyncio.Queue:
        self._queue = await super().subscribe(event_type)
        self.subscribed.set()
        return self._queue

    async def unsubscribe(self, queue: asyncio.Queue, event_type=None) -> None:
        await super().unsubscribe(queue, event_type)
        self.unsubscribed.set()

    async def drained(self) -> None:
        # The watcher pops an event and acts on it in the same step.
        while self._queue is not None and not self._queue.empty():
            await asyncio.sleep(0)


@asynccontextmanager
async def _pool(
    task_timeout: float = DEFAULT_ENGINE_TASK_TIMEOUT,
) -> AsyncGenerator[WorkCoordinator]:
    async def spawn(path):
        return MagicMock(), make_pool_engine()

    with patch(
        "blunder_tutor.analysis.engine_pool.chess.engine.popen_uci", side_effect=spawn
    ):
        pool = WorkCoordinator("stockfish", pool_size=1, task_timeout=task_timeout)
        await pool.start()
        try:
            yield pool
        finally:
            await pool.shutdown()


@pytest.fixture
async def coordinator() -> AsyncIterator[WorkCoordinator]:
    async with _pool() as pool:
        yield pool


@pytest.fixture
def event_bus() -> WatchedEventBus:
    return WatchedEventBus()


@pytest.fixture
def job_service(job_repo: JobRepository, event_bus: WatchedEventBus) -> JobService:
    return JobService(job_repository=job_repo, event_bus=event_bus, scope="u")


async def _insert_games(game_repo: GameRepository, *specs: tuple[str, str, str]):
    await game_repo.insert_games(
        make_game_metadata(game_id, source=source, username=username)
        for game_id, source, username in specs
    )


async def _insert_alice_games(game_repo: GameRepository, *game_ids: str):
    await _insert_games(
        game_repo, *((game_id, "lichess", "alice") for game_id in game_ids)
    )


class TestAnalyzeGamesJob:
    async def test_analyzes_skips_and_fails_games_and_flags_the_done_ones(
        self,
        job_repo: JobRepository,
        job_service: JobService,
        game_repo: GameRepository,
        analysis_repo: AnalysisRepository,
        event_bus: WatchedEventBus,
        coordinator: WorkCoordinator,
    ):
        await _insert_alice_games(game_repo, "new", "stale", "bad")
        # Analysis written but the analyzed flag never set, as after a crash between the two.
        await write_analysis(analysis_repo, "stale")
        analyzer = FakeAnalyzer(analysis_repo, game_repo, fail=frozenset(("bad",)))
        job_id = await job_service.create_job(JOB_TYPE_ANALYZE)
        job = AnalyzeGamesJob(
            job_service, game_repo, analysis_repo, analyzer, event_bus, coordinator
        )

        result = await job.execute(job_id)

        assert result == {"analyzed": 1, "skipped": 1, "failed": 1}
        assert sorted(analyzer.analyzed) == ["bad", "new"]
        assert await game_repo.list_unanalyzed_game_ids() == ["bad"]
        row = await job_repo.get_job(job_id)
        assert row is not None
        assert row.status == JOB_STATUS_COMPLETED
        assert (row.progress_current, row.progress_total) == (3, 3)

    async def test_engine_timeout_counts_as_failed_and_advances_progress(
        self,
        job_repo: JobRepository,
        job_service: JobService,
        game_repo: GameRepository,
        analysis_repo: AnalysisRepository,
        event_bus: WatchedEventBus,
    ):
        await _insert_alice_games(game_repo, "hang")
        analyzer = FakeAnalyzer(
            analysis_repo, game_repo, on_analyze=asyncio.Event().wait
        )
        job_id = await job_service.create_job(JOB_TYPE_ANALYZE)

        async with _pool(task_timeout=0.05) as pool:
            job = AnalyzeGamesJob(
                job_service, game_repo, analysis_repo, analyzer, event_bus, pool
            )
            result = await job.execute(job_id)

        assert result == {"analyzed": 0, "skipped": 0, "failed": 1}
        assert await game_repo.list_unanalyzed_game_ids() == ["hang"]
        row = await job_repo.get_job(job_id)
        assert row is not None
        assert (row.status, row.progress_current, row.progress_total) == (
            JOB_STATUS_COMPLETED,
            1,
            1,
        )

    async def test_analyzes_only_the_requested_source_and_username(
        self,
        job_service: JobService,
        game_repo: GameRepository,
        analysis_repo: AnalysisRepository,
        event_bus: WatchedEventBus,
        coordinator: WorkCoordinator,
    ):
        await _insert_games(
            game_repo,
            ("mine", "lichess", "alice"),
            ("other-user", "lichess", "bob"),
            ("other-site", "chesscom", "alice"),
        )
        analyzer = FakeAnalyzer(analysis_repo, game_repo)
        job_id = await job_service.create_job(JOB_TYPE_ANALYZE)
        job = AnalyzeGamesJob(
            job_service, game_repo, analysis_repo, analyzer, event_bus, coordinator
        )

        await job.execute(job_id, source="lichess", username="alice")

        assert analyzer.analyzed == ["mine"]

    async def test_nothing_to_analyze_completes_the_job(
        self,
        job_repo: JobRepository,
        job_service: JobService,
        game_repo: GameRepository,
        analysis_repo: AnalysisRepository,
        event_bus: WatchedEventBus,
        coordinator: WorkCoordinator,
    ):
        job_id = await job_service.create_job(JOB_TYPE_ANALYZE)
        job = AnalyzeGamesJob(
            job_service,
            game_repo,
            analysis_repo,
            FakeAnalyzer(analysis_repo, game_repo),
            event_bus,
            coordinator,
        )

        assert await job.execute(job_id) == {"analyzed": 0, "skipped": 0}
        row = await job_repo.get_job(job_id)
        assert row is not None
        assert row.status == JOB_STATUS_COMPLETED


class TestAnalyzeGamesJobStop:
    async def test_stop_skips_the_remaining_games(
        self,
        job_repo: JobRepository,
        job_service: JobService,
        game_repo: GameRepository,
        analysis_repo: AnalysisRepository,
        event_bus: WatchedEventBus,
        coordinator: WorkCoordinator,
    ):
        await _insert_alice_games(game_repo, "g1", "g2", "g3")
        job_id = await job_service.create_job(JOB_TYPE_ANALYZE)

        async def stop_during_first_game() -> None:
            await event_bus.subscribed.wait()
            await job_service.update_job_status(job_id, JOB_STATUS_FAILED, "Cancelled")
            # The watcher unsubscribes right after it flags the cancellation.
            async with asyncio.timeout(2):
                await event_bus.unsubscribed.wait()

        analyzer = FakeAnalyzer(
            analysis_repo, game_repo, on_analyze=stop_during_first_game
        )
        job = AnalyzeGamesJob(
            job_service, game_repo, analysis_repo, analyzer, event_bus, coordinator
        )

        await job.execute(job_id, game_ids=["g1", "g2", "g3"])

        assert analyzer.analyzed == ["g1"]
        row = await job_repo.get_job(job_id)
        assert row is not None
        assert row.status == JOB_STATUS_FAILED

    async def test_another_job_failing_does_not_stop_this_one(
        self,
        job_service: JobService,
        game_repo: GameRepository,
        analysis_repo: AnalysisRepository,
        event_bus: WatchedEventBus,
        coordinator: WorkCoordinator,
    ):
        await _insert_alice_games(game_repo, "g1", "g2")
        job_id = await job_service.create_job(JOB_TYPE_ANALYZE)
        other_job_id = await job_service.create_job(JOB_TYPE_ANALYZE)

        async def fail_the_other_job() -> None:
            await event_bus.subscribed.wait()
            await job_service.update_job_status(other_job_id, JOB_STATUS_FAILED)
            await event_bus.drained()

        analyzer = FakeAnalyzer(analysis_repo, game_repo, on_analyze=fail_the_other_job)
        job = AnalyzeGamesJob(
            job_service, game_repo, analysis_repo, analyzer, event_bus, coordinator
        )

        result = await job.execute(job_id, game_ids=["g1", "g2"])

        assert analyzer.analyzed == ["g1", "g2"]
        assert result == {"analyzed": 2, "skipped": 0, "failed": 0}
