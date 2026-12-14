from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, Awaitable, Callable
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from blunder_tutor.analysis.engine_pool import WorkCoordinator
from blunder_tutor.analysis.logic import GameAnalyzer
from blunder_tutor.analysis.pipeline.executor import PipelineReport
from blunder_tutor.background.jobs.analyze_games import AnalyzeGamesJob
from blunder_tutor.constants import (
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
from tests.helpers.factories import make_analyzed_move, make_game_metadata


class FakeAnalyzer(GameAnalyzer):
    def __init__(
        self,
        analysis_repo: AnalysisRepository,
        game_repo: GameRepository,
        fail: frozenset[str] = frozenset(),
        on_analyze: Callable[[], Awaitable[None]] | None = None,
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
    def __init__(self) -> None:
        super().__init__()
        self.subscribed = asyncio.Event()
        self.unsubscribed = asyncio.Event()

    async def subscribe(self, event_type=None) -> asyncio.Queue:
        queue = await super().subscribe(event_type)
        self.subscribed.set()
        return queue

    async def unsubscribe(self, queue: asyncio.Queue, event_type=None) -> None:
        await super().unsubscribe(queue, event_type)
        self.unsubscribed.set()


@pytest.fixture
async def coordinator() -> AsyncGenerator[WorkCoordinator]:
    async def spawn(path):
        return MagicMock(), make_pool_engine()

    with patch(
        "blunder_tutor.analysis.engine_pool.chess.engine.popen_uci", side_effect=spawn
    ):
        pool = WorkCoordinator("stockfish", pool_size=1)
        await pool.start()
        yield pool
        await pool.shutdown()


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


async def _write_analysis(analysis_repo: AnalysisRepository, game_id: str) -> None:
    await analysis_repo.write_analysis(
        game_id=game_id,
        pgn_path="",
        analyzed_at="2026-01-01",
        engine_path="",
        depth=20,
        time_limit=1.0,
        thresholds={"inaccuracy": 50, "mistake": 100, "blunder": 200},
        moves=[make_analyzed_move(1)],
    )


async def test_analyzes_skips_and_fails_games_and_flags_the_done_ones(
    job_repo: JobRepository,
    job_service: JobService,
    game_repo: GameRepository,
    analysis_repo: AnalysisRepository,
    event_bus: WatchedEventBus,
    coordinator: WorkCoordinator,
):
    await _insert_games(
        game_repo,
        ("new", "lichess", "alice"),
        ("stale", "lichess", "alice"),
        ("bad", "lichess", "alice"),
    )
    # Analysis written but the analyzed flag never set, as after a crash between the two.
    await _write_analysis(analysis_repo, "stale")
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


async def test_analyzes_only_the_requested_source_and_username(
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


async def test_stop_skips_the_remaining_games(
    job_repo: JobRepository,
    job_service: JobService,
    game_repo: GameRepository,
    analysis_repo: AnalysisRepository,
    event_bus: WatchedEventBus,
    coordinator: WorkCoordinator,
):
    await _insert_games(
        game_repo,
        ("g1", "lichess", "alice"),
        ("g2", "lichess", "alice"),
        ("g3", "lichess", "alice"),
    )
    job_id = await job_service.create_job(JOB_TYPE_ANALYZE)

    async def stop_during_first_game() -> None:
        await event_bus.subscribed.wait()
        await job_service.update_job_status(job_id, JOB_STATUS_FAILED, "Cancelled")
        # The watcher unsubscribes right after it flags the cancellation.
        async with asyncio.timeout(2):
            await event_bus.unsubscribed.wait()

    analyzer = FakeAnalyzer(analysis_repo, game_repo, on_analyze=stop_during_first_game)
    job = AnalyzeGamesJob(
        job_service, game_repo, analysis_repo, analyzer, event_bus, coordinator
    )

    await job.execute(job_id, game_ids=["g1", "g2", "g3"])

    assert analyzer.analyzed == ["g1"]
    row = await job_repo.get_job(job_id)
    assert row is not None
    assert row.status == JOB_STATUS_FAILED


async def test_engine_failure_counts_as_failed_and_ticks_progress():
    job = AnalyzeGamesJob(
        MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock(), MagicMock()
    )
    coordinator = MagicMock()
    coordinator.run_all = AsyncMock(return_value=[None, TimeoutError("engine")])
    progress = AsyncMock()

    results = await job._submit_all(
        ["g1", "g2"], None, coordinator, asyncio.Event(), progress
    )

    assert results["failed"] == 1
    progress.assert_awaited_once_with(1)
