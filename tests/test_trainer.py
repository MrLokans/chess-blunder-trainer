from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from blunder_tutor.trainer import _date_in_range
from tests.helpers.factories import make_blunder, make_mock_game


class TestPickRandomBlunder:
    async def test_pick_blunder_basic(self, trainer):
        trainer.games.get_all_game_side_map = AsyncMock(return_value={"game1": 0})
        trainer.attempts.get_recently_solved_puzzles = AsyncMock(return_value=set())
        trainer.analysis.fetch_blunders_with_tactics = AsyncMock(
            return_value=[
                make_blunder(
                    game_id="game1",
                    eval_before=50,
                    eval_after=-100,
                    cp_loss=150,
                    game_phase=None,
                )
            ]
        )
        trainer.games.load_game = AsyncMock(
            return_value=make_mock_game(headers={"Site": "https://lichess.org/abc123"})
        )

        puzzle = await trainer.pick_random_blunder()

        assert puzzle.game_id == "game1"
        assert puzzle.ply == 10
        assert puzzle.blunder_uci == "e2e4"
        assert puzzle.player_color == "white"
        assert puzzle.game_url == "https://lichess.org/abc123"

    async def test_no_games_found(self, trainer):
        trainer.games.get_all_game_side_map = AsyncMock(return_value={})

        with pytest.raises(ValueError, match="No games found"):
            await trainer.pick_random_blunder()

    async def test_no_blunders_found(self, trainer):
        trainer.games.get_all_game_side_map = AsyncMock(return_value={"game1": 0})
        trainer.analysis.fetch_blunders_with_tactics = AsyncMock(return_value=[])

        with pytest.raises(ValueError, match="No blunders found"):
            await trainer.pick_random_blunder()

    async def test_filters_mate_situations(self, trainer):
        trainer.games.get_all_game_side_map = AsyncMock(return_value={"game1": 0})
        trainer.attempts.get_recently_solved_puzzles = AsyncMock(return_value=set())
        trainer.analysis.fetch_blunders_with_tactics = AsyncMock(
            return_value=[
                make_blunder(
                    game_id="game1",
                    ply=5,
                    eval_before=95000,
                    eval_after=100,
                    cp_loss=150,
                    best_move_uci=None,
                    best_move_san=None,
                    best_line=None,
                    best_move_eval=None,
                    game_phase=None,
                ),
                make_blunder(
                    game_id="game1",
                    uci="d2d4",
                    san="d4",
                    eval_before=50,
                    eval_after=-100,
                    cp_loss=150,
                    best_move_uci="e2e4",
                    best_move_san="e4",
                    best_line="e4 e5",
                    game_phase=None,
                ),
            ]
        )
        trainer.games.load_game = AsyncMock(return_value=make_mock_game())

        puzzle = await trainer.pick_random_blunder()

        assert puzzle.ply == 10
        assert puzzle.blunder_uci == "d2d4"


class TestSrsExclusion:
    def _seed_single_blunder(self, trainer) -> None:
        trainer.games.get_all_game_side_map = AsyncMock(return_value={"game1": 0})
        trainer.attempts.get_recently_solved_puzzles = AsyncMock(return_value=set())
        trainer.analysis.fetch_blunders_with_tactics = AsyncMock(
            return_value=[
                make_blunder(
                    game_id="game1",
                    eval_before=50,
                    eval_after=-100,
                    cp_loss=150,
                    game_phase=None,
                )
            ]
        )
        trainer.games.load_game = AsyncMock(return_value=make_mock_game())

    async def test_active_srs_card_excluded_from_discovery(self, trainer):
        self._seed_single_blunder(trainer)
        trainer.srs = AsyncMock()
        trainer.srs.active_keys = AsyncMock(return_value={("game1", 10)})

        with pytest.raises(ValueError, match="No blunders found"):
            await trainer.pick_random_blunder()

    async def test_empty_srs_queue_leaves_candidates_unchanged(self, trainer):
        self._seed_single_blunder(trainer)
        trainer.srs = AsyncMock()
        trainer.srs.active_keys = AsyncMock(return_value=set())

        puzzle = await trainer.pick_random_blunder()

        assert puzzle.game_id == "game1"

    async def test_without_srs_repo_unchanged(self, trainer):
        self._seed_single_blunder(trainer)
        trainer.srs = None

        puzzle = await trainer.pick_random_blunder()

        assert puzzle.game_id == "game1"


class TestPreMoveFields:
    async def test_pre_move_fields_present(self, trainer):
        trainer.games.get_all_game_side_map = AsyncMock(return_value={"game1": 0})
        trainer.attempts.get_recently_solved_puzzles = AsyncMock(return_value=set())
        trainer.analysis.fetch_blunders_with_tactics = AsyncMock(
            return_value=[
                make_blunder(
                    game_id="game1",
                    ply=5,
                    eval_before=50,
                    eval_after=-100,
                    cp_loss=150,
                    game_phase=None,
                )
            ]
        )
        trainer.games.load_game = AsyncMock(
            return_value=make_mock_game(headers={"Site": "https://lichess.org/abc123"})
        )

        puzzle = await trainer.pick_random_blunder()

        assert puzzle.pre_move_uci is not None
        assert puzzle.pre_move_fen is not None
        # Ply 5 means there's a ply 4 before it — the previous move is Nc6 (b8c6)
        assert puzzle.pre_move_uci == "b8c6"

    async def test_pre_move_none_at_ply_1(self, trainer):
        trainer.games.get_all_game_side_map = AsyncMock(return_value={"game1": 0})
        trainer.attempts.get_recently_solved_puzzles = AsyncMock(return_value=set())
        trainer.analysis.fetch_blunders_with_tactics = AsyncMock(
            return_value=[
                make_blunder(
                    game_id="game1",
                    ply=1,
                    uci="e2e4",
                    san="e4",
                    eval_before=0,
                    eval_after=-100,
                    cp_loss=100,
                    game_phase=None,
                )
            ]
        )
        trainer.games.load_game = AsyncMock(
            return_value=make_mock_game(headers={"Site": "https://lichess.org/abc123"})
        )

        puzzle = await trainer.pick_random_blunder()

        assert puzzle.pre_move_uci is None
        assert puzzle.pre_move_fen is None


class TestRefutationLine:
    async def test_refutation_is_next_ply_best_line(self, trainer):
        trainer.games.get_all_game_side_map = AsyncMock(return_value={"game1": 0})
        trainer.attempts.get_recently_solved_puzzles = AsyncMock(return_value=set())
        trainer.analysis.fetch_blunders_with_tactics = AsyncMock(
            return_value=[make_blunder(game_id="game1", ply=5, game_phase=None)]
        )
        trainer.analysis.get_move_analysis = AsyncMock(
            return_value=make_blunder(game_id="game1", ply=6, best_line="Nxe5 Nxe5 d4")
        )
        trainer.games.load_game = AsyncMock(return_value=make_mock_game())

        puzzle = await trainer.pick_random_blunder()

        trainer.analysis.get_move_analysis.assert_awaited_once_with("game1", 6)
        assert puzzle.refutation_line == "Nxe5 Nxe5 d4"

    async def test_no_refutation_when_blunder_ends_game(self, trainer):
        trainer.games.get_all_game_side_map = AsyncMock(return_value={"game1": 0})
        trainer.attempts.get_recently_solved_puzzles = AsyncMock(return_value=set())
        trainer.analysis.fetch_blunders_with_tactics = AsyncMock(
            return_value=[make_blunder(game_id="game1", ply=5, game_phase=None)]
        )
        trainer.analysis.get_move_analysis = AsyncMock(return_value=None)
        trainer.games.load_game = AsyncMock(return_value=make_mock_game())

        puzzle = await trainer.pick_random_blunder()

        assert puzzle.refutation_line is None


def test_date_in_range_includes_whole_end_day():
    assert _date_in_range("2026-05-06T19:20:26+00:00", "2026-05-06", "2026-05-06")
    assert not _date_in_range("2026-05-07T00:00:01+00:00", None, "2026-05-06")
