from __future__ import annotations

import contextlib
from collections.abc import Mapping

import chess
import chess.pgn

from blunder_tutor.analysis.tactics import classify_blunder_tactics


# Only migration 013 imports this module; keep it at this path.
def build_ply_to_board(
    game: chess.pgn.Game,
) -> dict[int, tuple[chess.Board, chess.Move]]:
    board = game.board()
    ply_to_board: dict[int, tuple[chess.Board, chess.Move]] = {}
    for current_ply, move in enumerate(game.mainline_moves(), start=1):
        ply_to_board[current_ply] = (board.copy(), move)
        board.push(move)
    return ply_to_board


def classify_blunder(
    ply: int,
    best_move_uci: str | None,
    ply_to_board: Mapping[int, tuple[chess.Board, chess.Move]],
    game_id: str,
) -> tuple[int, str, str, int] | None:
    if ply not in ply_to_board:
        return None
    board_before, actual_move = ply_to_board[ply]
    best_move = _parse_uci(best_move_uci)
    result = classify_blunder_tactics(board_before, actual_move, best_move)
    return (result.primary_pattern.value, result.blunder_reason, game_id, ply)


def _parse_uci(uci: str | None) -> chess.Move | None:
    if not uci:
        return None
    with contextlib.suppress(ValueError):
        return chess.Move.from_uci(uci)
    return None
