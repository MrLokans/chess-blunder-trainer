from __future__ import annotations

import dataclasses
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from blunder_tutor.analysis.pipeline.context import StepResult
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

        moves: list[AnalyzedMove] = move_quality_result.data.get("moves", [])
        phases = {p["ply"]: p["phase"] for p in phase_result.data.get("phases", [])}  # noqa: WPS226 — `ply` is the dict-key projection across phases/tactics/moves; renaming would obscure the join.

        tactics_result = ctx.get_step_result("tactics")
        tactics_map: dict[int, tuple[int, str]] = {}
        if tactics_result and tactics_result.success:
            for t in tactics_result.data.get("tactics", []):
                tactics_map[t["ply"]] = (t["primary_pattern"], t["blunder_reason"])

        moves = [
            _with_phase_and_tactic(
                move, phases.get(move.ply), tactics_map.get(move.ply)
            )
            for move in moves
        ]

        eco_code = None
        eco_name = None
        if eco_result and eco_result.success:
            eco_code = eco_result.data.get("eco_code")
            eco_name = eco_result.data.get("eco_name")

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

        return StepResult(
            step_id=self.step_id,
            success=True,
            data={"moves_written": len(moves)},
        )


def _with_phase_and_tactic(
    move: AnalyzedMove, phase: int | None, tactic: tuple[int, str] | None
) -> AnalyzedMove:
    if tactic is None:
        return dataclasses.replace(move, game_phase=phase)
    pattern, reason = tactic
    return dataclasses.replace(
        move, game_phase=phase, tactical_pattern=pattern, tactical_reason=reason
    )
