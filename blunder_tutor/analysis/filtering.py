from __future__ import annotations

from collections.abc import Iterable, Mapping

from blunder_tutor.constants import (
    ALREADY_LOST_THRESHOLD,
    LONG_MATE_DEPTH_THRESHOLD,
    MATE_THRESHOLD,
    STILL_WINNING_THRESHOLD,
)
from blunder_tutor.repositories.analysis import MoveAnalysis


def puzzle_key(record: MoveAnalysis) -> tuple[str, int]:
    return record.game_id, record.ply


def is_valid_blunder(blunder: MoveAnalysis) -> bool:
    eval_before = blunder.eval_before
    eval_after = blunder.eval_after
    missed_mate_depth = blunder.missed_mate_depth

    if (
        missed_mate_depth is not None
        and 0 < missed_mate_depth <= LONG_MATE_DEPTH_THRESHOLD
    ):
        return True

    if eval_before >= MATE_THRESHOLD and eval_after >= 0:
        return False

    if eval_after >= MATE_THRESHOLD:
        return False

    if eval_before <= ALREADY_LOST_THRESHOLD:
        return False

    return not eval_after >= STILL_WINNING_THRESHOLD


def filter_blunders(
    blunders: Iterable[MoveAnalysis],
    game_side_map: Mapping[str, int],
) -> list[MoveAnalysis]:
    return [
        blunder
        for blunder in blunders
        if game_side_map.get(blunder.game_id) == blunder.player
        and is_valid_blunder(blunder)
    ]
