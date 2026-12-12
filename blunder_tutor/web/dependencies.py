from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Annotated

import chess.engine
from fastapi import Depends, HTTPException, Request, Response, status

from blunder_tutor.analysis.engine_pool import WorkCoordinator
from blunder_tutor.auth.fastapi import get_user_context
from blunder_tutor.cache.scope import set_cache_scope, user_scope
from blunder_tutor.events.event_bus import EventBus
from blunder_tutor.repositories.analysis import AnalysisRepository
from blunder_tutor.repositories.base import BaseDbRepository
from blunder_tutor.repositories.data_management import DataManagementRepository
from blunder_tutor.repositories.game_repository import GameRepository
from blunder_tutor.repositories.job_repository import JobRepository
from blunder_tutor.repositories.profile import (
    SqliteProfileRepository,
    get_demo_profile_repository,
)
from blunder_tutor.repositories.profile_types import ProfileRepository
from blunder_tutor.repositories.puzzle_attempt_repository import (
    PuzzleAttemptRepository,
)
from blunder_tutor.repositories.settings import SettingsRepository
from blunder_tutor.repositories.srs_repository import SrsRepository
from blunder_tutor.repositories.starred_puzzle_repository import (
    StarredPuzzleRepository,
)
from blunder_tutor.repositories.stats_repository import StatsRepository
from blunder_tutor.repositories.trap_repository import TrapRepository
from blunder_tutor.services.analysis_service import AnalysisService
from blunder_tutor.services.job_service import JobService
from blunder_tutor.services.puzzle_service import PuzzleService
from blunder_tutor.services.rating_history import RatingHistoryService
from blunder_tutor.services.srs_service import SrsService
from blunder_tutor.trainer import Trainer
from blunder_tutor.web.config import AppConfig
from blunder_tutor.web.request_helpers import get_user_db_path
from blunder_tutor.web.resources import resources


def _repo_dep[T: BaseDbRepository](cls: type[T]):

    async def factory(
        db_path: Annotated[Path, Depends(get_db_path)],
    ) -> AsyncGenerator[T]:
        async with cls(db_path=db_path) as repo:
            yield repo

    factory.__name__ = f"get_{cls.__name__}"
    return factory


def get_config(request: Request) -> AppConfig:
    return resources(request).config


def get_event_bus(request: Request) -> EventBus:
    return resources(request).event_bus


def get_db_path(request: Request) -> Path:
    """Missing means a misconfigured route: auth has already run."""
    db_path = get_user_db_path(request)
    if db_path is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="unauthorized"
        )
    return db_path


get_settings_repository = _repo_dep(SettingsRepository)
get_puzzle_attempt_repository = _repo_dep(PuzzleAttemptRepository)
get_stats_repository = _repo_dep(StatsRepository)
get_job_repository = _repo_dep(JobRepository)
get_game_repository = _repo_dep(GameRepository)
get_analysis_repository = _repo_dep(AnalysisRepository)
get_trap_repository = _repo_dep(TrapRepository)
get_starred_puzzle_repository = _repo_dep(StarredPuzzleRepository)
get_srs_repository = _repo_dep(SrsRepository)
get_data_management_repository = _repo_dep(DataManagementRepository)


async def get_profile_repository(  # noqa: WPS463 — FastAPI DI factory, not a getter; yields the repo into the request scope.
    request: Request,
) -> AsyncGenerator[ProfileRepository]:
    if resources(request).config.demo_mode:
        yield get_demo_profile_repository()
        return
    db_path = get_db_path(request)
    async with SqliteProfileRepository(db_path=db_path) as repo:
        yield repo


async def get_job_service(
    request: Request,
    job_repository: Annotated[JobRepository, Depends(get_job_repository)],
    event_bus: Annotated[EventBus, Depends(get_event_bus)],
) -> JobService:
    return JobService(
        job_repository=job_repository,
        event_bus=event_bus,
        scope=user_scope(get_user_context(request)),
    )


def get_work_coordinator(request: Request) -> WorkCoordinator:
    return resources(request).work_coordinator


def engine_limit(config: AppConfig) -> chess.engine.Limit:
    if config.engine.time_limit is not None:
        return chess.engine.Limit(time=config.engine.time_limit)
    return chess.engine.Limit(depth=config.engine.depth)


def get_engine_limit(request: Request) -> chess.engine.Limit:
    return engine_limit(resources(request).config)


def get_analysis_service(
    coordinator: Annotated[WorkCoordinator, Depends(get_work_coordinator)],
    limit: Annotated[chess.engine.Limit, Depends(get_engine_limit)],
) -> AnalysisService:
    return AnalysisService(coordinator=coordinator, limit=limit)


async def get_trainer(
    games: Annotated[GameRepository, Depends(get_game_repository)],
    attempts: Annotated[
        PuzzleAttemptRepository, Depends(get_puzzle_attempt_repository)
    ],
    analysis: Annotated[AnalysisRepository, Depends(get_analysis_repository)],
    srs: Annotated[SrsRepository, Depends(get_srs_repository)],
) -> Trainer:
    return Trainer(
        games=games,
        attempts=attempts,
        analysis=analysis,
        srs=srs,
    )


async def get_srs_service(
    srs_repo: Annotated[SrsRepository, Depends(get_srs_repository)],
) -> SrsService:
    return SrsService(srs_repo=srs_repo)


async def get_rating_history_service(
    profiles: Annotated[ProfileRepository, Depends(get_profile_repository)],
    games: Annotated[GameRepository, Depends(get_game_repository)],
) -> RatingHistoryService:
    return RatingHistoryService(profiles=profiles, games=games)


async def get_puzzle_service(
    trainer: Annotated[Trainer, Depends(get_trainer)],
    analysis_service: Annotated[AnalysisService, Depends(get_analysis_service)],
) -> PuzzleService:
    return PuzzleService(trainer=trainer, analysis_service=analysis_service)


async def set_request_scope(request: Request) -> None:
    set_cache_scope(request, user_scope(get_user_context(request)))


ConfigDep = Annotated[AppConfig, Depends(get_config)]
EventBusDep = Annotated[EventBus, Depends(get_event_bus)]
SettingsRepoDep = Annotated[SettingsRepository, Depends(get_settings_repository)]
PuzzleAttemptRepoDep = Annotated[
    PuzzleAttemptRepository, Depends(get_puzzle_attempt_repository)
]
StatsRepoDep = Annotated[StatsRepository, Depends(get_stats_repository)]
JobRepoDep = Annotated[JobRepository, Depends(get_job_repository)]
JobServiceDep = Annotated[JobService, Depends(get_job_service)]
GameRepoDep = Annotated[GameRepository, Depends(get_game_repository)]
AnalysisRepoDep = Annotated[AnalysisRepository, Depends(get_analysis_repository)]
WorkCoordinatorDep = Annotated[WorkCoordinator, Depends(get_work_coordinator)]
LimitDep = Annotated[chess.engine.Limit, Depends(get_engine_limit)]
AnalysisServiceDep = Annotated[AnalysisService, Depends(get_analysis_service)]
TrainerDep = Annotated[Trainer, Depends(get_trainer)]
PuzzleServiceDep = Annotated[PuzzleService, Depends(get_puzzle_service)]
RatingHistoryServiceDep = Annotated[
    RatingHistoryService, Depends(get_rating_history_service)
]
TrapRepoDep = Annotated[TrapRepository, Depends(get_trap_repository)]
StarredPuzzleRepoDep = Annotated[
    StarredPuzzleRepository, Depends(get_starred_puzzle_repository)
]
SrsRepoDep = Annotated[SrsRepository, Depends(get_srs_repository)]
SrsServiceDep = Annotated[SrsService, Depends(get_srs_service)]
DataManagementRepoDep = Annotated[
    DataManagementRepository, Depends(get_data_management_repository)
]
ProfileRepoDep = Annotated[ProfileRepository, Depends(get_profile_repository)]


async def check_engine_throttle(request: Request, response: Response) -> None:
    throttle = resources(request).engine_throttle
    await throttle(request, response)


EngineThrottleDep = Annotated[None, Depends(check_engine_throttle)]
DbPathDep = Annotated[Path, Depends(get_db_path)]
