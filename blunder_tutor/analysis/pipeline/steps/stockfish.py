from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import chess
import chess.engine
import chess.pgn

from blunder_tutor.analysis.pipeline.context import StepResult
from blunder_tutor.analysis.pipeline.outputs import MoveEval, StockfishOutput
from blunder_tutor.analysis.pipeline.steps.base import AnalysisStep
from blunder_tutor.utils.chess_utils import score_to_cp

if TYPE_CHECKING:
    from blunder_tutor.analysis.pipeline.context import StepContext

MATE_SCORE_ANALYSIS = 100000


@dataclass(frozen=True)
class MoveMetadata:
    move_number: int
    move: chess.Move
    player: chess.Color
    san: str


@dataclass(frozen=True)
class PositionWalk:
    positions: list[chess.Board]
    moves: list[MoveMetadata]


def _collect_positions(game: chess.pgn.Game) -> PositionWalk:
    board = game.board()
    positions = [board.copy()]
    moves: list[MoveMetadata] = []
    move_number = 1

    for move in game.mainline_moves():
        player = board.turn
        san = board.san(move)
        moves.append(MoveMetadata(move_number, move, player, san))
        board.push(move)
        positions.append(board.copy())
        if board.turn == chess.WHITE:
            move_number += 1

    return PositionWalk(positions=positions, moves=moves)


@dataclass(frozen=True, slots=True)
class _BestLine:
    best_move_uci: str | None
    best_move_san: str | None
    best_line: str | None
    best_move_eval: int | None


_NO_BEST_LINE = _BestLine(None, None, None, None)


def _pv_summary(
    board: chess.Board,
    info: chess.engine.InfoDict,
    eval_before: int,
) -> _BestLine:
    pv = info.get("pv", [])
    if not pv:
        return _NO_BEST_LINE

    cursor = board.copy()
    line: list[str] = []
    for pv_move in pv[:5]:
        line.append(cursor.san(pv_move))
        cursor.push(pv_move)

    return _BestLine(
        best_move_uci=pv[0].uci(),
        best_move_san=board.san(pv[0]),
        best_line=" ".join(line),
        best_move_eval=eval_before,
    )


def _eval_after(
    walk: PositionWalk,
    infos: list[chess.engine.InfoDict | None],
    idx: int,
    player: chess.Color,
) -> int:
    board_after = walk.positions[idx + 1]
    if board_after.is_checkmate():
        return MATE_SCORE_ANALYSIS
    info_after = infos[idx + 1]
    assert info_after is not None
    return score_to_cp(info_after["score"], player)


def _build_move_eval(
    walk: PositionWalk,
    infos: list[chess.engine.InfoDict | None],
    idx: int,
) -> MoveEval:
    meta = walk.moves[idx]
    board = walk.positions[idx]
    info_before = infos[idx]
    assert info_before is not None
    eval_before = score_to_cp(info_before["score"], meta.player)
    ply = (board.fullmove_number - 1) * 2 + (
        1 if meta.player == chess.WHITE else 2  # noqa: WPS509 — single parenthesized ternary inside arithmetic, no nesting.
    )
    eval_after = _eval_after(walk, infos, idx, meta.player)
    best = _pv_summary(board, info_before, eval_before)
    return MoveEval(
        ply=ply,
        move_number=meta.move_number,
        player=meta.player,
        uci=meta.move.uci(),
        san=meta.san,
        eval_before=eval_before,
        eval_after=eval_after,
        score_before=info_before["score"],
        board=board,
        best_move_uci=best.best_move_uci,
        best_move_san=best.best_move_san,
        best_line=best.best_line,
        best_move_eval=best.best_move_eval,
    )


async def _analyze_game(
    game: chess.pgn.Game,
    game_id: str,
    engine: chess.engine.UciProtocol,
    limit: chess.engine.Limit,
    info_flags: chess.engine.Info,
) -> tuple[MoveEval, ...]:
    walk = _collect_positions(game)
    infos: list[chess.engine.InfoDict | None] = []
    for pos in walk.positions:
        if pos.is_checkmate():
            infos.append(None)
        else:
            infos.append(
                await engine.analyse(pos, limit, game=game_id, info=info_flags)
            )
    return tuple(_build_move_eval(walk, infos, idx) for idx in range(len(walk.moves)))


class StockfishAnalysisStep(AnalysisStep):
    @property
    def step_id(self) -> str:
        return "stockfish"

    async def execute(self, ctx: StepContext) -> StepResult:
        limit = (
            chess.engine.Limit(depth=ctx.depth)
            if ctx.time_limit is None
            else chess.engine.Limit(time=ctx.time_limit)
        )

        engine = ctx.engine
        owns_engine = engine is None
        if owns_engine:
            _, engine = await chess.engine.popen_uci(ctx.engine_path)

        info_flags = chess.engine.INFO_SCORE | chess.engine.INFO_PV
        try:  # noqa: WPS501 — conditional cleanup (`if owns_engine: engine.quit()`); not a single-resource context manager.
            move_evals = await _analyze_game(
                ctx.game, ctx.game_id, engine, limit, info_flags
            )
        finally:
            if owns_engine:
                await engine.quit()

        return StepResult(
            step_id=self.step_id,
            success=True,
            output=StockfishOutput(move_evals=move_evals),
        )
