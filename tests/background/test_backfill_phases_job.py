from __future__ import annotations

from pathlib import Path

from blunder_tutor.background.jobs.backfill_phases import BackfillPhasesJob
from blunder_tutor.constants import JOB_STATUS_COMPLETED, JOB_TYPE_BACKFILL_PHASES
from blunder_tutor.events.event_bus import EventBus
from blunder_tutor.repositories.analysis import AnalysisRepository
from blunder_tutor.repositories.game_repository import GameRepository
from blunder_tutor.repositories.job_repository import JobRepository
from blunder_tutor.services.job_service import JobService
from tests.helpers.factories import make_analyzed_move
from tests.helpers.seeding import insert_game_index_row


async def _write_moves_without_phase(repo: AnalysisRepository, game_id: str) -> None:
    await repo.write_analysis(
        game_id=game_id,
        pgn_path="",
        analyzed_at="2026-01-01T00:00:00Z",
        engine_path="",
        depth=10,
        time_limit=None,
        thresholds={"inaccuracy": 50, "mistake": 100, "blunder": 200},
        moves=[make_analyzed_move(1), make_analyzed_move(2)],
    )


async def test_writes_phases_and_survives_an_unloadable_game(
    db_path: Path,
    job_repo: JobRepository,
    analysis_repo: AnalysisRepository,
    game_repo: GameRepository,
):
    insert_game_index_row(db_path, game_id="good", pgn_content="1. e4 e5 *")
    await _write_moves_without_phase(analysis_repo, "a-missing")
    await _write_moves_without_phase(analysis_repo, "good")
    job_service = JobService(job_repository=job_repo, event_bus=EventBus(), scope="u")
    job_id = await job_service.create_job(JOB_TYPE_BACKFILL_PHASES)

    result = await BackfillPhasesJob(job_service, analysis_repo, game_repo).execute(
        job_id
    )

    assert result == {"games_processed": 2, "moves_updated": 2}
    assert await analysis_repo.get_game_ids_missing_phase() == ["a-missing"]
    job = await job_repo.get_job(job_id)
    assert job is not None
    assert job.status == JOB_STATUS_COMPLETED
