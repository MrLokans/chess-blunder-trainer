from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import chess.engine
import chess.pgn

from blunder_tutor.analysis.pipeline.outputs import StepOutput
from blunder_tutor.constants import DEFAULT_ENGINE_DEPTH

if TYPE_CHECKING:
    from blunder_tutor.analysis.thresholds import Thresholds
    from blunder_tutor.repositories.analysis import AnalysisRepository
    from blunder_tutor.repositories.game_repository import GameRepository


@dataclass
class StepResult:
    step_id: str
    success: bool
    output: StepOutput | None = None
    error: str | None = None

    def output_as[T: StepOutput](self, output_type: type[T]) -> T | None:
        # A step skipped as already completed leaves no output; callers read that as empty.
        return self.output if isinstance(self.output, output_type) else None


@dataclass
class StepContext:
    game_id: str
    game: chess.pgn.Game
    analysis_repo: AnalysisRepository
    game_repo: GameRepository
    engine_path: str
    thresholds: Thresholds
    depth: int | None = DEFAULT_ENGINE_DEPTH
    time_limit: float | None = None
    step_results: dict[str, StepResult] = field(default_factory=dict)
    force_rerun: bool = False
    engine: chess.engine.UciProtocol | None = None

    def __post_init__(self) -> None:
        if self.depth is None:
            self.depth = DEFAULT_ENGINE_DEPTH

    def get_step_result(self, step_id: str) -> StepResult | None:
        return self.step_results.get(step_id)

    def add_step_result(self, result: StepResult) -> None:
        self.step_results[result.step_id] = result
