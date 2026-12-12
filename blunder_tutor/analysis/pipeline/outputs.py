"""Typed outputs that pipeline steps hand to the steps that depend on them."""

from __future__ import annotations

import dataclasses

import chess
import chess.engine

from blunder_tutor.repositories.analysis import AnalyzedMove


@dataclasses.dataclass(frozen=True, slots=True)
class MoveEval:
    ply: int
    move_number: int
    player: chess.Color
    uci: str
    san: str
    eval_before: int
    eval_after: int
    score_before: chess.engine.PovScore
    board: chess.Board
    best_move_uci: str | None
    best_move_san: str | None
    best_line: str | None
    best_move_eval: int | None


@dataclasses.dataclass(frozen=True, slots=True)
class StockfishOutput:
    move_evals: tuple[MoveEval, ...]


@dataclasses.dataclass(frozen=True, slots=True)
class MoveQualityOutput:
    moves: tuple[AnalyzedMove, ...]


@dataclasses.dataclass(frozen=True, slots=True)
class PhaseOutput:
    phase_by_ply: frozendict[int, int]


@dataclasses.dataclass(frozen=True, slots=True)
class BlunderTactic:
    ply: int
    pattern: int
    reason: str


@dataclasses.dataclass(frozen=True, slots=True)
class TacticsOutput:
    tactics: tuple[BlunderTactic, ...]


@dataclasses.dataclass(frozen=True, slots=True)
class EcoOutput:
    eco_code: str | None
    eco_name: str | None


type StepOutput = (
    StockfishOutput | MoveQualityOutput | PhaseOutput | TacticsOutput | EcoOutput
)
