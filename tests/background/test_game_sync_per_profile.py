from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from blunder_tutor.background.jobs.import_games import ImportGamesJob
from blunder_tutor.background.jobs.sync_games import SyncGamesJob
from blunder_tutor.constants import (
    JOB_STATUS_COMPLETED,
    JOB_STATUS_FAILED,
    JOB_TYPE_IMPORT,
    JOB_TYPE_SYNC,
)
from blunder_tutor.events.event_bus import EventBus
from blunder_tutor.repositories.game_repository import GameRepository
from blunder_tutor.repositories.game_types import GameMetadata
from blunder_tutor.repositories.job_repository import JobRepository
from blunder_tutor.repositories.profile import SqliteProfileRepository
from blunder_tutor.repositories.settings import SettingsRepository
from blunder_tutor.services.job_service import JobService
from tests.helpers.auth import TEST_USER_ID
from tests.helpers.factories import make_game_metadata


def _read_game_rows(db: Path) -> list[tuple]:
    with closing(sqlite3.connect(str(db))) as conn:
        return conn.execute(
            "SELECT game_id, source, username, profile_id "
            "FROM game_index_cache ORDER BY game_id"
        ).fetchall()


def _make_game(game_id: str, *, source: str, username: str) -> GameMetadata:
    return make_game_metadata(
        game_id,
        source=source,
        username=username,
        white=username,
        date="2026-04-30",
        end_time_utc="2026-04-30T12:00:00",
        pgn_content='[Event "Test"]\n1. e4 *',
    )


@pytest.fixture
async def job_service(job_repo: JobRepository, event_bus: EventBus) -> JobService:
    return JobService(job_repository=job_repo, event_bus=event_bus, scope="testuser")


@pytest.fixture
async def job_id(job_service: JobService) -> str:
    return await job_service.create_job(JOB_TYPE_IMPORT)


FetchResult = tuple[list[GameMetadata], dict]


def _stub_fetcher(captured: dict[str, Any], games: list[GameMetadata]):
    """Record the call args + return the supplied games tuple shape."""

    async def _fetch(
        username: str,
        max_games: int,
        *,
        since: Any = None,
        progress_callback: Any = None,
    ) -> FetchResult:
        captured["username"] = username
        captured["max_games"] = max_games
        captured["since"] = since
        if progress_callback is not None:
            await progress_callback(len(games), len(games))
        return games, {}

    return _fetch


class TestImportPerProfile:
    async def test_uses_profile_username_and_tags_inserted_rows(
        self,
        profile_repo: SqliteProfileRepository,
        settings_repo: SettingsRepository,
        game_repo: GameRepository,
        job_service: JobService,
        job_id: str,
        db_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ):
        profile = await profile_repo.create("lichess", "alice", make_primary=True)
        captured: dict[str, Any] = {}
        games = [_make_game("g1", source="lichess", username="alice")]
        monkeypatch.setattr(
            "blunder_tutor.background.jobs.import_games.lichess.fetch",
            _stub_fetcher(captured, games),
        )

        job = ImportGamesJob(
            job_service=job_service,
            settings_repo=settings_repo,
            game_repo=game_repo,
            profile_repo=profile_repo,
            user_id=TEST_USER_ID,
        )
        result = await job.execute(job_id=job_id, profile_id=profile.id)

        assert result == {"stored": 1, "skipped": 0}
        assert captured["username"] == "alice"
        rows = _read_game_rows(db_path)
        assert rows == [("g1", "lichess", "alice", profile.id)]

    async def test_per_profile_max_games_overrides_global(
        self,
        profile_repo: SqliteProfileRepository,
        settings_repo: SettingsRepository,
        game_repo: GameRepository,
        job_service: JobService,
        job_id: str,
        monkeypatch: pytest.MonkeyPatch,
    ):
        profile = await profile_repo.create("lichess", "alice")
        await profile_repo.update_preferences(profile.id, sync_max_games=50)
        await settings_repo.write_setting("sync_max_games", "200")
        captured: dict[str, Any] = {}
        monkeypatch.setattr(
            "blunder_tutor.background.jobs.import_games.lichess.fetch",
            _stub_fetcher(captured, []),
        )

        job = ImportGamesJob(
            job_service=job_service,
            settings_repo=settings_repo,
            game_repo=game_repo,
            profile_repo=profile_repo,
            user_id=TEST_USER_ID,
        )
        await job.execute(job_id=job_id, profile_id=profile.id)

        assert captured["max_games"] == 50

    async def test_null_profile_max_games_falls_back_to_global(
        self,
        profile_repo: SqliteProfileRepository,
        settings_repo: SettingsRepository,
        game_repo: GameRepository,
        job_service: JobService,
        job_id: str,
        monkeypatch: pytest.MonkeyPatch,
    ):
        profile = await profile_repo.create("lichess", "alice")
        # `sync_max_games` left NULL on the profile.
        await settings_repo.write_setting("sync_max_games", "200")
        captured: dict[str, Any] = {}
        monkeypatch.setattr(
            "blunder_tutor.background.jobs.import_games.lichess.fetch",
            _stub_fetcher(captured, []),
        )

        job = ImportGamesJob(
            job_service=job_service,
            settings_repo=settings_repo,
            game_repo=game_repo,
            profile_repo=profile_repo,
            user_id=TEST_USER_ID,
        )
        await job.execute(job_id=job_id, profile_id=profile.id)

        assert captured["max_games"] == 200

    async def test_legacy_payload_without_profile_id_still_works(
        self,
        profile_repo: SqliteProfileRepository,
        settings_repo: SettingsRepository,
        game_repo: GameRepository,
        job_service: JobService,
        job_id: str,
        db_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ):
        captured: dict[str, Any] = {}
        games = [_make_game("g-legacy", source="lichess", username="bob")]
        monkeypatch.setattr(
            "blunder_tutor.background.jobs.import_games.lichess.fetch",
            _stub_fetcher(captured, games),
        )

        job = ImportGamesJob(
            job_service=job_service,
            settings_repo=settings_repo,
            game_repo=game_repo,
            profile_repo=profile_repo,
            user_id=TEST_USER_ID,
        )
        result = await job.execute(
            job_id=job_id, source="lichess", username="bob", max_games=50
        )

        assert result == {"stored": 1, "skipped": 0}
        assert captured["username"] == "bob"
        # Legacy path leaves `profile_id` NULL on inserted rows.
        rows = _read_game_rows(db_path)
        assert rows == [("g-legacy", "lichess", "bob", None)]

    async def test_missing_profile_completes_job(
        self,
        profile_repo: SqliteProfileRepository,
        settings_repo: SettingsRepository,
        game_repo: GameRepository,
        job_service: JobService,
        job_id: str,
    ):
        job = ImportGamesJob(
            job_service=job_service,
            settings_repo=settings_repo,
            game_repo=game_repo,
            profile_repo=profile_repo,
            user_id=TEST_USER_ID,
        )
        await job.execute(job_id=job_id, profile_id=999)

        job = await job_service.get_job(job_id)
        assert job is not None
        assert job.status == JOB_STATUS_COMPLETED


class TestSyncPerProfile:
    async def test_with_profile_id_targets_only_that_profile(
        self,
        profile_repo: SqliteProfileRepository,
        settings_repo: SettingsRepository,
        game_repo: GameRepository,
        job_service: JobService,
        db_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ):
        target = await profile_repo.create("lichess", "alice", make_primary=True)
        await profile_repo.create("chesscom", "alice")
        captured: dict[str, Any] = {}
        games = [_make_game("g-sync", source="lichess", username="alice")]
        monkeypatch.setattr(
            "blunder_tutor.background.jobs.sync_games.lichess.fetch",
            _stub_fetcher(captured, games),
        )

        async def _chesscom_should_not_be_called(*_args, **_kwargs):
            raise AssertionError("chesscom fetcher invoked for lichess profile")

        monkeypatch.setattr(
            "blunder_tutor.background.jobs.sync_games.chesscom.fetch",
            _chesscom_should_not_be_called,
        )

        job_id = await job_service.create_job(
            job_type=JOB_TYPE_SYNC,
            username=target.username,
            source=target.platform,
        )
        job = SyncGamesJob(
            job_service=job_service,
            settings_repo=settings_repo,
            game_repo=game_repo,
            profile_repo=profile_repo,
            user_id=TEST_USER_ID,
        )
        result = await job.execute(job_id=job_id, profile_id=target.id)

        assert result == {"stored": 1, "skipped": 0}
        rows = _read_game_rows(db_path)
        assert rows == [("g-sync", "lichess", "alice", target.id)]

    async def test_stopped_while_pending_skips_fetch(
        self,
        profile_repo: SqliteProfileRepository,
        settings_repo: SettingsRepository,
        game_repo: GameRepository,
        job_service: JobService,
        monkeypatch: pytest.MonkeyPatch,
    ):
        async def _fetch_should_not_be_called(*_args, **_kwargs):
            raise AssertionError("fetcher invoked for a job stopped while pending")

        monkeypatch.setattr(
            "blunder_tutor.background.jobs.sync_games.lichess.fetch",
            _fetch_should_not_be_called,
        )
        profile = await profile_repo.create("lichess", "alice", make_primary=True)
        job_id = await job_service.create_job(job_type=JOB_TYPE_SYNC)
        await job_service.update_job_status(job_id, JOB_STATUS_FAILED, "Cancelled")
        job = SyncGamesJob(
            job_service=job_service,
            settings_repo=settings_repo,
            game_repo=game_repo,
            profile_repo=profile_repo,
            user_id=TEST_USER_ID,
        )

        result = await job.execute(job_id=job_id, profile_id=profile.id)

        assert result is None
        stopped = await job_service.get_job(job_id)
        assert stopped is not None
        assert stopped.status == JOB_STATUS_FAILED

    async def test_parent_job_lifecycled_to_completed(
        self,
        profile_repo: SqliteProfileRepository,
        settings_repo: SettingsRepository,
        game_repo: GameRepository,
        job_service: JobService,
        monkeypatch: pytest.MonkeyPatch,
    ):
        # Regression for the orphan-PENDING parent: prior to TREK-XX the
        # per-profile sync created a *child* job and lifecycled that, leaving
        # the caller-visible parent stuck at "pending" forever.
        profile = await profile_repo.create("lichess", "alice")
        monkeypatch.setattr(
            "blunder_tutor.background.jobs.sync_games.lichess.fetch",
            _stub_fetcher({}, []),
        )

        parent_job_id = await job_service.create_job(
            job_type=JOB_TYPE_SYNC,
            username=profile.username,
            source=profile.platform,
        )
        job = SyncGamesJob(
            job_service=job_service,
            settings_repo=settings_repo,
            game_repo=game_repo,
            profile_repo=profile_repo,
            user_id=TEST_USER_ID,
        )
        await job.execute(job_id=parent_job_id, profile_id=profile.id)

        parent = await job_service.get_job(parent_job_id)
        assert parent is not None
        assert parent.status == JOB_STATUS_COMPLETED

        # No phantom child row should be created — the parent IS the sync job.
        sync_jobs = await job_service.list_jobs(job_type=JOB_TYPE_SYNC)
        assert [row.job_id for row in sync_jobs] == [parent_job_id]

    async def test_dispatch_without_profile_id_marks_parent_failed_and_raises(
        self,
        profile_repo: SqliteProfileRepository,
        settings_repo: SettingsRepository,
        game_repo: GameRepository,
        job_service: JobService,
    ):
        # The legacy fan-out path (`/api/sync/start`) was removed; any sync
        # event reaching the runner without `profile_id` is a misconfigured
        # caller. The parent must be flipped to FAILED before raising so
        # the orphan-PENDING regression cannot recur.
        parent_job_id = await job_service.create_job(job_type=JOB_TYPE_SYNC)
        job = SyncGamesJob(
            job_service=job_service,
            settings_repo=settings_repo,
            game_repo=game_repo,
            profile_repo=profile_repo,
            user_id=TEST_USER_ID,
        )

        with pytest.raises(ValueError, match="profile_id"):
            await job.execute(job_id=parent_job_id)

        parent = await job_service.get_job(parent_job_id)
        assert parent is not None
        assert parent.status == JOB_STATUS_FAILED
        assert parent.error_message == "sync requires profile_id"

    async def test_missing_profile_completes_parent_with_zero_result(
        self,
        profile_repo: SqliteProfileRepository,
        settings_repo: SettingsRepository,
        game_repo: GameRepository,
        job_service: JobService,
    ):
        # Delete-race / stale dispatch: a profile may be removed between
        # event publish and runner pickup. The parent must still complete
        # so the UI's job list doesn't accumulate orphan PENDING rows.
        parent_job_id = await job_service.create_job(job_type=JOB_TYPE_SYNC)
        job = SyncGamesJob(
            job_service=job_service,
            settings_repo=settings_repo,
            game_repo=game_repo,
            profile_repo=profile_repo,
            user_id=TEST_USER_ID,
        )
        result = await job.execute(job_id=parent_job_id, profile_id=999)

        assert result == {"stored": 0, "skipped": 0}
        parent = await job_service.get_job(parent_job_id)
        assert parent is not None
        assert parent.status == JOB_STATUS_COMPLETED

    async def test_per_profile_max_games_override(
        self,
        profile_repo: SqliteProfileRepository,
        settings_repo: SettingsRepository,
        game_repo: GameRepository,
        job_service: JobService,
        monkeypatch: pytest.MonkeyPatch,
    ):
        profile = await profile_repo.create("lichess", "alice")
        await profile_repo.update_preferences(profile.id, sync_max_games=25)
        await settings_repo.write_setting("sync_max_games", "100")
        captured: dict[str, Any] = {}
        monkeypatch.setattr(
            "blunder_tutor.background.jobs.sync_games.lichess.fetch",
            _stub_fetcher(captured, []),
        )

        job_id = await job_service.create_job(
            job_type=JOB_TYPE_SYNC,
            username=profile.username,
            source=profile.platform,
        )
        job = SyncGamesJob(
            job_service=job_service,
            settings_repo=settings_repo,
            game_repo=game_repo,
            profile_repo=profile_repo,
            user_id=TEST_USER_ID,
        )
        await job.execute(job_id=job_id, profile_id=profile.id)

        assert captured["max_games"] == 25
