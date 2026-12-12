"""Tests for AnalysisRepository."""

from __future__ import annotations

from blunder_tutor.repositories.analysis import AnalysisRepository, AnalyzedMove
from blunder_tutor.repositories.game_repository import GameRepository
from blunder_tutor.utils.time_control import GAME_TYPE_FROM_STRING
from tests.helpers.factories import make_analyzed_move, make_game_metadata


def _blunder_move(
    ply: int,
    *,
    game_phase: int | None = None,
    tactical_pattern: int | None = None,
    tactical_reason: str | None = None,
    difficulty: int | None = None,
) -> AnalyzedMove:
    return make_analyzed_move(
        ply,
        game_phase=game_phase,
        tactical_pattern=tactical_pattern,
        tactical_reason=tactical_reason,
        difficulty=difficulty,
        eval_before=50,
        eval_after=-200,
        delta=-250,
        cp_loss=250,
        classification=3,
        best_move_uci="d2d4",
        best_move_san="d4",
    )


THRESHOLDS = {"inaccuracy": 50, "mistake": 100, "blunder": 200}


async def _write_game(
    repo: AnalysisRepository,
    game_id: str = "g1",
    moves=None,
    *,
    eco_code: str | None = None,
    eco_name: str | None = None,
):
    await repo.write_analysis(
        game_id=game_id,
        pgn_path="",
        analyzed_at="2025-01-01",
        engine_path="",
        depth=20,
        time_limit=1.0,
        thresholds=THRESHOLDS,
        moves=moves or [make_analyzed_move(1)],
        eco_code=eco_code,
        eco_name=eco_name,
    )


class TestGetMoveAnalysis:
    async def test_existing_move(self, analysis_repo: AnalysisRepository):
        await _write_game(
            analysis_repo,
            moves=[
                _blunder_move(
                    5, tactical_pattern=1, tactical_reason="fork", difficulty=45
                ),
            ],
        )
        result = await analysis_repo.get_move_analysis("g1", 5)
        assert result is not None
        assert result.ply == 5
        assert result.cp_loss == 250
        assert result.tactical_pattern == 1
        assert result.difficulty == 45

    async def test_nonexistent(self, analysis_repo: AnalysisRepository):
        result = await analysis_repo.get_move_analysis("g1", 99)
        assert result is None


class TestStepCompletion:
    async def test_mark_and_check(self, analysis_repo: AnalysisRepository):
        await _write_game(analysis_repo)
        assert not await analysis_repo.is_step_completed("g1", "eco")
        await analysis_repo.mark_steps_completed("g1", ["eco"])
        assert await analysis_repo.is_step_completed("g1", "eco")

    async def test_get_completed_steps(self, analysis_repo: AnalysisRepository):
        await _write_game(analysis_repo)
        await analysis_repo.mark_steps_completed("g1", ["eco"])
        await analysis_repo.mark_steps_completed("g1", ["phase"])
        steps = await analysis_repo.get_completed_steps("g1")
        assert steps == {"eco", "phase"}


class TestPhaseBackfill:
    async def test_get_game_ids_missing_phase(self, analysis_repo: AnalysisRepository):
        await _write_game(analysis_repo, game_id="g1", moves=[make_analyzed_move(1)])
        await _write_game(
            analysis_repo, game_id="g2", moves=[make_analyzed_move(1, game_phase=1)]
        )
        ids = await analysis_repo.get_game_ids_missing_phase()
        assert "g1" in ids
        assert "g2" not in ids

    async def test_update_moves_phases_batch(self, analysis_repo: AnalysisRepository):
        await _write_game(
            analysis_repo, moves=[make_analyzed_move(1), make_analyzed_move(2)]
        )
        await analysis_repo.update_moves_phases_batch(
            [
                (0, "g1", 1),
                (1, "g1", 2),
            ]
        )
        first = await analysis_repo.get_move_analysis("g1", 1)
        second = await analysis_repo.get_move_analysis("g1", 2)
        assert first is not None
        assert second is not None
        assert (first.game_phase, second.game_phase) == (0, 1)


class TestEcoBackfill:
    async def test_get_game_ids_missing_eco(self, analysis_repo: AnalysisRepository):
        await _write_game(analysis_repo, game_id="g1")
        await _write_game(
            analysis_repo, game_id="g2", eco_code="B00", eco_name="Sicilian"
        )
        ids = await analysis_repo.get_game_ids_missing_eco()
        assert "g1" in ids
        assert "g2" not in ids

    async def test_update_and_get_game_eco(self, analysis_repo: AnalysisRepository):
        await _write_game(analysis_repo)
        await analysis_repo.update_game_eco("g1", "C00", "French Defense")
        eco = await analysis_repo.get_game_eco("g1")
        assert eco["eco_code"] == "C00"
        assert eco["eco_name"] == "French Defense"

    async def test_get_game_eco_not_found(self, analysis_repo: AnalysisRepository):
        eco = await analysis_repo.get_game_eco("nonexistent")
        assert eco["eco_code"] is None

    async def test_eco_step_excludes_completed(self, analysis_repo: AnalysisRepository):
        await _write_game(analysis_repo, game_id="g1")
        await analysis_repo.mark_steps_completed("g1", ["eco"])
        ids = await analysis_repo.get_game_ids_missing_eco()
        assert "g1" not in ids


class TestFetchMovesForPhaseBackfill:
    async def test_returns_moves_without_phase(self, analysis_repo: AnalysisRepository):
        await _write_game(
            analysis_repo,
            moves=[
                make_analyzed_move(1),
                make_analyzed_move(2, game_phase=1),
                make_analyzed_move(3),
            ],
        )
        moves = await analysis_repo.fetch_moves_for_phase_backfill("g1")
        assert len(moves) == 2
        assert moves[0].ply == 1
        assert moves[1].ply == 3


class TestUpdateMovesTacticsBatch:
    async def test_batch_update(self, analysis_repo: AnalysisRepository):
        await _write_game(
            analysis_repo,
            moves=[
                _blunder_move(1),
                _blunder_move(3),
            ],
        )
        await analysis_repo.update_moves_tactics_batch(
            [
                (1, "fork", "g1", 1),
                (2, "pin", "g1", 3),
            ]
        )
        r1 = await analysis_repo.get_move_analysis("g1", 1)
        r3 = await analysis_repo.get_move_analysis("g1", 3)
        assert r1 is not None
        assert r3 is not None
        assert (r1.tactical_pattern, r3.tactical_pattern) == (1, 2)


class TestFetchBlundersWithTactics:
    async def _seed(self, analysis_repo, game_repo):
        await game_repo.insert_games(
            [
                make_game_metadata(
                    "g1",
                    source="lichess",
                    username="testuser",
                    white="testuser",
                    black="opponent",
                    result="1-0",
                    date="2024.01.10",
                    end_time_utc="2024-01-10T12:00:00",
                    time_control="300+0",
                    pgn_content='[Event "Test"]\n1. e4 e5 1-0',
                )
            ]
        )
        await _write_game(
            analysis_repo,
            game_id="g1",
            moves=[
                _blunder_move(1, game_phase=0, tactical_pattern=1),
                _blunder_move(3, game_phase=1, tactical_pattern=2),
            ],
        )

    async def test_no_filters(
        self, analysis_repo: AnalysisRepository, game_repo: GameRepository
    ):
        await self._seed(analysis_repo, game_repo)
        results = await analysis_repo.fetch_blunders_with_tactics()
        assert len(results) == 2

    async def test_phase_filter(
        self, analysis_repo: AnalysisRepository, game_repo: GameRepository
    ):
        await self._seed(analysis_repo, game_repo)
        results = await analysis_repo.fetch_blunders_with_tactics(game_phases=[0])
        assert len(results) == 1

    async def test_tactical_pattern_filter(
        self, analysis_repo: AnalysisRepository, game_repo: GameRepository
    ):
        await self._seed(analysis_repo, game_repo)
        results = await analysis_repo.fetch_blunders_with_tactics(tactical_patterns=[1])
        assert len(results) == 1

    async def test_player_color_filter(
        self, analysis_repo: AnalysisRepository, game_repo: GameRepository
    ):
        await self._seed(analysis_repo, game_repo)
        results = await analysis_repo.fetch_blunders_with_tactics(player_colors=[0])
        assert len(results) == 2
        results = await analysis_repo.fetch_blunders_with_tactics(player_colors=[1])
        assert len(results) == 0

    async def test_game_type_filter(
        self, analysis_repo: AnalysisRepository, game_repo: GameRepository
    ):
        await self._seed(analysis_repo, game_repo)
        blitz_type = GAME_TYPE_FROM_STRING["blitz"]
        results = await analysis_repo.fetch_blunders_with_tactics(
            game_types=[blitz_type]
        )
        assert len(results) == 2
        bullet_type = GAME_TYPE_FROM_STRING["bullet"]
        results = await analysis_repo.fetch_blunders_with_tactics(
            game_types=[bullet_type]
        )
        assert len(results) == 0


class TestTacticsBackfill:
    async def test_get_game_ids_missing_tactics(
        self, analysis_repo: AnalysisRepository
    ):
        await _write_game(analysis_repo, game_id="g1", moves=[_blunder_move(1)])
        await _write_game(
            analysis_repo,
            game_id="g2",
            moves=[_blunder_move(1, tactical_pattern=1)],
        )
        ids = await analysis_repo.get_game_ids_missing_tactics()
        assert "g1" in ids
        assert "g2" not in ids

    async def test_fetch_blunders_for_tactics_backfill(
        self, analysis_repo: AnalysisRepository
    ):
        await _write_game(
            analysis_repo,
            moves=[
                _blunder_move(1),
                make_analyzed_move(2),
                _blunder_move(3, tactical_pattern=1),
            ],
        )
        blunders = await analysis_repo.fetch_blunders_for_tactics_backfill("g1")
        assert len(blunders) == 1
        assert blunders[0].ply == 1
