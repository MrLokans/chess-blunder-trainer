from __future__ import annotations

from typing import TYPE_CHECKING

from blunder_tutor.analysis.eco import classify_opening

if TYPE_CHECKING:
    from blunder_tutor.repositories.analysis import AnalysisRepository
    from blunder_tutor.repositories.game_repository import GameRepository


class ECOBackfillService:
    def __init__(
        self,
        analysis_repo: AnalysisRepository,
        game_repo: GameRepository,
    ) -> None:
        self.analysis_repo = analysis_repo
        self.game_repo = game_repo

    async def get_games_needing_backfill(self) -> list[str]:
        return await self.analysis_repo.get_game_ids_missing_eco()

    async def backfill_game(self, game_id: str) -> bool:
        game = await self.game_repo.load_game(game_id)

        board = game.board()
        for move in game.mainline_moves():
            board.push(move)

        eco = classify_opening(board)
        eco_code = eco.code if eco else None
        eco_name = eco.name if eco else None

        await self.analysis_repo.update_game_eco(game_id, eco_code, eco_name)
        return eco is not None
