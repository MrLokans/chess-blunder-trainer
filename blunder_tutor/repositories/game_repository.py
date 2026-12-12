from __future__ import annotations

from collections.abc import AsyncIterator, Iterable
from datetime import datetime

import aiosqlite
import chess.pgn

from blunder_tutor.repositories.base import BaseDbRepository
from blunder_tutor.repositories.game_types import (
    GameMetadata,
    RatingHistoryRow,
    StoredGame,
)
from blunder_tutor.utils.pgn_utils import load_game_from_string
from blunder_tutor.utils.time import now_iso, parse_dt
from blunder_tutor.utils.time_control import classify_game_type

_STORED_GAME_COLUMNS = """
    game_id, source, username, white, black, result,
    date, end_time_utc, time_control, pgn_content, analyzed
"""


class GameRepository(BaseDbRepository):
    async def get_pgn_content(self, game_id: str) -> str:
        conn = await self.get_connection()
        async with conn.execute(
            "SELECT pgn_content FROM game_index_cache WHERE game_id = ?",
            (game_id,),
        ) as cursor:
            row = await cursor.fetchone()

        if row is None:
            raise FileNotFoundError(f"Game not found: {game_id}")
        return row["pgn_content"]

    async def load_game(self, game_id: str) -> chess.pgn.Game:
        pgn_content = await self.get_pgn_content(game_id)
        return load_game_from_string(pgn_content)

    async def insert_games(
        self,
        games: Iterable[GameMetadata],
        *,
        profile_id: int | None = None,
    ) -> int:
        """The legacy username-pair path passes `profile_id=None`; those rows stay
        reachable only via `(source, username)`."""
        timestamp = now_iso()
        inserted = 0

        async with self.write_transaction() as conn:
            for game in games:
                game_type = int(classify_game_type(game.time_control))
                cursor = await conn.execute(
                    """
                    INSERT INTO game_index_cache (
                        game_id, source, username, white, black, result,
                        date, end_time_utc, time_control, pgn_content,
                        analyzed, indexed_at, game_type, profile_id
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
                    ON CONFLICT(game_id) DO NOTHING
                    """,
                    (
                        game.id,
                        game.source,
                        game.username,
                        game.white,
                        game.black,
                        game.result,
                        game.date,
                        game.end_time_utc,
                        game.time_control,
                        game.pgn_content,
                        timestamp,
                        game_type,
                        profile_id,
                    ),
                )
                if cursor.rowcount > 0:
                    inserted += 1

        return inserted

    async def get_all_game_side_map(self) -> dict[str, int]:
        game_map: dict[str, int] = {}

        conn = await self.get_connection()
        async with conn.execute(
            "SELECT game_id, username, white, black FROM game_index_cache"
        ) as cursor:
            rows = await cursor.fetchall()

        for game_id, username, white, black in rows:
            if not username:
                continue
            uname_lower = username.lower()
            if white and white.lower() == uname_lower:
                game_map[game_id] = 0
            elif black and black.lower() == uname_lower:
                game_map[game_id] = 1

        return game_map

    async def list_games(
        self,
        source: str | None = None,
        username: str | None = None,
        limit: int | None = None,
    ) -> AsyncIterator[StoredGame]:
        query = f"""
            SELECT {_STORED_GAME_COLUMNS}
            FROM game_index_cache
            WHERE 1=1
        """
        params: list[str | int] = []

        if source:
            query += " AND source = ?"
            params.append(source)

        if username:
            query += " AND username = ?"
            params.append(username)

        query += " ORDER BY end_time_utc DESC"

        if limit is not None:
            query += " LIMIT ?"
            params.append(limit)

        conn = await self.get_connection()
        async with conn.execute(query, params) as cursor:
            async for row in cursor:
                yield _row_to_stored_game(row)

    async def get_game(self, game_id: str) -> StoredGame | None:
        conn = await self.get_connection()
        async with conn.execute(
            f"""
            SELECT {_STORED_GAME_COLUMNS}
            FROM game_index_cache
            WHERE game_id = ?
            """,
            (game_id,),
        ) as cursor:
            row = await cursor.fetchone()

        return _row_to_stored_game(row) if row else None

    async def mark_game_analyzed(self, game_id: str) -> None:
        async with self.write_transaction() as conn:
            await conn.execute(
                """
                UPDATE game_index_cache
                SET analyzed = 1
                WHERE game_id = ?
                """,
                (game_id,),
            )

    async def list_unanalyzed_game_ids(
        self,
        source: str | None = None,
        username: str | None = None,
    ) -> list[str]:
        query = """
            SELECT game_id FROM game_index_cache
            WHERE analyzed = 0
        """
        params: list[str] = []

        if source:
            query += " AND source = ?"
            params.append(source)

        if username:
            query += " AND username = ?"
            params.append(username)

        query += " ORDER BY end_time_utc DESC"

        conn = await self.get_connection()
        async with conn.execute(query, params) as cursor:
            rows = await cursor.fetchall()

        return [row["game_id"] for row in rows]

    async def list_rating_history_rows(
        self,
        profile_id: int,
        *,
        game_type: int | None = None,
        since: str | None = None,
    ) -> list[RatingHistoryRow]:
        """One row per day (latest `end_time_utc`) to minimise PGN parsing in the service."""
        params: list[object] = [profile_id]
        game_type_clause = ""
        if game_type is not None:
            game_type_clause = "AND game_type = ?"
            params.append(game_type)

        since_clause = ""
        if since is not None:
            since_clause = "AND end_time_utc >= ?"
            params.append(since)

        query = f"""
            WITH ranked AS (
                SELECT game_id, white, black, end_time_utc,
                       game_type, pgn_content,
                       ROW_NUMBER() OVER (
                           PARTITION BY substr(end_time_utc, 1, 10)
                           ORDER BY end_time_utc DESC
                       ) AS rn
                FROM game_index_cache
                WHERE profile_id = ?
                  {game_type_clause}
                  {since_clause}
            )
            SELECT game_id, white, black, end_time_utc, game_type, pgn_content
            FROM ranked
            WHERE rn = 1
            ORDER BY end_time_utc ASC
        """

        conn = await self.get_connection()
        async with conn.execute(query, params) as cursor:
            rows = await cursor.fetchall()

        return [_row_to_rating_history_row(row) for row in rows]

    async def get_latest_game_time(
        self,
        source: str,
        username: str,
    ) -> datetime | None:
        query = """
            SELECT end_time_utc FROM game_index_cache
            WHERE source = ? AND username = ?
            ORDER BY end_time_utc DESC
            LIMIT 1
        """
        conn = await self.get_connection()
        async with conn.execute(query, (source, username)) as cursor:
            row = await cursor.fetchone()

        if row and row["end_time_utc"]:
            return parse_dt(row["end_time_utc"])
        return None


def _row_to_stored_game(row: aiosqlite.Row) -> StoredGame:
    return StoredGame(
        id=row["game_id"],
        source=row["source"],
        username=row["username"],
        pgn_content=row["pgn_content"],
        white=row["white"],
        black=row["black"],
        result=row["result"],
        date=row["date"],
        end_time_utc=row["end_time_utc"],
        time_control=row["time_control"],
        analyzed=bool(row["analyzed"]),
    )


def _row_to_rating_history_row(row: aiosqlite.Row) -> RatingHistoryRow:
    return RatingHistoryRow(
        game_id=row["game_id"],
        white=row["white"],
        black=row["black"],
        end_time_utc=row["end_time_utc"],
        game_type=row["game_type"],
        pgn_content=row["pgn_content"],
    )
