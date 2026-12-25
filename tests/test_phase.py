import chess
import pytest

from blunder_tutor.analysis.phase import classify_phase
from blunder_tutor.constants import PHASE_ENDGAME, PHASE_MIDDLEGAME, PHASE_OPENING


def _board_with(pieces_besides_kings: int) -> chess.Board:
    board = chess.Board()
    removable = [
        square
        for square, piece in board.piece_map().items()
        if piece.piece_type != chess.KING
    ]
    for square in removable[pieces_besides_kings:]:
        board.remove_piece_at(square)
    return board


@pytest.mark.parametrize(
    ("move_number", "pieces", "phase"),
    [
        (1, 30, PHASE_OPENING),
        (15, 30, PHASE_OPENING),
        (15, 16, PHASE_OPENING),
        # Past move 15, or with fewer than 16 pieces, the opening is over.
        (16, 30, PHASE_MIDDLEGAME),
        (15, 15, PHASE_MIDDLEGAME),
        (1, 15, PHASE_MIDDLEGAME),
        # Six pieces or fewer is an endgame at any move.
        (1, 7, PHASE_MIDDLEGAME),
        (1, 6, PHASE_ENDGAME),
        # From move 31, ten pieces are few enough.
        (30, 10, PHASE_MIDDLEGAME),
        (31, 10, PHASE_ENDGAME),
        (31, 11, PHASE_MIDDLEGAME),
    ],
)
def test_phase_boundaries(move_number: int, pieces: int, phase: int):
    assert classify_phase(_board_with(pieces), move_number) == phase
