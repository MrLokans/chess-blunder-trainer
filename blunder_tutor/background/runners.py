from __future__ import annotations

import logging
from typing import Any

from fast_depends import Depends, inject

from blunder_tutor.analysis.logic import GameAnalyzer
from blunder_tutor.background.jobs.analyze_games import AnalyzeGamesJob
from blunder_tutor.background.jobs.backfill_eco import BackfillECOJob
from blunder_tutor.background.jobs.backfill_phases import BackfillPhasesJob
from blunder_tutor.background.jobs.backfill_tactics import BackfillTacticsJob
from blunder_tutor.background.jobs.backfill_traps import BackfillTrapsJob
from blunder_tutor.background.jobs.delete_all_data import DeleteAllDataJob
from blunder_tutor.background.jobs.import_games import ImportGamesJob
from blunder_tutor.background.jobs.import_pgn import ImportPgnJob
from blunder_tutor.background.jobs.stats_sync import StatsSyncJob
from blunder_tutor.background.jobs.sync_games import SyncGamesJob
from blunder_tutor.cache.scope import user_scope
from blunder_tutor.constants import (
    JOB_TYPE_ANALYZE,
    JOB_TYPE_BACKFILL_ECO,
    JOB_TYPE_BACKFILL_PHASES,
    JOB_TYPE_BACKFILL_TACTICS,
    JOB_TYPE_BACKFILL_TRAPS,
    JOB_TYPE_DELETE_ALL_DATA,
    JOB_TYPE_IMPORT,
    JOB_TYPE_IMPORT_PGN,
    JOB_TYPE_STATS_SYNC,
    JOB_TYPE_SYNC,
)
from blunder_tutor.core.dependencies import (
    get_analysis_repository,
    get_context,
    get_data_management_repository,
    get_event_bus,
    get_game_analyzer,
    get_game_repository,
    get_job_service,
    get_profile_repository,
    get_settings_repository,
    get_work_coordinator,
)
from blunder_tutor.events.event_bus import EventBus
from blunder_tutor.events.event_types import TrapsEvent
from blunder_tutor.repositories.analysis import AnalysisRepository
from blunder_tutor.repositories.data_management import DataManagementRepository
from blunder_tutor.repositories.game_repository import GameRepository
from blunder_tutor.repositories.profile import SqliteProfileRepository
from blunder_tutor.repositories.settings import SettingsRepository
from blunder_tutor.repositories.trap_repository import TrapRepository
from blunder_tutor.services.job_service import JobService

logger = logging.getLogger(__name__)


@inject
async def run_import_job(  # noqa: WPS211 — FastDepends @inject signature; each dependency is a parameter, the framework resolves them.
    job_id: str,
    job_service: JobService = Depends(get_job_service),
    settings_repo: SettingsRepository = Depends(get_settings_repository),
    game_repo: GameRepository = Depends(get_game_repository),
    profile_repo: SqliteProfileRepository = Depends(get_profile_repository),
    event_bus: EventBus = Depends(get_event_bus),
    source: str | None = None,
    username: str | None = None,
    max_games: int | None = None,
    profile_id: int | None = None,
) -> dict[str, Any] | None:
    ctx = get_context()
    job = ImportGamesJob(
        job_service=job_service,
        settings_repo=settings_repo,
        game_repo=game_repo,
        profile_repo=profile_repo,
        user_id=ctx.user_id,
        event_bus=event_bus,
    )
    payload: dict[str, Any] = {}
    if profile_id is not None:
        payload["profile_id"] = profile_id
    if source is not None:
        payload["source"] = source
    if username is not None:
        payload["username"] = username
    if max_games is not None:
        payload["max_games"] = max_games
    return await job.execute(job_id=job_id, **payload)


@inject
async def run_sync_job(
    job_id: str,
    job_service: JobService = Depends(get_job_service),
    settings_repo: SettingsRepository = Depends(get_settings_repository),
    game_repo: GameRepository = Depends(get_game_repository),
    profile_repo: SqliteProfileRepository = Depends(get_profile_repository),
    event_bus: EventBus = Depends(get_event_bus),
    profile_id: int | None = None,
) -> dict[str, Any] | None:
    ctx = get_context()
    job = SyncGamesJob(
        job_service=job_service,
        settings_repo=settings_repo,
        game_repo=game_repo,
        profile_repo=profile_repo,
        user_id=ctx.user_id,
        event_bus=event_bus,
    )
    payload: dict[str, Any] = {}
    if profile_id is not None:
        payload["profile_id"] = profile_id
    return await job.execute(job_id=job_id, **payload)


@inject
async def run_analyze_job(  # noqa: WPS211 — FastDepends @inject signature; each dependency is a parameter, the framework resolves them.
    job_id: str,
    job_service: JobService = Depends(get_job_service),
    game_repo: GameRepository = Depends(get_game_repository),
    analysis_repo: AnalysisRepository = Depends(get_analysis_repository),
    analyzer: GameAnalyzer = Depends(get_game_analyzer),
    game_ids: list[str] | None = None,
    source: str | None = None,
    username: str | None = None,
    steps: list[str] | None = None,
) -> dict[str, Any] | None:
    coordinator = get_work_coordinator()
    event_bus = get_event_bus()
    job = AnalyzeGamesJob(
        job_service=job_service,
        game_repo=game_repo,
        analysis_repo=analysis_repo,
        analyzer=analyzer,
        event_bus=event_bus,
        coordinator=coordinator,
    )
    return await job.execute(
        job_id=job_id,
        game_ids=game_ids,
        source=source,
        username=username,
        steps=steps,
    )


@inject
async def run_backfill_phases_job(
    job_id: str,
    job_service: JobService = Depends(get_job_service),
    analysis_repo: AnalysisRepository = Depends(get_analysis_repository),
    game_repo: GameRepository = Depends(get_game_repository),
) -> dict[str, Any] | None:
    ctx = get_context()
    job = BackfillPhasesJob(
        job_service=job_service,
        analysis_repo=analysis_repo,
        game_repo=game_repo,
        engine_path=ctx.engine_path,
    )
    return await job.execute(job_id=job_id)


@inject
async def run_backfill_eco_job(
    job_id: str,
    job_service: JobService = Depends(get_job_service),
    analysis_repo: AnalysisRepository = Depends(get_analysis_repository),
    game_repo: GameRepository = Depends(get_game_repository),
    force: bool = False,
) -> dict[str, Any] | None:
    ctx = get_context()
    job = BackfillECOJob(
        job_service=job_service,
        analysis_repo=analysis_repo,
        game_repo=game_repo,
        engine_path=ctx.engine_path,
    )
    return await job.execute(job_id=job_id, force=force)


@inject
async def run_delete_all_data_job(
    job_id: str,
    job_service: JobService = Depends(get_job_service),
    data_management_repo: DataManagementRepository = Depends(
        get_data_management_repository
    ),
) -> dict[str, Any] | None:
    job = DeleteAllDataJob(
        job_service=job_service,
        data_management_repo=data_management_repo,
    )
    return await job.execute(job_id=job_id)


@inject
async def run_backfill_tactics_job(
    job_id: str,
    job_service: JobService = Depends(get_job_service),
    analysis_repo: AnalysisRepository = Depends(get_analysis_repository),
    game_repo: GameRepository = Depends(get_game_repository),
) -> dict[str, Any] | None:
    job = BackfillTacticsJob(
        job_service=job_service,
        analysis_repo=analysis_repo,
        game_repo=game_repo,
    )
    return await job.execute(job_id=job_id)


@inject
async def run_backfill_traps_job(
    job_id: str,
    job_service: JobService = Depends(get_job_service),
    game_repo: GameRepository = Depends(get_game_repository),
    event_bus: EventBus = Depends(get_event_bus),
) -> dict[str, Any] | None:
    ctx = get_context()
    async with TrapRepository(db_path=ctx.db_path) as trap_repo:
        job = BackfillTrapsJob(
            job_service=job_service,
            game_repo=game_repo,
            trap_repo=trap_repo,
        )
        result = await job.execute(job_id=job_id)

        traps_event = TrapsEvent.create_traps_updated(scope=user_scope(ctx))
        await event_bus.publish(traps_event)

        return result


@inject
async def run_stats_sync_job(
    job_id: str,
    profile_id: int,
    profile_repo: SqliteProfileRepository = Depends(get_profile_repository),
) -> dict[str, Any] | None:
    job = StatsSyncJob(profile_repo=profile_repo)
    return await job.execute(job_id=job_id, profile_id=profile_id)


@inject
async def run_import_pgn_job(
    job_id: str,
    game_id: str,
    job_service: JobService = Depends(get_job_service),
    game_repo: GameRepository = Depends(get_game_repository),
    analysis_repo: AnalysisRepository = Depends(get_analysis_repository),
    analyzer: GameAnalyzer = Depends(get_game_analyzer),
    username: str = "",
) -> dict[str, Any] | None:
    coordinator = get_work_coordinator()
    event_bus = get_event_bus()
    job = ImportPgnJob(
        job_service=job_service,
        game_repo=game_repo,
        analysis_repo=analysis_repo,
        analyzer=analyzer,
        event_bus=event_bus,
        coordinator=coordinator,
    )
    return await job.execute(job_id=job_id, game_id=game_id, username=username)


JOB_RUNNERS = frozendict(
    {
        JOB_TYPE_IMPORT: run_import_job,
        JOB_TYPE_SYNC: run_sync_job,
        JOB_TYPE_ANALYZE: run_analyze_job,
        JOB_TYPE_BACKFILL_PHASES: run_backfill_phases_job,
        JOB_TYPE_BACKFILL_ECO: run_backfill_eco_job,
        JOB_TYPE_BACKFILL_TACTICS: run_backfill_tactics_job,
        JOB_TYPE_BACKFILL_TRAPS: run_backfill_traps_job,
        JOB_TYPE_DELETE_ALL_DATA: run_delete_all_data_job,
        JOB_TYPE_IMPORT_PGN: run_import_pgn_job,
        JOB_TYPE_STATS_SYNC: run_stats_sync_job,
    }
)
