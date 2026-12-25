"""Pytest configuration and shared fixtures for tests."""

from __future__ import annotations

import os
import tempfile
from collections.abc import AsyncGenerator, Generator
from contextlib import contextmanager
from pathlib import Path

import pytest
import sentry_sdk
from fastapi.testclient import TestClient

from blunder_tutor.errors import PuzzleNotFoundError
from blunder_tutor.migrations import run_migrations
from blunder_tutor.repositories.analysis import AnalysisRepository
from blunder_tutor.repositories.game_repository import GameRepository
from blunder_tutor.repositories.job_repository import JobRepository
from blunder_tutor.repositories.profile import SqliteProfileRepository
from blunder_tutor.repositories.puzzle_attempt_repository import PuzzleAttemptRepository
from blunder_tutor.repositories.settings import SettingsRepository
from blunder_tutor.repositories.srs_repository import SrsRepository
from blunder_tutor.repositories.starred_puzzle_repository import StarredPuzzleRepository
from blunder_tutor.repositories.stats_repository import StatsRepository
from blunder_tutor.services.analysis_service import AnalysisService
from blunder_tutor.services.puzzle_service import PuzzleService
from blunder_tutor.trainer import BlunderFilter, BlunderPuzzle, Trainer
from blunder_tutor.web.config import AppConfig, DataConfig, EngineConfig
from blunder_tutor.web.dependencies import engine_limit, get_puzzle_service
from blunder_tutor.web.resources import app_resources
from tests.helpers.engine import fastapi_app, make_test_client


@pytest.fixture(autouse=True)
def _no_sentry_in_tests() -> None:
    """Belt-and-braces: catch any test that inadvertently initializes Sentry.

    `init_observability` short-circuits when its config is disabled (the
    default in tests, since `SENTRY_ENABLED` is unset). If this assertion
    ever trips, something is calling `sentry_sdk.init` that should not be —
    fix the source, do not suppress the assert.
    """
    assert not sentry_sdk.get_client().is_active(), (
        "Sentry client is active during a test — observability must stay "
        "off in the test suite. Check that no fixture sets SENTRY_ENABLED "
        "or SENTRY_DSN, and that init_observability is not invoked."
    )


@pytest.fixture(autouse=True)
def _disable_event_coalescing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Run the suite un-coalesced unless a test opts in.

    The WS broadcast path defaults to a 500ms coalescing window in
    production; under that window any app-fixture test that publishes a
    coalesced event (stats/traps/training/job.progress) and expects
    same-tick WS delivery would flake. `EVENT_COALESCE_WINDOW_MS=0`
    makes coalescing a strict pass-through — the regression-safety mode
    asserted by TREK-130. Coalescing tests inject an explicit
    `coalesce_window_ms` into `ConnectionManager` and ignore this.
    """
    if "EVENT_COALESCE_WINDOW_MS" not in os.environ:
        monkeypatch.setenv("EVENT_COALESCE_WINDOW_MS", "0")


@pytest.fixture
def temp_dir() -> Generator[Path]:
    """Provide a temporary directory that cleans up after the test."""
    with tempfile.TemporaryDirectory() as tmp_dir_path:
        yield Path(tmp_dir_path)


@pytest.fixture
def db_path(temp_dir: Path) -> Path:
    path = temp_dir / "test.sqlite"
    run_migrations(path)
    return path


@pytest.fixture
def test_config(db_path: Path) -> AppConfig:
    """Provide a test configuration object.

    Note: This config uses a mock engine path. Tests that require
    an actual chess engine should skip or mock the engine.
    """
    return AppConfig(
        username="testuser",
        engine_path="/usr/bin/stockfish",  # Mock path
        engine=EngineConfig(
            path="/usr/bin/stockfish",
            depth=10,
            time_limit=1.0,
        ),
        data=DataConfig(
            db_path=db_path,
            template_dir=Path(__file__).parent.parent / "templates",
        ),
    )


@pytest.fixture
async def analysis_repo(db_path: Path) -> AsyncGenerator[AnalysisRepository]:
    repo = AnalysisRepository(db_path)
    yield repo
    await repo.close()


@pytest.fixture
async def game_repo(db_path: Path) -> AsyncGenerator[GameRepository]:
    repo = GameRepository(db_path)
    yield repo
    await repo.close()


@pytest.fixture
async def puzzle_attempt_repo(db_path: Path) -> AsyncGenerator[PuzzleAttemptRepository]:
    repo = PuzzleAttemptRepository(db_path)
    yield repo
    await repo.close()


@pytest.fixture
async def stats_repo(db_path: Path) -> AsyncGenerator[StatsRepository]:
    repo = StatsRepository(db_path)
    yield repo
    await repo.close()


@pytest.fixture
async def job_repo(db_path: Path) -> AsyncGenerator[JobRepository]:
    repo = JobRepository(db_path)
    yield repo
    await repo.close()


@pytest.fixture
async def profile_repo(db_path: Path) -> AsyncGenerator[SqliteProfileRepository]:
    repo = SqliteProfileRepository(db_path)
    yield repo
    await repo.close()


@pytest.fixture
async def settings_repo(db_path: Path) -> AsyncGenerator[SettingsRepository]:
    repo = SettingsRepository(db_path)
    yield repo
    await repo.close()


@pytest.fixture
async def starred_repo(db_path: Path) -> AsyncGenerator[StarredPuzzleRepository]:
    repo = StarredPuzzleRepository(db_path)
    yield repo
    await repo.close()


@pytest.fixture
async def srs_repo(db_path: Path) -> AsyncGenerator[SrsRepository]:
    repo = SrsRepository(db_path)
    yield repo
    await repo.close()


@pytest.fixture
async def trainer(
    game_repo: GameRepository,
    puzzle_attempt_repo: PuzzleAttemptRepository,
    analysis_repo: AnalysisRepository,
) -> Trainer:
    return Trainer(
        games=game_repo,
        attempts=puzzle_attempt_repo,
        analysis=analysis_repo,
    )


@pytest.fixture
def app(test_config: AppConfig) -> Generator[TestClient]:
    yield from make_test_client(test_config)


SUBMIT_PUZZLE_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"


CHESS960_PUZZLE_FEN = "nrbbqk1r/pppppp1p/7n/6p1/6P1/7N/PPPPPP1P/NRBBQK1R w KQkq - 2 3"

_STUB_PUZZLES: dict[tuple[str, int], BlunderPuzzle] = {
    ("g1", 1): BlunderPuzzle(
        game_id="g1",
        ply=1,
        blunder_uci="g2g4",
        blunder_san="g4",
        fen=SUBMIT_PUZZLE_FEN,
        source="lichess",
        username="testuser",
        eval_before=20,
        eval_after=-300,
        cp_loss=320,
        player_color="white",
        best_move_uci="e2e4",
        best_move_san="e4",
        best_line="e4 e5",
        best_move_eval=30,
    ),
    # Chess960: king f1, rook h1; castling is only legal in Chess960 mode.
    ("g960", 5): BlunderPuzzle(
        game_id="g960",
        ply=5,
        blunder_uci="f2f4",
        blunder_san="f4",
        fen=CHESS960_PUZZLE_FEN,
        source="lichess",
        username="testuser",
        eval_before=10,
        eval_after=-250,
        cp_loss=260,
        player_color="white",
        best_move_uci="f1h1",
        best_move_san="O-O",
        best_line="O-O",
        best_move_eval=15,
    ),
}


class _StubTrainer:
    """Serves the stored puzzles in `_STUB_PUZZLES`."""

    async def pick_random_blunder(
        self, filters: BlunderFilter | None = None
    ) -> BlunderPuzzle:
        return next(iter(_STUB_PUZZLES.values()))

    async def get_specific_blunder(self, game_id: str, ply: int) -> BlunderPuzzle:
        puzzle = _STUB_PUZZLES.get((game_id, ply))
        if puzzle is None:
            raise PuzzleNotFoundError(f"No analysis found for game {game_id} ply {ply}")
        return puzzle


@pytest.fixture
def submit_app(app: TestClient) -> Generator[TestClient]:
    with stub_puzzles(app):
        yield app


@contextmanager
def stub_puzzles(client: TestClient) -> Generator[None]:
    app_res = app_resources(fastapi_app(client))
    service = PuzzleService(
        trainer=_StubTrainer(),
        analysis_service=AnalysisService(
            app_res.work_coordinator, engine_limit(app_res.config)
        ),
    )
    fastapi_app(client).dependency_overrides[get_puzzle_service] = lambda: service
    yield
    fastapi_app(client).dependency_overrides.pop(get_puzzle_service, None)


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "asyncio: mark test as async (requires pytest-asyncio)",
    )
