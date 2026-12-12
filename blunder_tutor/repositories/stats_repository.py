from __future__ import annotations

import dataclasses
import statistics
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, datetime, tzinfo

import aiosqlite

from blunder_tutor.analysis.tactics import PATTERN_LABELS
from blunder_tutor.constants import COLOR_LABELS, PHASE_LABELS
from blunder_tutor.repositories import stats_types
from blunder_tutor.repositories.base import BaseDbRepository
from blunder_tutor.utils.accuracy import MoveEvals, game_accuracy
from blunder_tutor.utils.date_utils import exclusive_end_bound
from blunder_tutor.utils.time_control import GAME_TYPE_LABELS

CATASTROPHIC_CP_LOSS = 500
WINNING_THRESHOLD_CP = 200
LOSING_THRESHOLD_CP = -200

COLLAPSE_BUCKET_SIZE = 5
COLLAPSE_MAX_BUCKET_START = 41

type _EcoKey = tuple[str, str | None]


@dataclasses.dataclass(frozen=True)
class StatsFilter:
    start_date: str | None = None
    end_date: str | None = None
    game_types: list[int] | None = None
    game_phases: list[int] | None = None

    def append_to(
        self,
        clause: str,
        params: list[object],
        *,
        table_alias: str = "g",
        moves_alias: str = "am",
        include_phase: bool = True,
    ) -> str:
        if self.start_date:
            clause += f" AND {table_alias}.end_time_utc >= ?"
            params.append(self.start_date)
        if self.end_date:
            clause += f" AND {table_alias}.end_time_utc < ?"
            params.append(exclusive_end_bound(self.end_date))
        if self.game_types:
            placeholders = ",".join("?" for _ in self.game_types)
            clause += f" AND {table_alias}.game_type IN ({placeholders})"
            params.extend(self.game_types)
        if include_phase and self.game_phases:
            placeholders = ",".join("?" for _ in self.game_phases)
            clause += f" AND {moves_alias}.game_phase IN ({placeholders})"
            params.extend(self.game_phases)
        return clause


@dataclasses.dataclass(frozen=True, slots=True)
class _BucketRow[T]:
    """One GROUP BY bucket of blunders."""

    key: T
    count: int
    avg_cp_loss: float | None


@dataclasses.dataclass(frozen=True, slots=True)
class _NormalizedBucketRow(_BucketRow[int | None]):
    """A bucket that also counts eligible games, for blunders-per-game rates."""

    game_count: int


@dataclasses.dataclass(frozen=True, slots=True)
class _BlunderSummary:
    count: int
    avg_cp_loss: float | None


@dataclasses.dataclass(frozen=True, slots=True)
class _GameCounts:
    total: int
    analyzed: int


@dataclasses.dataclass(slots=True)
class _EcoBucket:
    count: int = 0
    total_cp_loss: float = 0.0
    game_ids: set[str] = dataclasses.field(default_factory=set)


@dataclasses.dataclass(frozen=True, slots=True)
class _GameOutcome:
    had_advantage: bool
    converted: bool
    had_disadvantage: bool
    saved: bool


@dataclasses.dataclass(slots=True)
class _GameEvals:
    result: str | None
    is_white: bool
    evals: list[int] = dataclasses.field(default_factory=list)


PLAYER_SIDE_FILTER = """
    AND am.player = CASE
        WHEN LOWER(g.white) = LOWER(g.username) THEN 0
        WHEN LOWER(g.black) = LOWER(g.username) THEN 1
    END
"""


class StatsRepository(BaseDbRepository):
    async def get_overview_stats(
        self,
        filters: StatsFilter | None = None,
    ) -> stats_types.DashboardStats:
        criteria = filters or StatsFilter()  # noqa: WPS204 — coerce None to default; opt-arg pattern is the canonical entry-point shape across stats methods.
        game_params: list[object] = []
        game_where = criteria.append_to("WHERE 1=1", game_params, include_phase=False)

        game_counts = _row_to_game_counts(
            await self._fetch_one(
                f"""
                SELECT
                    COUNT(*) as total,
                    SUM(CASE WHEN analyzed = 1 THEN 1 ELSE 0 END) as analyzed
                FROM game_index_cache g
                {game_where}
                """,
                game_params,
            )
        )

        blunder_params: list[object] = []
        blunder_where = criteria.append_to(
            f"WHERE am.classification = 3 {PLAYER_SIDE_FILTER}",
            blunder_params,
        )
        total_blunders = await self._fetch_count(
            f"""
            SELECT COUNT(*)
            FROM analysis_moves am
            JOIN game_index_cache g ON am.game_id = g.game_id
            {blunder_where}
            """,
            blunder_params,
        )

        return stats_types.DashboardStats(
            total_games=game_counts.total,
            analyzed_games=game_counts.analyzed,
            total_blunders=total_blunders,
            pending_analysis=game_counts.total - game_counts.analyzed,
        )

    async def get_game_breakdown(
        self,
        source: str | None = None,
    ) -> tuple[stats_types.GameBreakdownItem, ...]:
        query = """
            SELECT
                source,
                username,
                COUNT(*) as total_games,
                SUM(CASE WHEN analyzed = 1 THEN 1 ELSE 0 END) as analyzed_games,
                COUNT(*) - SUM(CASE WHEN analyzed = 1 THEN 1 ELSE 0 END) as pending_games,
                MIN(end_time_utc) as oldest_game_date,
                MAX(end_time_utc) as newest_game_date
            FROM game_index_cache
            WHERE 1=1
        """
        params: list[object] = []
        if source:
            query += " AND source = ?"
            params.append(source)
        query += " GROUP BY source, username ORDER BY total_games DESC"

        rows = await self._fetch_rows(query, params)
        return tuple(_row_to_breakdown_item(row) for row in rows)

    async def get_blunder_breakdown(
        self,
        filters: StatsFilter | None = None,
    ) -> stats_types.BlunderBreakdown:
        criteria = filters or StatsFilter()
        params: list[object] = []
        query = criteria.append_to(
            f"""
            SELECT
                COUNT(*) as count,
                AVG(am.cp_loss) as avg_cp_loss
            FROM analysis_moves am
            JOIN game_index_cache g ON am.game_id = g.game_id
            WHERE am.classification = 3
            {PLAYER_SIDE_FILTER}
            """,
            params,
        )
        summary = _row_to_summary(await self._fetch_one(query, params))

        date_params: list[object] = []
        date_query = criteria.append_to(
            f"""
            SELECT
                DATE(g.end_time_utc) as date,
                COUNT(*) as count
            FROM analysis_moves am
            JOIN game_index_cache g ON am.game_id = g.game_id
            WHERE am.classification = 3
            AND g.end_time_utc IS NOT NULL
            {PLAYER_SIDE_FILTER}
            """,
            date_params,
        )
        date_query += " GROUP BY DATE(g.end_time_utc) ORDER BY date DESC LIMIT 30"
        date_rows = await self._fetch_rows(date_query, date_params)

        return stats_types.BlunderBreakdown(
            total_blunders=summary.count,
            avg_cp_loss=summary.avg_cp_loss or 0.0,
            blunders_by_date=tuple(_row_to_date_count(row) for row in date_rows),
        )

    async def get_analysis_progress(self) -> stats_types.AnalysisProgress:
        row = await self._fetch_one(
            """
            SELECT
                COUNT(*) as total,
                SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) as completed,
                SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) as failed,
                SUM(CASE WHEN status = 'in_progress' THEN 1 ELSE 0 END) as in_progress
            FROM background_jobs
            """,
            [],
        )
        return _row_to_job_progress(row)

    async def get_blunders_by_eco(
        self,
        filters: StatsFilter | None = None,
        limit: int = 10,
    ) -> stats_types.BlundersByECO:
        criteria = filters or StatsFilter()
        params: list[object] = []
        query = criteria.append_to(
            f"""
            SELECT
                ag.eco_code,
                ag.eco_name,
                am.cp_loss,
                ag.game_id
            FROM analysis_moves am
            JOIN analysis_games ag ON am.game_id = ag.game_id
            JOIN game_index_cache g ON am.game_id = g.game_id
            WHERE am.classification = 3 AND ag.eco_code IS NOT NULL
            {PLAYER_SIDE_FILTER}
            """,
            params,
        )
        rows = await self._fetch_rows(query, params)
        eco_buckets = _rows_to_eco_buckets(rows)
        top_ecos = sorted(eco_buckets.items(), key=_eco_rate_key, reverse=True)[:limit]
        total = sum(bucket.count for _, bucket in top_ecos)
        return stats_types.BlundersByECO(
            total_blunders=total,
            by_opening=tuple(
                _eco_item(eco_code, eco_name, bucket, total)
                for (eco_code, eco_name), bucket in top_ecos
            ),
        )

    async def get_blunders_by_color(
        self,
        filters: StatsFilter | None = None,
    ) -> stats_types.BlundersByColor:
        criteria = filters or StatsFilter()
        rows = await self._fetch_normalized_buckets(criteria, "user_color")
        total = _bucket_total(rows)
        colors = tuple(_color_item(row, total) for row in _by_blunder_rate(rows))

        date_params: list[object] = []
        date_query = criteria.append_to(
            f"""
            SELECT
                DATE(g.end_time_utc) as date,
                CASE
                    WHEN LOWER(g.white) = LOWER(g.username) THEN 0
                    WHEN LOWER(g.black) = LOWER(g.username) THEN 1
                END as user_color,
                COUNT(*) as count
            FROM analysis_moves am
            JOIN game_index_cache g ON am.game_id = g.game_id
            WHERE am.classification = 3
              AND g.end_time_utc IS NOT NULL
            {PLAYER_SIDE_FILTER}
            """,
            date_params,
        )
        date_query += " GROUP BY date, user_color ORDER BY date DESC LIMIT 60"
        date_rows = await self._fetch_rows(date_query, date_params)

        return stats_types.BlundersByColor(
            total_blunders=total,
            by_color=colors,
            blunders_by_date=tuple(_row_to_color_date_count(row) for row in date_rows),
        )

    async def get_games_by_date(
        self,
        filters: StatsFilter | None = None,
    ) -> tuple[stats_types.GamesByDateItem, ...]:
        criteria = filters or StatsFilter()
        params: list[object] = []
        query = criteria.append_to(
            f"""
            SELECT
                g.game_id,
                DATE(g.end_time_utc) as game_date,
                am.eval_before,
                am.eval_after
            FROM analysis_moves am
            JOIN game_index_cache g ON am.game_id = g.game_id
            WHERE g.analyzed = 1
              AND DATE(g.end_time_utc) IS NOT NULL
            {PLAYER_SIDE_FILTER}
            """,
            params,
        )
        query += " ORDER BY game_date ASC"
        rows = await self._fetch_rows(query, params)
        date_accuracies = _accuracies_by_bucket(_row_to_dated_move(row) for row in rows)
        return tuple(
            stats_types.GamesByDateItem(
                date=day,
                game_count=len(accs),
                avg_accuracy=_mean_accuracy(accs),
            )
            for day, accs in sorted(date_accuracies.items())
        )

    async def get_games_by_hour(
        self,
        filters: StatsFilter | None = None,
        timezone: tzinfo = UTC,
    ) -> tuple[stats_types.GamesByHourItem, ...]:
        criteria = filters or StatsFilter()
        params: list[object] = []
        query = criteria.append_to(
            f"""
            SELECT g.game_id, g.end_time_utc, am.eval_before, am.eval_after
            FROM analysis_moves am
            JOIN game_index_cache g ON am.game_id = g.game_id
            WHERE g.analyzed = 1
              AND g.end_time_utc IS NOT NULL
            {PLAYER_SIDE_FILTER}
            """,
            params,
        )
        rows = await self._fetch_rows(query, params)
        hour_accuracies = _accuracies_by_bucket(
            _row_to_hourly_move(row, timezone) for row in rows
        )
        return tuple(
            stats_types.GamesByHourItem(
                hour=hour,
                game_count=len(accs),
                avg_accuracy=_mean_accuracy(accs),
            )
            for hour, accs in sorted(hour_accuracies.items())
        )

    async def get_blunders_by_tactical_pattern(
        self,
        filters: StatsFilter | None = None,
    ) -> stats_types.BlundersByTacticalPattern:
        criteria = filters or StatsFilter()
        params: list[object] = []
        query = criteria.append_to(
            f"""
            SELECT
                tactical_pattern AS bucket_id,
                COUNT(*) as count,
                AVG(cp_loss) as avg_cp_loss
            FROM analysis_moves am
            JOIN game_index_cache g ON am.game_id = g.game_id
            WHERE am.classification = 3
            {PLAYER_SIDE_FILTER}
            """,
            params,
        )
        query += " GROUP BY tactical_pattern ORDER BY count DESC"
        rows = [_row_to_bucket(row) for row in await self._fetch_rows(query, params)]
        total = _bucket_total(rows)
        return stats_types.BlundersByTacticalPattern(
            total_blunders=total,
            by_pattern=tuple(_pattern_item(row, total) for row in rows),
        )

    async def get_blunders_by_game_type(
        self,
        filters: StatsFilter | None = None,
    ) -> stats_types.BlundersByGameType:
        rows = await self._fetch_normalized_buckets(
            filters or StatsFilter(), "game_type"
        )
        total = _bucket_total(rows)
        return stats_types.BlundersByGameType(
            total_blunders=total,
            by_game_type=tuple(
                _game_type_item(row, total) for row in _by_blunder_rate(rows)
            ),
        )

    async def get_blunders_by_phase_filtered(
        self,
        filters: StatsFilter | None = None,
        player_colors: list[int] | None = None,
    ) -> stats_types.BlundersByPhase:
        criteria = filters or StatsFilter()
        params: list[object] = []
        query = criteria.append_to(
            f"""
            SELECT
                am.game_phase AS bucket_id,
                COUNT(*) as count,
                AVG(am.cp_loss) as avg_cp_loss
            FROM analysis_moves am
            JOIN game_index_cache g ON am.game_id = g.game_id
            WHERE am.classification = 3
            {PLAYER_SIDE_FILTER}
            """,
            params,
        )
        if player_colors:
            placeholders = ",".join("?" * len(player_colors))
            query += f" AND am.player IN ({placeholders})"
            params.extend(player_colors)
        query += " GROUP BY am.game_phase ORDER BY am.game_phase"

        rows = [_row_to_bucket(row) for row in await self._fetch_rows(query, params)]
        total = _bucket_total(rows)
        return stats_types.BlundersByPhase(
            total_blunders=total,
            by_phase=tuple(_phase_item(row, total) for row in rows),
        )

    async def get_blunders_by_difficulty(
        self,
        filters: StatsFilter | None = None,
    ) -> stats_types.BlundersByDifficulty:
        criteria = filters or StatsFilter()
        params: list[object] = []
        query = criteria.append_to(
            f"""
            SELECT
                CASE
                    WHEN am.difficulty IS NULL THEN 'unscored'
                    WHEN am.difficulty <= 30 THEN 'easy'
                    WHEN am.difficulty <= 60 THEN 'medium'
                    ELSE 'hard'
                END as diff_bucket,
                COUNT(*) as count,
                AVG(am.cp_loss) as avg_cp_loss
            FROM analysis_moves am
            JOIN game_index_cache g ON am.game_id = g.game_id
            WHERE am.classification = 3
            {PLAYER_SIDE_FILTER}
            """,
            params,
        )
        query += " GROUP BY diff_bucket"

        rows = await self._fetch_rows(query, params)
        buckets = [_row_to_difficulty_bucket(row) for row in rows]
        total = _bucket_total(buckets)
        bucket_map = {bucket.key: bucket for bucket in buckets}

        return stats_types.BlundersByDifficulty(
            total_blunders=total,
            by_difficulty=tuple(
                _difficulty_item(bucket_map[bucket_key], total)
                for bucket_key in ("easy", "medium", "hard", "unscored")
                if bucket_key in bucket_map
            ),
        )

    async def get_conversion_resilience(
        self,
        filters: StatsFilter | None = None,
    ) -> stats_types.ConversionResilienceResponse:
        criteria = filters or StatsFilter()
        params: list[object] = []
        query = criteria.append_to(
            f"""
            SELECT
                g.game_id,
                g.result,
                g.white,
                g.username,
                am.eval_before
            FROM analysis_moves am
            JOIN game_index_cache g ON am.game_id = g.game_id
            WHERE g.analyzed = 1
            {PLAYER_SIDE_FILTER}
            """,
            params,
        )
        rows = await self._fetch_rows(query, params)
        games = _rows_to_game_evals(rows)
        outcomes = [
            outcome
            for outcome in map(_classify_game_outcome, games.values())
            if outcome is not None
        ]
        with_advantage = sum(outcome.had_advantage for outcome in outcomes)
        converted = sum(outcome.converted for outcome in outcomes)
        with_disadvantage = sum(outcome.had_disadvantage for outcome in outcomes)
        saved = sum(outcome.saved for outcome in outcomes)
        return stats_types.ConversionResilienceResponse(
            conversion_rate=_safe_rate(converted, with_advantage),
            resilience_rate=_safe_rate(saved, with_disadvantage),
            games_with_advantage=with_advantage,
            games_converted=converted,
            games_with_disadvantage=with_disadvantage,
            games_saved=saved,
        )

    async def get_collapse_point(
        self,
        filters: StatsFilter | None = None,
    ) -> stats_types.CollapsePointResponse:
        criteria = filters or StatsFilter()
        params: list[object] = []
        query = criteria.append_to(
            f"""
            SELECT
                am.game_id,
                am.move_number
            FROM analysis_moves am
            JOIN game_index_cache g ON am.game_id = g.game_id
            WHERE g.analyzed = 1
              AND am.classification = 3
            {PLAYER_SIDE_FILTER}
            """,
            params,
        )
        query += " ORDER BY am.game_id, am.ply"
        blunder_rows = await self._fetch_rows(query, params)
        collapse_moves = list(_rows_to_first_blunder_moves(blunder_rows).values())

        total_params: list[object] = []
        total_query = criteria.append_to(
            "SELECT COUNT(*) FROM game_index_cache g WHERE g.analyzed = 1",
            total_params,
            include_phase=False,
        )
        total_analyzed = await self._fetch_count(total_query, total_params)
        total_without_blunders = total_analyzed - len(collapse_moves)

        if not collapse_moves:
            return stats_types.CollapsePointResponse(
                avg_collapse_move=None,
                median_collapse_move=None,
                distribution=(),
                total_games_with_blunders=0,
                total_games_without_blunders=total_without_blunders,
            )

        return stats_types.CollapsePointResponse(
            avg_collapse_move=round(statistics.mean(collapse_moves)),
            median_collapse_move=round(statistics.median(collapse_moves)),
            distribution=_collapse_distribution(collapse_moves),
            total_games_with_blunders=len(collapse_moves),
            total_games_without_blunders=total_without_blunders,
        )

    async def get_growth_metrics(
        self,
        filters: StatsFilter | None = None,
    ) -> tuple[stats_types.GameGrowthEntry, ...]:
        criteria = filters or StatsFilter()
        params: list[object] = []
        query = criteria.append_to(
            f"""
            SELECT
                g.game_id,
                g.end_time_utc,
                COUNT(CASE WHEN am.classification = 3 THEN 1 END) as blunder_count,
                AVG(am.cp_loss) as avg_cpl,
                AVG(CASE WHEN am.classification = 3 THEN am.cp_loss END) as avg_blunder_cpl,
                COUNT(CASE WHEN am.classification = 3 AND am.cp_loss > {CATASTROPHIC_CP_LOSS} THEN 1 END) as catastrophic_count,
                COUNT(CASE WHEN am.classification = 3 THEN 1 END) as total_blunders_for_rate
            FROM analysis_moves am
            JOIN game_index_cache g ON am.game_id = g.game_id
            WHERE g.analyzed = 1
            {PLAYER_SIDE_FILTER}
            """,
            params,
            include_phase=False,
        )
        query += " GROUP BY g.game_id, g.end_time_utc ORDER BY g.end_time_utc ASC"
        rows = await self._fetch_rows(query, params)
        return tuple(_row_to_growth_entry(row) for row in rows)

    async def _fetch_rows(
        self,
        query: str,
        params: Sequence[object],
    ) -> list[aiosqlite.Row]:
        conn = await self.get_connection()
        async with conn.execute(query, params) as cursor:
            return list(await cursor.fetchall())

    async def _fetch_one(
        self,
        query: str,
        params: Sequence[object],
    ) -> aiosqlite.Row | None:
        conn = await self.get_connection()
        async with conn.execute(query, params) as cursor:
            return await cursor.fetchone()

    async def _fetch_count(self, query: str, params: Sequence[object]) -> int:
        row = await self._fetch_one(query, params)
        return int(row[0]) if row else 0

    async def _fetch_normalized_buckets(
        self, criteria: StatsFilter, bucket: str
    ) -> list[_NormalizedBucketRow]:
        params: list[object] = []
        eligible_where = criteria.append_to(
            "WHERE g.analyzed = 1", params, include_phase=False
        )
        phase_filter = ""
        if criteria.game_phases:
            placeholders = ",".join("?" for _ in criteria.game_phases)
            phase_filter = f" AND am.game_phase IN ({placeholders})"
            eligible_where += f"""
            AND EXISTS (
                SELECT 1 FROM analysis_moves phase_am
                WHERE phase_am.game_id = g.game_id
                  AND phase_am.player = CASE
                    WHEN LOWER(g.white) = LOWER(g.username) THEN 0
                    WHEN LOWER(g.black) = LOWER(g.username) THEN 1
                  END
                  AND phase_am.game_phase IN ({placeholders})
            )
            """
            params.extend(criteria.game_phases)
            params.extend(criteria.game_phases)

        bucket_column = "eg.user_color" if bucket == "user_color" else "eg.game_type"
        query = f"""
            WITH eligible_games AS (
                SELECT g.game_id, g.game_type, CASE
                    WHEN LOWER(g.white) = LOWER(g.username) THEN 0
                    WHEN LOWER(g.black) = LOWER(g.username) THEN 1
                END AS user_color
                FROM game_index_cache g
                {eligible_where}
            )
            SELECT {bucket_column} AS bucket_id, COUNT(DISTINCT eg.game_id) AS game_count,
                   COUNT(am.game_id) AS count, AVG(am.cp_loss) AS avg_cp_loss
            FROM eligible_games eg
            LEFT JOIN analysis_moves am ON am.game_id = eg.game_id
                AND am.player = eg.user_color
                AND am.classification = 3{phase_filter}
            WHERE eg.user_color IS NOT NULL
            GROUP BY {bucket_column}
        """
        rows = await self._fetch_rows(query, params)
        return [_row_to_normalized_bucket(row) for row in rows]


def _row_to_game_counts(row: aiosqlite.Row | None) -> _GameCounts:
    if row is None:
        return _GameCounts(total=0, analyzed=0)
    return _GameCounts(total=row["total"], analyzed=_safe_int(row["analyzed"]))


def _row_to_breakdown_item(row: aiosqlite.Row) -> stats_types.GameBreakdownItem:
    total: int = row["total_games"]
    analyzed = _safe_int(row["analyzed_games"])
    return stats_types.GameBreakdownItem(
        source=row["source"],
        username=row["username"],
        total_games=total,
        analyzed_games=analyzed,
        pending_games=total - analyzed,
        oldest_game_date=row["oldest_game_date"],
        newest_game_date=row["newest_game_date"],
    )


def _row_to_summary(row: aiosqlite.Row | None) -> _BlunderSummary:
    if row is None:
        return _BlunderSummary(count=0, avg_cp_loss=None)
    return _BlunderSummary(count=row["count"], avg_cp_loss=row["avg_cp_loss"])


def _row_to_date_count(row: aiosqlite.Row) -> stats_types.DateBlunderCount:
    return stats_types.DateBlunderCount(date=row["date"], count=row["count"])


def _row_to_color_date_count(row: aiosqlite.Row) -> stats_types.ColorDateBlunderItem:
    return stats_types.ColorDateBlunderItem(
        date=row["date"],
        color=_label(COLOR_LABELS, row["user_color"]),
        count=row["count"],
    )


def _row_to_job_progress(row: aiosqlite.Row | None) -> stats_types.AnalysisProgress:
    if row is None:
        return stats_types.AnalysisProgress(
            total_jobs=0, completed_jobs=0, failed_jobs=0, in_progress_jobs=0
        )
    return stats_types.AnalysisProgress(
        total_jobs=row["total"],
        completed_jobs=_safe_int(row["completed"]),
        failed_jobs=_safe_int(row["failed"]),
        in_progress_jobs=_safe_int(row["in_progress"]),
    )


def _row_to_bucket(row: aiosqlite.Row) -> _BucketRow[int | None]:
    return _BucketRow(
        key=row["bucket_id"], count=row["count"], avg_cp_loss=row["avg_cp_loss"]
    )


def _row_to_normalized_bucket(row: aiosqlite.Row) -> _NormalizedBucketRow:
    return _NormalizedBucketRow(
        key=row["bucket_id"],
        count=row["count"],
        avg_cp_loss=row["avg_cp_loss"],
        game_count=row["game_count"],
    )


def _row_to_difficulty_bucket(row: aiosqlite.Row) -> _BucketRow[str]:
    return _BucketRow(
        key=row["diff_bucket"], count=row["count"], avg_cp_loss=row["avg_cp_loss"]
    )


def _row_to_dated_move(row: aiosqlite.Row) -> tuple[str, str, MoveEvals]:
    return row["game_id"], row["game_date"], (row["eval_before"], row["eval_after"])


def _row_to_hourly_move(
    row: aiosqlite.Row, timezone: tzinfo
) -> tuple[str, int, MoveEvals]:
    hour = _local_hour(row["end_time_utc"], timezone)
    return row["game_id"], hour, (row["eval_before"], row["eval_after"])


def _rows_to_eco_buckets(rows: Iterable[aiosqlite.Row]) -> dict[_EcoKey, _EcoBucket]:
    eco_buckets: dict[_EcoKey, _EcoBucket] = {}
    for row in rows:
        key: _EcoKey = (row["eco_code"], row["eco_name"])
        bucket = eco_buckets.setdefault(key, _EcoBucket())
        bucket.count += 1
        bucket.total_cp_loss += row["cp_loss"]
        bucket.game_ids.add(row["game_id"])
    return eco_buckets


def _rows_to_game_evals(rows: Iterable[aiosqlite.Row]) -> dict[str, _GameEvals]:
    games: dict[str, _GameEvals] = {}
    for row in rows:
        game_id: str = row["game_id"]
        if game_id not in games:
            white: str | None = row["white"]
            username: str = row["username"]
            is_white = bool(white) and white.lower() == username.lower()
            games[game_id] = _GameEvals(result=row["result"], is_white=is_white)
        # Rows are the user's own moves and eval_before is mover-perspective.
        games[game_id].evals.append(row["eval_before"])
    return games


def _rows_to_first_blunder_moves(rows: Iterable[aiosqlite.Row]) -> dict[str, int]:
    first_by_game: dict[str, int] = {}
    for row in rows:
        first_by_game.setdefault(row["game_id"], row["move_number"])
    return first_by_game


def _row_to_growth_entry(row: aiosqlite.Row) -> stats_types.GameGrowthEntry:
    return stats_types.GameGrowthEntry(
        game_id=row["game_id"],
        end_time_utc=row["end_time_utc"],
        blunder_count=row["blunder_count"],
        avg_cpl=_round_or_zero(row["avg_cpl"]),
        avg_blunder_cpl=_round_or_zero(row["avg_blunder_cpl"]),
        catastrophic_count=row["catastrophic_count"],
        total_blunders=row["total_blunders_for_rate"],
    )


def _safe_int(value: int | None) -> int:
    return int(value) if value is not None else 0


def _mean_accuracy(accuracies: list[float]) -> float:
    return round(sum(accuracies) / len(accuracies), 1)


def _safe_rate(numerator: int, denominator: int) -> float:
    return round(numerator / denominator * 100, 1) if denominator > 0 else 0.0


def _bucket_total[T](rows: Iterable[_BucketRow[T]]) -> int:
    return sum(row.count for row in rows)


def _label(labels: Mapping[int, str], key: int | None) -> str:
    return "unknown" if key is None else labels.get(key, "unknown")


def _color_item(row: _NormalizedBucketRow, total: int) -> stats_types.ColorBlunderItem:
    return stats_types.ColorBlunderItem(
        color=_label(COLOR_LABELS, row.key),
        color_id=row.key,
        count=row.count,
        percentage=_safe_pct(row.count, total),
        avg_cp_loss=_round_or_zero(row.avg_cp_loss),
        game_count=row.game_count,
        blunders_per_game=_per_game_rate(row.count, row.game_count),
    )


def _game_type_item(
    row: _NormalizedBucketRow, total: int
) -> stats_types.GameTypeBlunderItem:
    return stats_types.GameTypeBlunderItem(
        game_type=_label(GAME_TYPE_LABELS, row.key),
        # -1 marks the "no game_type recorded" bucket; other reports use null.
        game_type_id=row.key if row.key is not None else -1,
        count=row.count,
        percentage=_safe_pct(row.count, total),
        avg_cp_loss=_round_or_zero(row.avg_cp_loss),
        game_count=row.game_count,
        blunders_per_game=_per_game_rate(row.count, row.game_count),
    )


def _phase_item(
    row: _BucketRow[int | None], total: int
) -> stats_types.PhaseBlunderItem:
    return stats_types.PhaseBlunderItem(
        phase=_label(PHASE_LABELS, row.key),
        phase_id=row.key,
        count=row.count,
        percentage=_safe_pct(row.count, total),
        avg_cp_loss=_round_or_zero(row.avg_cp_loss),
    )


def _by_blunder_rate(
    rows: Iterable[_NormalizedBucketRow],
) -> list[_NormalizedBucketRow]:
    return sorted(rows, key=_blunder_rate_sort_key, reverse=True)


def _blunder_rate_sort_key(row: _NormalizedBucketRow) -> float:
    rate = _per_game_rate(row.count, row.game_count)
    return rate if rate is not None else -1


def _safe_pct(numerator: int, total: int) -> float:
    return round(numerator / total * 100, 1) if total > 0 else 0.0


def _eco_rate_key(item: tuple[_EcoKey, _EcoBucket]) -> tuple[float, int]:
    bucket = item[1]
    game_count = len(bucket.game_ids)
    return (bucket.count / game_count if game_count else -1, bucket.count)


def _eco_item(
    eco_code: str,
    eco_name: str | None,
    bucket: _EcoBucket,
    total: int,
) -> stats_types.ECOBlunderItem:
    game_count = len(bucket.game_ids)
    return stats_types.ECOBlunderItem(
        eco_code=eco_code,
        eco_name=eco_name,
        count=bucket.count,
        percentage=_safe_pct(bucket.count, total),
        avg_cp_loss=round(bucket.total_cp_loss / bucket.count, 1)
        if bucket.count
        else 0.0,
        game_count=game_count,
        blunders_per_game=_per_game_rate(bucket.count, game_count),
    )


def _per_game_rate(count: int, game_count: int) -> float | None:
    return round(count / game_count, 2) if game_count else None


def _pattern_item(
    row: _BucketRow[int | None], total: int
) -> stats_types.TacticalPatternItem:
    label = (
        PATTERN_LABELS.get(row.key, "Unknown")
        if row.key is not None
        else "Not Classified"
    )
    return stats_types.TacticalPatternItem(
        pattern=label,
        pattern_id=row.key,
        count=row.count,
        percentage=_safe_pct(row.count, total),
        avg_cp_loss=_round_or_zero(row.avg_cp_loss),
    )


def _difficulty_item(
    row: _BucketRow[str], total: int
) -> stats_types.DifficultyBlunderItem:
    return stats_types.DifficultyBlunderItem(
        difficulty=row.key,
        count=row.count,
        percentage=_safe_pct(row.count, total),
        avg_cp_loss=_round_or_zero(row.avg_cp_loss),
    )


def _local_hour(end_time: str, timezone: tzinfo) -> int:
    timestamp = datetime.fromisoformat(end_time.replace("Z", "+00:00"))
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=UTC)
    return timestamp.astimezone(timezone).hour


def _accuracies_by_bucket[T](
    moves: Iterable[tuple[str, T, MoveEvals]],
) -> dict[T, list[float]]:
    game_bucket_moves: defaultdict[tuple[str, T], list[MoveEvals]] = defaultdict(list)
    for game_id, bucket_key, evals in moves:
        game_bucket_moves[(game_id, bucket_key)].append(evals)

    bucket_accuracies: defaultdict[T, list[float]] = defaultdict(list)
    for (_game_id, bucket_key), game_moves in game_bucket_moves.items():
        bucket_accuracies[bucket_key].append(game_accuracy(game_moves))
    return bucket_accuracies


def _classify_game_outcome(game: _GameEvals) -> _GameOutcome | None:
    if not game.evals:
        return None

    user_won = (  # noqa: WPS408 — complementary, not duplicate: white-wins-as-white OR black-wins-as-black.
        game.result == "1-0" and game.is_white
    ) or (game.result == "0-1" and not game.is_white)
    user_drew = game.result == "1/2-1/2"

    had_advantage = max(game.evals) > WINNING_THRESHOLD_CP
    had_disadvantage = min(game.evals) < LOSING_THRESHOLD_CP
    return _GameOutcome(
        had_advantage=had_advantage,
        converted=had_advantage and user_won,
        had_disadvantage=had_disadvantage,
        saved=had_disadvantage and (user_won or user_drew),
    )


def _collapse_distribution(
    moves: list[int],
) -> tuple[stats_types.CollapseDistributionItem, ...]:
    bucket_counts: dict[str, int] = {}
    for move in moves:
        if move >= COLLAPSE_MAX_BUCKET_START:
            label = f"{COLLAPSE_MAX_BUCKET_START}+"
        else:
            start = ((move - 1) // COLLAPSE_BUCKET_SIZE) * COLLAPSE_BUCKET_SIZE + 1
            label = f"{start}-{start + COLLAPSE_BUCKET_SIZE - 1}"
        bucket_counts[label] = bucket_counts.get(label, 0) + 1
    return tuple(
        stats_types.CollapseDistributionItem(move_range=label, count=count)
        for label, count in sorted(bucket_counts.items(), key=_bucket_sort_key)
    )


def _bucket_sort_key(item: tuple[str, int]) -> int:
    return int(item[0].split("-")[0].rstrip("+"))


def _round_or_zero(value: float | None) -> float:
    return round(float(value), 1) if value is not None else 0.0
