from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import chess.pgn
import pytest

from blunder_tutor.background.jobs.backfill_eco import BackfillECOJob
from blunder_tutor.background.jobs.backfill_phases import BackfillPhasesJob
from blunder_tutor.constants import (
    JOB_STATUS_COMPLETED,
    JOB_STATUS_FAILED,
    JOB_TYPE_BACKFILL_ECO,
    JOB_TYPE_BACKFILL_PHASES,
    PHASE_ENDGAME,
    PHASE_OPENING,
)
from blunder_tutor.events.event_bus import EventBus
from blunder_tutor.repositories.analysis import AnalysisRepository
from blunder_tutor.repositories.game_repository import GameRepository
from blunder_tutor.repositories.job_repository import JobRepository
from blunder_tutor.services.job_service import JobService
from tests.helpers.factories import (
    make_analyzed_move,
    make_game_metadata,
    write_analysis,
)

PGN = "1. e4 e5 2. Nf3 Nc6 *"
NO_OPENING_PGN = "*"


async def _seed_analysis(
    game_repo: GameRepository,
    analysis_repo: AnalysisRepository,
    game_id: str,
    phases: list[int | None],
    *,
    with_game: bool = True,
    pgn: str = PGN,
    eco_code: str | None = None,
) -> None:
    if with_game:
        await game_repo.insert_games([make_game_metadata(game_id, pgn_content=pgn)])
    await write_analysis(
        analysis_repo,
        game_id,
        [
            make_analyzed_move(ply, game_phase=phase)
            for ply, phase in enumerate(phases, start=1)
        ],
        eco_code=eco_code,
    )


async def _job_service(
    job_repo: JobRepository, job_type: str
) -> tuple[JobService, str]:
    service = JobService(job_repository=job_repo, event_bus=EventBus(), scope="u")
    return service, await service.create_job(job_type)


class StopOnLoadGameRepo(GameRepository):
    """Stops the job the moment the first game is loaded, as a user's stop would."""

    def __init__(self, db_path: Path) -> None:
        super().__init__(db_path)
        self.job_service: JobService | None = None
        self.job_id = ""

    async def load_game(self, game_id: str) -> chess.pgn.Game:
        assert self.job_service is not None
        await self.job_service.update_job_status(
            self.job_id, JOB_STATUS_FAILED, "Cancelled by user"
        )
        return await super().load_game(game_id)


@pytest.fixture
async def stopping_game_repo(db_path: Path) -> AsyncIterator[StopOnLoadGameRepo]:
    repo = StopOnLoadGameRepo(db_path)
    yield repo
    await repo.close()


async def _stopped_run(
    stopping_game_repo: StopOnLoadGameRepo, job_repo: JobRepository, job_type: str
) -> tuple[JobService, str]:
    service, job_id = await _job_service(job_repo, job_type)
    stopping_game_repo.job_service = service
    stopping_game_repo.job_id = job_id
    return service, job_id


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

    async def test_stop_leaves_the_remaining_games(
        self,
        job_repo: JobRepository,
        game_repo: GameRepository,
        analysis_repo: AnalysisRepository,
        stopping_game_repo: StopOnLoadGameRepo,
    ):
        await _seed_analysis(game_repo, analysis_repo, "g1", [None])
        await _seed_analysis(game_repo, analysis_repo, "g2", [None])
        service, job_id = await _stopped_run(
            stopping_game_repo, job_repo, JOB_TYPE_BACKFILL_PHASES
        )
        job = BackfillPhasesJob(service, analysis_repo, stopping_game_repo)

        result = await job.execute(job_id)

        assert result == {"games_processed": 1, "moves_updated": 1}
        assert len(await analysis_repo.get_game_ids_missing_phase()) == 1
        row = await job_repo.get_job(job_id)
        assert row is not None
        assert row.status == JOB_STATUS_FAILED


class TestBackfillECOJob:
    async def test_counts_only_games_with_an_opening(
        self,
        job_repo: JobRepository,
        game_repo: GameRepository,
        analysis_repo: AnalysisRepository,
    ):
        await _seed_analysis(game_repo, analysis_repo, "g1", [0])
        await _seed_analysis(game_repo, analysis_repo, "g2", [0], pgn=NO_OPENING_PGN)
        service, job_id = await _job_service(job_repo, JOB_TYPE_BACKFILL_ECO)
        job = BackfillECOJob(service, analysis_repo, game_repo, engine_path="")

        result = await job.execute(job_id)

        assert result == {"games_processed": 2, "games_classified": 1}
        assert (await analysis_repo.get_game_eco("g1"))["eco_code"] == "C44"
        assert (await analysis_repo.get_game_eco("g2"))["eco_code"] is None
        assert await analysis_repo.get_game_ids_missing_eco() == []

    async def test_force_reclassifies_games_that_have_a_code(
        self,
        job_repo: JobRepository,
        game_repo: GameRepository,
        analysis_repo: AnalysisRepository,
    ):
        await _seed_analysis(game_repo, analysis_repo, "g1", [0], eco_code="A00")
        await analysis_repo.mark_steps_completed("g1", ["eco"])
        service, job_id = await _job_service(job_repo, JOB_TYPE_BACKFILL_ECO)
        job = BackfillECOJob(service, analysis_repo, game_repo, engine_path="")

        result = await job.execute(job_id, force=True)

        assert result == {"games_processed": 1, "games_classified": 1}
        assert (await analysis_repo.get_game_eco("g1"))["eco_code"] == "C44"

    async def test_force_does_not_count_a_game_it_could_not_load(
        self,
        job_repo: JobRepository,
        game_repo: GameRepository,
        analysis_repo: AnalysisRepository,
    ):
        await _seed_analysis(
            game_repo, analysis_repo, "gone", [0], with_game=False, eco_code="A00"
        )
        service, job_id = await _job_service(job_repo, JOB_TYPE_BACKFILL_ECO)
        job = BackfillECOJob(service, analysis_repo, game_repo, engine_path="")

        result = await job.execute(job_id, force=True)

        assert result == {"games_processed": 1, "games_classified": 0}

    async def test_stop_leaves_the_remaining_games(
        self,
        job_repo: JobRepository,
        game_repo: GameRepository,
        analysis_repo: AnalysisRepository,
        stopping_game_repo: StopOnLoadGameRepo,
    ):
        await _seed_analysis(game_repo, analysis_repo, "g1", [0])
        await _seed_analysis(game_repo, analysis_repo, "g2", [0])
        service, job_id = await _stopped_run(
            stopping_game_repo, job_repo, JOB_TYPE_BACKFILL_ECO
        )
        job = BackfillECOJob(service, analysis_repo, stopping_game_repo, engine_path="")

        result = await job.execute(job_id)

        assert result == {"games_processed": 1, "games_classified": 1}
        assert len(await analysis_repo.get_game_ids_missing_eco()) == 1
        row = await job_repo.get_job(job_id)
        assert row is not None
        assert row.status == JOB_STATUS_FAILED
