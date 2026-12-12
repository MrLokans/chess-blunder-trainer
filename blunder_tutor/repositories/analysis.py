from __future__ import annotations

import dataclasses
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime

import aiosqlite

from blunder_tutor.constants import CLASSIFICATION_BLUNDER
from blunder_tutor.repositories.base import BaseDbRepository
from blunder_tutor.utils.time_control import classify_game_type

_MOVE_ANALYSIS_COLUMNS = """
    am.game_id, am.ply, am.player, am.uci, am.san,
    am.eval_before, am.eval_after, am.cp_loss,
    am.best_move_uci, am.best_move_san, am.best_line, am.best_move_eval,
    am.game_phase, am.tactical_pattern, am.tactical_reason,
    am.difficulty, am.missed_mate_depth
"""


@dataclasses.dataclass(frozen=True, slots=True)
class MoveAnalysis:
    game_id: str
    ply: int
    player: int
    uci: str
    san: str | None
    eval_before: int
    eval_after: int
    cp_loss: int
    best_move_uci: str | None
    best_move_san: str | None
    best_line: str | None
    best_move_eval: int | None
    game_phase: int | None
    tactical_pattern: int | None
    tactical_reason: str | None
    difficulty: int | None
    missed_mate_depth: int | None


@dataclasses.dataclass(frozen=True, slots=True)
class AnalyzedMove:
    ply: int
    move_number: int
    player: int
    uci: str
    san: str | None
    eval_before: int
    eval_after: int
    delta: int
    cp_loss: int
    classification: int
    best_move_uci: str | None
    best_move_san: str | None
    best_line: str | None
    best_move_eval: int | None
    difficulty: int | None
    missed_mate_depth: int | None
    game_phase: int | None = None
    tactical_pattern: int | None = None
    tactical_reason: str | None = None


@dataclasses.dataclass(frozen=True, slots=True)
class GameMove:
    ply: int
    move_number: int
    player: int
    uci: str
    san: str | None
    eval_before: int
    eval_after: int
    delta: int
    cp_loss: int
    classification: int
    game_phase: int | None


@dataclasses.dataclass(frozen=True, slots=True)
class PhaseBackfillMove:
    ply: int
    move_number: int


@dataclasses.dataclass(frozen=True, slots=True)
class TacticsBackfillBlunder:
    ply: int
    best_move_uci: str | None


class AnalysisRepository(BaseDbRepository):
    async def analysis_exists(self, game_id: str) -> bool:
        conn = await self.get_connection()
        async with conn.execute(
            "SELECT 1 FROM analysis_games WHERE game_id = ? LIMIT 1",
            (game_id,),  # noqa: WPS204 — sqlite parameter tuple, repeated per query.
        ) as cursor:
            row = await cursor.fetchone()
        return row is not None

    async def write_analysis(  # noqa: WPS211 — args mirror analysis_games + analysis_moves SQL row width.
        self,
        *,
        game_id: str,
        pgn_path: str,
        analyzed_at: str,
        engine_path: str,
        depth: int | None,
        time_limit: float | None,
        thresholds: dict[str, int],
        moves: Iterable[AnalyzedMove],
        eco_code: str | None = None,
        eco_name: str | None = None,
    ) -> None:
        async with self.write_transaction() as conn:
            await conn.execute(
                """
                INSERT OR REPLACE INTO analysis_games (
                    game_id, pgn_path, analyzed_at, engine_path, depth, time_limit,
                    inaccuracy, mistake, blunder, eco_code, eco_name
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    game_id,
                    pgn_path,
                    analyzed_at,
                    engine_path,
                    depth,
                    time_limit,
                    thresholds["inaccuracy"],
                    thresholds["mistake"],
                    thresholds["blunder"],
                    eco_code,
                    eco_name,
                ),
            )

            await conn.execute(
                "DELETE FROM analysis_moves WHERE game_id = ?", (game_id,)
            )
            await conn.executemany(
                """
                INSERT INTO analysis_moves (
                    game_id, ply, move_number, player, uci, san,
                    eval_before, eval_after, delta, cp_loss, classification,
                    best_move_uci, best_move_san, best_line, best_move_eval, game_phase,
                    tactical_pattern, tactical_reason, difficulty, missed_mate_depth
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        game_id,
                        move.ply,
                        move.move_number,
                        move.player,
                        move.uci,
                        move.san,
                        move.eval_before,
                        move.eval_after,
                        move.delta,
                        move.cp_loss,
                        move.classification,
                        move.best_move_uci,
                        move.best_move_san,
                        move.best_line,
                        move.best_move_eval,
                        move.game_phase,
                        move.tactical_pattern,
                        move.tactical_reason,
                        move.difficulty,
                        move.missed_mate_depth,
                    )
                    for move in moves
                ],
            )

    async def get_move_analysis(self, game_id: str, ply: int) -> MoveAnalysis | None:
        conn = await self.get_connection()
        async with conn.execute(
            f"""
            SELECT {_MOVE_ANALYSIS_COLUMNS}
            FROM analysis_moves am
            WHERE am.game_id = ? AND am.ply = ?
            """,
            (game_id, ply),
        ) as cursor:
            row = await cursor.fetchone()

        if not row:
            return None

        return _row_to_move_analysis(row)

    async def fetch_moves(self, game_id: str) -> list[GameMove]:
        conn = await self.get_connection()
        async with conn.execute(
            """
            SELECT ply, move_number, player, uci, san, eval_before, eval_after,
                delta, cp_loss, classification, game_phase
            FROM analysis_moves
            WHERE game_id = ?
            ORDER BY ply
            """,
            (game_id,),
        ) as cursor:
            rows = await cursor.fetchall()
        return [_row_to_game_move(row) for row in rows]

    async def get_game_ids_missing_phase(self) -> list[str]:
        conn = await self.get_connection()
        async with conn.execute(
            """
            SELECT DISTINCT game_id FROM analysis_moves WHERE game_phase IS NULL
            """
        ) as cursor:
            rows = await cursor.fetchall()
        return [row["game_id"] for row in rows]

    async def fetch_moves_for_phase_backfill(
        self, game_id: str
    ) -> list[PhaseBackfillMove]:
        conn = await self.get_connection()
        async with conn.execute(
            """
            SELECT ply, move_number
            FROM analysis_moves
            WHERE game_id = ? AND game_phase IS NULL
            ORDER BY ply
            """,
            (game_id,),
        ) as cursor:
            rows = await cursor.fetchall()
        return [_row_to_phase_backfill_move(row) for row in rows]

    async def update_moves_phases_batch(
        self, updates: list[tuple[int, str, int]]
    ) -> None:
        async with self.write_transaction() as conn:
            await conn.executemany(
                "UPDATE analysis_moves SET game_phase = ? WHERE game_id = ? AND ply = ?",
                updates,
            )

    async def get_game_ids_missing_eco(self) -> list[str]:
        conn = await self.get_connection()
        async with conn.execute(
            """
            SELECT ag.game_id FROM analysis_games ag
            WHERE ag.eco_code IS NULL
            AND NOT EXISTS (
                SELECT 1 FROM analysis_step_status ass
                WHERE ass.game_id = ag.game_id AND ass.step_id = 'eco'
            )
            """
        ) as cursor:
            rows = await cursor.fetchall()
        return [row["game_id"] for row in rows]

    async def get_all_analyzed_game_ids(self) -> list[str]:
        conn = await self.get_connection()
        async with conn.execute("SELECT game_id FROM analysis_games") as cursor:
            rows = await cursor.fetchall()
        return [row["game_id"] for row in rows]

    async def update_game_eco(
        self, game_id: str, eco_code: str | None, eco_name: str | None
    ) -> None:
        async with self.write_transaction() as conn:
            await conn.execute(
                "UPDATE analysis_games SET eco_code = ?, eco_name = ? WHERE game_id = ?",
                (eco_code, eco_name, game_id),
            )

    async def get_game_eco(self, game_id: str) -> dict[str, str | None]:
        conn = await self.get_connection()
        async with conn.execute(
            "SELECT eco_code, eco_name FROM analysis_games WHERE game_id = ?",
            (game_id,),
        ) as cursor:
            row = await cursor.fetchone()
        if row:
            return {"eco_code": row["eco_code"], "eco_name": row["eco_name"]}
        return {"eco_code": None, "eco_name": None}

    async def mark_steps_completed(self, game_id: str, step_ids: list[str]) -> None:
        completed_at = datetime.now(UTC).isoformat()
        async with self.write_transaction() as conn:
            await conn.executemany(
                """
                INSERT OR REPLACE INTO analysis_step_status (game_id, step_id, completed_at)
                VALUES (?, ?, ?)
                """,
                [(game_id, step_id, completed_at) for step_id in step_ids],
            )

    async def get_completed_steps(self, game_id: str) -> set[str]:
        conn = await self.get_connection()
        async with conn.execute(
            "SELECT step_id FROM analysis_step_status WHERE game_id = ?",
            (game_id,),
        ) as cursor:
            rows = await cursor.fetchall()
        return {row["step_id"] for row in rows}

    async def is_step_completed(self, game_id: str, step_id: str) -> bool:
        conn = await self.get_connection()
        async with conn.execute(
            "SELECT 1 FROM analysis_step_status WHERE game_id = ? AND step_id = ? LIMIT 1",
            (game_id, step_id),
        ) as cursor:
            row = await cursor.fetchone()
        return row is not None

    async def get_game_ids_missing_tactics(self) -> list[str]:
        conn = await self.get_connection()
        async with conn.execute(
            """
            SELECT DISTINCT game_id FROM analysis_moves
            WHERE classification = 3 AND tactical_pattern IS NULL
            """
        ) as cursor:
            rows = await cursor.fetchall()
        return [row["game_id"] for row in rows]

    async def fetch_blunders_for_tactics_backfill(
        self, game_id: str
    ) -> list[TacticsBackfillBlunder]:
        conn = await self.get_connection()
        async with conn.execute(
            """
            SELECT ply, best_move_uci
            FROM analysis_moves
            WHERE game_id = ? AND classification = 3 AND tactical_pattern IS NULL
            ORDER BY ply
            """,
            (game_id,),
        ) as cursor:
            rows = await cursor.fetchall()
        return [_row_to_tactics_backfill_blunder(row) for row in rows]

    async def update_moves_tactics_batch(
        self, updates: Sequence[tuple[int, str, str, int]]
    ) -> None:
        async with self.write_transaction() as conn:
            await conn.executemany(
                """
                UPDATE analysis_moves
                SET tactical_pattern = ?, tactical_reason = ?
                WHERE game_id = ? AND ply = ?
                """,
                updates,
            )

    async def fetch_blunders_with_tactics(
        self,
        game_phases: list[int] | None = None,
        tactical_patterns: list[int] | None = None,
        player_colors: list[int] | None = None,
        game_types: list[int] | None = None,
    ) -> list[MoveAnalysis]:
        """`game_types` is filtered after fetch because game type is derived from
        `time_control`."""
        conn = await self.get_connection()
        conditions = ["am.classification = ?"]
        params: list = [CLASSIFICATION_BLUNDER]

        if game_phases:
            placeholders = ",".join("?" * len(game_phases))
            conditions.append(f"am.game_phase IN ({placeholders})")
            params.extend(game_phases)

        if tactical_patterns:
            placeholders = ",".join("?" * len(tactical_patterns))
            conditions.append(f"am.tactical_pattern IN ({placeholders})")
            params.extend(tactical_patterns)

        if player_colors:
            placeholders = ",".join("?" * len(player_colors))
            conditions.append(f"am.player IN ({placeholders})")
            params.extend(player_colors)

        where_clause = " AND ".join(conditions)
        query = f"""
            SELECT {_MOVE_ANALYSIS_COLUMNS}, g.time_control
            FROM analysis_moves am
            JOIN game_index_cache g ON am.game_id = g.game_id
            WHERE {where_clause}
        """

        async with conn.execute(query, params) as cursor:
            rows = await cursor.fetchall()

        game_types_set = set(game_types) if game_types else None
        return [
            _row_to_move_analysis(row)
            for row in rows
            if not game_types_set
            or int(classify_game_type(row["time_control"])) in game_types_set
        ]


def _row_to_phase_backfill_move(row: aiosqlite.Row) -> PhaseBackfillMove:
    return PhaseBackfillMove(ply=row["ply"], move_number=row["move_number"])


def _row_to_tactics_backfill_blunder(row: aiosqlite.Row) -> TacticsBackfillBlunder:
    return TacticsBackfillBlunder(ply=row["ply"], best_move_uci=row["best_move_uci"])


def _row_to_game_move(row: aiosqlite.Row) -> GameMove:
    return GameMove(
        ply=row["ply"],
        move_number=row["move_number"],
        player=row["player"],
        uci=row["uci"],
        san=row["san"],
        eval_before=row["eval_before"],
        eval_after=row["eval_after"],
        delta=row["delta"],
        cp_loss=row["cp_loss"],
        classification=row["classification"],
        game_phase=row["game_phase"],
    )


def _row_to_move_analysis(row: aiosqlite.Row) -> MoveAnalysis:
    return MoveAnalysis(
        game_id=row["game_id"],
        ply=row["ply"],
        player=row["player"],
        uci=row["uci"],
        san=row["san"],
        eval_before=row["eval_before"],
        eval_after=row["eval_after"],
        cp_loss=row["cp_loss"],
        best_move_uci=row["best_move_uci"],
        best_move_san=row["best_move_san"],
        best_line=row["best_line"],
        best_move_eval=row["best_move_eval"],
        game_phase=row["game_phase"],
        tactical_pattern=row["tactical_pattern"],
        tactical_reason=row["tactical_reason"],
        difficulty=row["difficulty"],
        missed_mate_depth=row["missed_mate_depth"],
    )
