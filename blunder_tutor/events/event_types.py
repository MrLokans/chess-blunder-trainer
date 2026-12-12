from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Any, Self

from blunder_tutor.auth import UserId
from blunder_tutor.utils.time import now_iso

# Wire keys of the event-data dict; `SCOPE_KEY` is public so readers don't re-spell it.
_TRIGGER_KEY = "trigger"
SCOPE_KEY = "scope"


class EventType(StrEnum):
    """Values are metric tags, so never build them dynamically; see
    docs/conventions/observability.md."""

    JOB_CREATED = "job.created"
    JOB_STATUS_CHANGED = "job.status_changed"
    JOB_PROGRESS_UPDATED = "job.progress_updated"
    JOB_COMPLETED = "job.completed"
    JOB_FAILED = "job.failed"
    JOB_EXECUTION_REQUESTED = "job.execution_requested"
    STATS_UPDATED = "stats.updated"
    TRAPS_UPDATED = "traps.updated"
    TRAINING_UPDATED = "training.updated"
    ELO_RATING_UPDATED = "elo_rating.updated"
    CACHE_INVALIDATED = "cache.invalidated"


@dataclass
class Event:
    type: EventType
    data: dict[str, Any]
    timestamp: str

    @classmethod
    def create(cls, event_type: EventType, data: dict[str, Any]) -> Self:
        return cls(type=event_type, data=data, timestamp=now_iso())

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class JobEvent(Event):
    @classmethod
    def create_status_changed(
        cls,
        job_id: str,
        job_type: str,
        status: str,
        error_message: str | None = None,
        *,
        scope: str,
    ) -> JobEvent:
        return cls(
            type=EventType.JOB_STATUS_CHANGED,
            data={
                SCOPE_KEY: scope,
                "job_id": job_id,
                "job_type": job_type,
                "status": status,
                "error_message": error_message,
            },
            timestamp=now_iso(),
        )

    @classmethod
    def create_progress_updated(
        cls, job_id: str, job_type: str, current: int, total: int, *, scope: str
    ) -> JobEvent:
        percent = int((current / total) * 100) if total > 0 else 0
        return cls(
            type=EventType.JOB_PROGRESS_UPDATED,
            data={
                SCOPE_KEY: scope,
                "job_id": job_id,
                "job_type": job_type,
                "current": current,
                "total": total,
                "percent": percent,
            },
            timestamp=now_iso(),
        )


@dataclass
class ProgressEvent(Event):
    """Progress update for a long-running job."""


@dataclass
class StatsEvent(Event):
    @classmethod
    def create_stats_updated(cls, scope: str) -> StatsEvent:
        return cls(
            type=EventType.STATS_UPDATED,
            data={_TRIGGER_KEY: "job_completed", SCOPE_KEY: scope},
            timestamp=now_iso(),
        )


@dataclass
class TrapsEvent(Event):
    @classmethod
    def create_traps_updated(cls, scope: str) -> TrapsEvent:
        return cls(
            type=EventType.TRAPS_UPDATED,
            data={_TRIGGER_KEY: "trap_detection_completed", SCOPE_KEY: scope},
            timestamp=now_iso(),
        )


@dataclass
class TrainingEvent(Event):
    @classmethod
    def create_training_updated(cls, scope: str) -> TrainingEvent:
        return cls(
            type=EventType.TRAINING_UPDATED,
            data={_TRIGGER_KEY: "puzzle_attempt", SCOPE_KEY: scope},
            timestamp=now_iso(),
        )


@dataclass
class EloRatingEvent(Event):
    # `trigger` is bounded for metric-tag cardinality (per
    # docs/conventions/observability.md) — extend the literal set, do not
    # build values dynamically.
    @classmethod
    def create_elo_rating_updated(cls, *, scope: str, trigger: str) -> EloRatingEvent:
        return cls(
            type=EventType.ELO_RATING_UPDATED,
            data={_TRIGGER_KEY: trigger, SCOPE_KEY: scope},
            timestamp=now_iso(),
        )


@dataclass
class CacheEvent(Event):
    @classmethod
    def create_cache_invalidated(cls, *, scope: str, tags: list[str]) -> CacheEvent:
        # `tags` are logical ("stats"), never scoped; scope has its own field so no
        # tenant id leaks to other connections.
        return cls(
            type=EventType.CACHE_INVALIDATED,
            data={SCOPE_KEY: scope, "tags": tags},
            timestamp=now_iso(),
        )


@dataclass
class JobExecutionRequestEvent(Event):
    @classmethod
    def create_execution_request(
        cls,
        job_id: str,
        job_type: str,
        user_id: UserId,
        **kwargs: Any,
    ) -> JobExecutionRequestEvent:
        return cls(
            type=EventType.JOB_EXECUTION_REQUESTED,
            data={
                SCOPE_KEY: user_id,
                "job_id": job_id,
                "job_type": job_type,
                "user_id": user_id,
                "kwargs": kwargs,
            },
            timestamp=now_iso(),
        )
