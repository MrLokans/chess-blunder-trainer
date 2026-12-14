"""Shared factory functions for test data."""

from __future__ import annotations

import dataclasses
from collections.abc import Iterable
from typing import Any
from unittest.mock import MagicMock

import chess
import chess.pgn

from blunder_tutor.events.event_types import Event, EventType
from blunder_tutor.repositories.analysis import (
    AnalysisRepository,
    AnalyzedMove,
    MoveAnalysis,
)
from blunder_tutor.repositories.game_types import GameMetadata, StoredGame
from blunder_tutor.utils.time import now_iso


def make_blunder(
    game_id: str = "g1",
    ply: int = 10,
    player: int = 0,
    uci: str = "e2e4",
    san: str = "e4",
    eval_before: int = 50,
    eval_after: int = -200,
    cp_loss: int = 250,
    best_move_uci: str | None = "d2d4",
    best_move_san: str | None = "d4",
    best_line: str | None = "d4 Nf6",
    best_move_eval: int | None = 30,
    game_phase: int | None = 1,
    tactical_pattern: int | None = None,
    tactical_reason: str | None = None,
    difficulty: int | None = None,
    missed_mate_depth: int | None = None,
) -> MoveAnalysis:
    return MoveAnalysis(
        game_id=game_id,
        ply=ply,
        player=player,
        uci=uci,
        san=san,
        eval_before=eval_before,
        eval_after=eval_after,
        cp_loss=cp_loss,
        best_move_uci=best_move_uci,
        best_move_san=best_move_san,
        best_line=best_line,
        best_move_eval=best_move_eval,
        game_phase=game_phase,
        tactical_pattern=tactical_pattern,
        tactical_reason=tactical_reason,
        difficulty=difficulty,
        missed_mate_depth=missed_mate_depth,
    )


def make_analyzed_move(  # noqa: WPS211 — mirrors the analysis_moves row.
    ply: int = 1,
    *,
    move_number: int | None = None,
    player: int | None = None,
    uci: str = "e2e4",
    san: str | None = "e4",
    eval_before: int = 0,
    eval_after: int = 0,
    delta: int = 0,
    cp_loss: int = 0,
    classification: int = 0,
    best_move_uci: str | None = None,
    best_move_san: str | None = None,
    best_line: str | None = None,
    best_move_eval: int | None = None,
    difficulty: int | None = None,
    missed_mate_depth: int | None = None,
    game_phase: int | None = None,
    tactical_pattern: int | None = None,
    tactical_reason: str | None = None,
) -> AnalyzedMove:
    return AnalyzedMove(
        ply=ply,
        move_number=(ply + 1) // 2 if move_number is None else move_number,
        player=(ply + 1) % 2 if player is None else player,
        uci=uci,
        san=san,
        eval_before=eval_before,
        eval_after=eval_after,
        delta=delta,
        cp_loss=cp_loss,
        classification=classification,
        best_move_uci=best_move_uci,
        best_move_san=best_move_san,
        best_line=best_line,
        best_move_eval=best_move_eval,
        difficulty=difficulty,
        missed_mate_depth=missed_mate_depth,
        game_phase=game_phase,
        tactical_pattern=tactical_pattern,
        tactical_reason=tactical_reason,
    )


def make_game_metadata(  # noqa: WPS211 — mirrors the game_index_cache row.
    id: str = "game1",  # noqa: A002, WPS125 — matches the GameMetadata field.
    *,
    source: str = "lichess",
    username: str = "testuser",
    white: str | None = "testuser",
    black: str | None = "opponent",
    result: str | None = "1-0",
    date: str | None = "2024.01.10",
    end_time_utc: str | None = "2024-01-10T12:00:00+00:00",
    time_control: str | None = "180+0",
    pgn_content: str = '[Event "Test"]\n1. e4 e5 1-0',
) -> GameMetadata:
    return GameMetadata(
        id=id,
        source=source,
        username=username,
        pgn_content=pgn_content,
        white=white,
        black=black,
        result=result,
        date=date,
        end_time_utc=end_time_utc,
        time_control=time_control,
    )


def make_stored_game(
    game: GameMetadata | None = None, *, analyzed: bool = False
) -> StoredGame:
    return StoredGame(
        **dataclasses.asdict(game or make_game_metadata()), analyzed=analyzed
    )


STANDARD_MOVES = [
    chess.Move.from_uci("e2e4"),
    chess.Move.from_uci("e7e5"),
    chess.Move.from_uci("g1f3"),
    chess.Move.from_uci("b8c6"),
    chess.Move.from_uci("f1c4"),
    chess.Move.from_uci("g8f6"),
    chess.Move.from_uci("d2d3"),
    chess.Move.from_uci("f8c5"),
    chess.Move.from_uci("c2c3"),
    chess.Move.from_uci("d7d6"),
]


def make_mock_game(
    n_moves: int = 10,
    headers: dict[str, str] | None = None,
) -> chess.pgn.Game:
    mock_game = MagicMock(spec=chess.pgn.Game)
    mock_game.headers = headers or {}
    mock_game.board.side_effect = lambda: chess.Board()
    mock_game.mainline_moves.return_value = STANDARD_MOVES[:n_moves]
    return mock_game


def make_event(event_type: EventType, data: dict[str, Any]) -> Event:
    return Event(type=event_type, data=data, timestamp=now_iso())


async def write_analysis(
    repo: AnalysisRepository,
    game_id: str = "g1",
    moves: Iterable[AnalyzedMove] | None = None,
    *,
    eco_code: str | None = None,
    eco_name: str | None = None,
) -> None:
    await repo.write_analysis(
        game_id=game_id,
        pgn_path="",
        analyzed_at="2025-01-01",
        engine_path="",
        depth=20,
        time_limit=1.0,
        thresholds={"inaccuracy": 50, "mistake": 100, "blunder": 200},
        moves=moves or [make_analyzed_move(1)],
        eco_code=eco_code,
        eco_name=eco_name,
    )
