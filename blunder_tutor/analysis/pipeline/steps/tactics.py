from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING

import chess
import chess.pgn

from blunder_tutor.analysis.pipeline.context import StepResult
from blunder_tutor.analysis.pipeline.outputs import (
    BlunderTactic,
    MoveQualityOutput,
    TacticsOutput,
)
from blunder_tutor.analysis.pipeline.steps.base import AnalysisStep
from blunder_tutor.analysis.tactics import classify_blunder_tactics
from blunder_tutor.constants import CLASSIFICATION_BLUNDER
from blunder_tutor.repositories.analysis import AnalyzedMove

if TYPE_CHECKING:
    from blunder_tutor.analysis.pipeline.context import StepContext


class TacticsClassifyStep(AnalysisStep):
    @property
    def step_id(self) -> str:
        return "tactics"

    @property
    def depends_on(self) -> frozenset[str]:
        return frozenset(("move_quality",))

    async def execute(self, ctx: StepContext) -> StepResult:
        move_quality_result = ctx.get_step_result("move_quality")
        if not move_quality_result or not move_quality_result.success:
            return StepResult(
                step_id=self.step_id,
                success=False,
                error="Move quality step not completed",
            )

        quality = move_quality_result.output_as(MoveQualityOutput)
        tactics = _scan_blunders(ctx.game, quality.moves if quality else ())

        return StepResult(
            step_id=self.step_id,
            success=True,
            output=TacticsOutput(tactics=tactics),
        )


def _scan_blunders(
    game: chess.pgn.Game, moves: tuple[AnalyzedMove, ...]
) -> tuple[BlunderTactic, ...]:
    tactics_data: list[BlunderTactic] = []
    board = game.board()
    move_iter = iter(game.mainline_moves())

    for move_data in moves:
        try:
            move = next(move_iter)
        except StopIteration:
            break

        board_before = board.copy()

        if move_data.classification == CLASSIFICATION_BLUNDER:
            tactics_data.append(_classify_blunder_at(board_before, move, move_data))

        board.push(move)

    return tuple(tactics_data)


def _classify_blunder_at(
    board_before: chess.Board, move: chess.Move, move_data: AnalyzedMove
) -> BlunderTactic:
    best_move_uci = move_data.best_move_uci
    best_move: chess.Move | None = None
    if best_move_uci:
        with contextlib.suppress(ValueError):
            best_move = chess.Move.from_uci(best_move_uci)

    result = classify_blunder_tactics(board_before, move, best_move)
    return BlunderTactic(
        ply=move_data.ply,
        pattern=result.primary_pattern.value,
        reason=result.blunder_reason,
    )
