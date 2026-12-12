"""Background job rows in background_jobs."""

from __future__ import annotations

import dataclasses


@dataclasses.dataclass(frozen=True, slots=True)
class JobSummary:
    job_id: str
    job_type: str
    status: str
    username: str | None
    source: str | None
    progress_current: int | None
    progress_total: int | None
    created_at: str
    started_at: str | None
    completed_at: str | None
    error_message: str | None


@dataclasses.dataclass(frozen=True, slots=True)
class Job(JobSummary):
    start_date: str | None
    end_date: str | None
    max_games: int | None
    result: dict[str, object] | None
