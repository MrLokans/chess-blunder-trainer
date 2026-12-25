from __future__ import annotations

from typing import TYPE_CHECKING

from blunder_tutor.analysis.phase import classify_phase
from blunder_tutor.utils.pgn_utils import board_before_ply

if TYPE_CHECKING:
    from blunder_tutor.repositories.analysis import AnalysisRepository
    from blunder_tutor.repositories.game_repository import GameRepository


class PhaseBackfillService:
    def __init__(
        self,
        analysis_repo: AnalysisRepository,
        game_repo: GameRepository,
    ) -> None:
        self.analysis_repo = analysis_repo
        self.game_repo = game_repo

    async def get_games_needing_backfill(self) -> list[str]:
        return await self.analysis_repo.get_game_ids_missing_phase()

    async def backfill_game(self, game_id: str) -> int:
        game = await self.game_repo.load_game(game_id)
        moves = await self.analysis_repo.fetch_moves_for_phase_backfill(game_id)

        if not moves:
            return 0

        updates: list[tuple[int, str, int]] = []
        for move in moves:
            phase = classify_phase(board_before_ply(game, move.ply), move.move_number)
            updates.append((phase, game_id, move.ply))

        if updates:
            await self.analysis_repo.update_moves_phases_batch(updates)

        return len(updates)
