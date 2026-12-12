from __future__ import annotations

import dataclasses
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from blunder_tutor.analysis.pipeline.context import StepResult
from blunder_tutor.analysis.pipeline.outputs import (
    BlunderTactic,
    EcoOutput,
    MoveQualityOutput,
    PhaseOutput,
    TacticsOutput,
)
from blunder_tutor.analysis.pipeline.steps.base import AnalysisStep
from blunder_tutor.repositories.analysis import AnalyzedMove

if TYPE_CHECKING:
    from blunder_tutor.analysis.pipeline.context import StepContext


class WriteAnalysisStep(AnalysisStep):
    @property
    def step_id(self) -> str:
        return "write"

    @property
    def depends_on(self) -> frozenset[str]:
        return frozenset(("move_quality", "phase", "eco", "tactics"))

    async def execute(self, ctx: StepContext) -> StepResult:
        move_quality_result = ctx.get_step_result("move_quality")
        phase_result = ctx.get_step_result("phase")
        eco_result = ctx.get_step_result("eco")

        if not move_quality_result or not move_quality_result.success:
            return StepResult(
                step_id=self.step_id,
                success=False,
                error="move_quality step not completed",
            )

        if not phase_result or not phase_result.success:
            return StepResult(
                step_id=self.step_id,
                success=False,
                error="phase step not completed",
            )

        quality = move_quality_result.output_as(MoveQualityOutput)
        analyzed_moves = quality.moves if quality else ()
        phases = phase_result.output_as(PhaseOutput)
        phase_by_ply = phases.phase_by_ply if phases else frozendict()
        tactic_by_ply = _tactics_by_ply(ctx.get_step_result("tactics"))
        moves = [
            _with_phase_and_tactic(
                move, phase_by_ply.get(move.ply), tactic_by_ply.get(move.ply)
            )
            for move in analyzed_moves
        ]

        eco = (
            eco_result.output_as(EcoOutput)
            if eco_result and eco_result.success
            else None
        )
        eco_code = eco.eco_code if eco else None
        eco_name = eco.eco_name if eco else None

        analyzed_at = datetime.now(UTC).isoformat()
        await ctx.analysis_repo.write_analysis(
            game_id=ctx.game_id,
            pgn_path="",
            analyzed_at=analyzed_at,
            engine_path=ctx.engine_path,
            depth=ctx.depth,
            time_limit=ctx.time_limit,
            thresholds={
                "inaccuracy": ctx.thresholds.inaccuracy,
                "mistake": ctx.thresholds.mistake,
                "blunder": ctx.thresholds.blunder,
            },
            moves=moves,
            eco_code=eco_code,
            eco_name=eco_name,
        )

        return StepResult(step_id=self.step_id, success=True)


def _tactics_by_ply(result: StepResult | None) -> dict[int, BlunderTactic]:
    if result is None or not result.success:
        return {}
    tactics = result.output_as(TacticsOutput)
    return {tactic.ply: tactic for tactic in tactics.tactics} if tactics else {}


def _with_phase_and_tactic(
    move: AnalyzedMove, phase: int | None, tactic: BlunderTactic | None
) -> AnalyzedMove:
    if tactic is None:
        return dataclasses.replace(move, game_phase=phase)
    return dataclasses.replace(
        move,
        game_phase=phase,
        tactical_pattern=tactic.pattern,
        tactical_reason=tactic.reason,
    )
