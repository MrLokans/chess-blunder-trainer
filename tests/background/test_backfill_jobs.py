from __future__ import annotations

from blunder_tutor.background.jobs.backfill_phases import BackfillPhasesJob
from blunder_tutor.constants import (
    JOB_STATUS_COMPLETED,
    JOB_TYPE_BACKFILL_PHASES,
    PHASE_ENDGAME,
    PHASE_OPENING,
)
from blunder_tutor.events.event_bus import EventBus
from blunder_tutor.repositories.analysis import AnalysisRepository
from blunder_tutor.repositories.game_repository import GameRepository
from blunder_tutor.repositories.job_repository import JobRepository
from blunder_tutor.services.job_service import JobService
from tests.helpers.factories import make_analyzed_move, make_game_metadata

PGN = "1. e4 e5 2. Nf3 Nc6 *"


async def _seed_analysis(
    game_repo: GameRepository,
    analysis_repo: AnalysisRepository,
    game_id: str,
    phases: list[int | None],
    *,
    with_game: bool = True,
) -> None:
    if with_game:
        await game_repo.insert_games([make_game_metadata(game_id, pgn_content=PGN)])
    await analysis_repo.write_analysis(
        game_id=game_id,
        pgn_path="",
        analyzed_at="2026-01-01",
        engine_path="",
        depth=20,
        time_limit=1.0,
        thresholds={"inaccuracy": 50, "mistake": 100, "blunder": 200},
        moves=[
            make_analyzed_move(ply, game_phase=phase)
            for ply, phase in enumerate(phases, start=1)
        ],
    )


async def _job_service(
    job_repo: JobRepository, job_type: str
) -> tuple[JobService, str]:
    service = JobService(job_repository=job_repo, event_bus=EventBus(), scope="u")
    return service, await service.create_job(job_type)


class TestBackfillPhasesJob:
    async def test_writes_missing_phases_and_keeps_existing_ones(
        self,
        job_repo: JobRepository,
        game_repo: GameRepository,
        analysis_repo: AnalysisRepository,
    ):
        await _seed_analysis(
            game_repo, analysis_repo, "g1", [None, PHASE_ENDGAME, None]
        )
        service, job_id = await _job_service(job_repo, JOB_TYPE_BACKFILL_PHASES)

        result = await BackfillPhasesJob(service, analysis_repo, game_repo).execute(
            job_id
        )

        assert result == {"games_processed": 1, "moves_updated": 2}
        phases = [move.game_phase for move in await analysis_repo.fetch_moves("g1")]
        assert phases == [PHASE_OPENING, PHASE_ENDGAME, PHASE_OPENING]
        assert await analysis_repo.get_game_ids_missing_phase() == []
        job = await job_repo.get_job(job_id)
        assert job is not None
        assert job.status == JOB_STATUS_COMPLETED

    async def test_missing_game_does_not_stop_the_rest(
        self,
        job_repo: JobRepository,
        game_repo: GameRepository,
        analysis_repo: AnalysisRepository,
    ):
        await _seed_analysis(game_repo, analysis_repo, "gone", [None], with_game=False)
        await _seed_analysis(game_repo, analysis_repo, "g2", [None])
        service, job_id = await _job_service(job_repo, JOB_TYPE_BACKFILL_PHASES)

        result = await BackfillPhasesJob(service, analysis_repo, game_repo).execute(
            job_id
        )

        assert result == {"games_processed": 2, "moves_updated": 1}
        assert await analysis_repo.get_game_ids_missing_phase() == ["gone"]
