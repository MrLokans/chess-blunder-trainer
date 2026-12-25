from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from blunder_tutor.analysis.filtering import is_valid_blunder
from blunder_tutor.analysis.pipeline.steps._move_quality_classifier import (
    class_to_int,
)
from blunder_tutor.analysis.pipeline.steps.move_quality import MoveQualityStep
from blunder_tutor.constants import (
    LONG_MATE_DEPTH_THRESHOLD,
    MATE_SCORE_ANALYSIS,
    MAX_CP_LOSS,
)
from blunder_tutor.trainer import Trainer
from tests.helpers.factories import make_blunder
from tests.helpers.pipeline import (
    make_mock_context,
    make_move_eval,
    make_pov_score,
    quality_moves,
)


class TestCpLossCapping:
    async def test_normal_cp_loss_not_capped(self):
        move = make_move_eval(eval_before=300, eval_after=0)
        ctx = make_mock_context([move])
        step = MoveQualityStep()
        result = await step.execute(ctx)
        assert quality_moves(result)[0].cp_loss == 300

    async def test_cp_loss_capped_at_max(self):
        move = make_move_eval(
            eval_before=MATE_SCORE_ANALYSIS,
            eval_after=200,
            score_before=make_pov_score(mate=3),
        )
        ctx = make_mock_context([move])
        step = MoveQualityStep()
        result = await step.execute(ctx)
        assert quality_moves(result)[0].cp_loss == MAX_CP_LOSS


class TestMissedMateDepth:
    @pytest.mark.parametrize(
        ("eval_before", "eval_after", "mate", "missed_mate_depth"),
        [
            (300, -100, None, None),
            (MATE_SCORE_ANALYSIS, 200, 3, 3),
            (-MATE_SCORE_ANALYSIS, -200, -5, None),
        ],
        ids=["no mate", "own mate", "mate against us"],
    )
    async def test_records_only_the_players_own_mate(
        self,
        eval_before: int,
        eval_after: int,
        mate: int | None,
        missed_mate_depth: int | None,
    ):
        move = make_move_eval(
            eval_before=eval_before,
            eval_after=eval_after,
            score_before=make_pov_score(cp=eval_before, mate=mate),
        )
        result = await MoveQualityStep().execute(make_mock_context([move]))
        assert quality_moves(result)[0].missed_mate_depth == missed_mate_depth

    async def test_checkmate_delivered_no_missed_mate(self):
        move = make_move_eval(
            eval_before=MATE_SCORE_ANALYSIS,
            eval_after=100000,
            score_before=make_pov_score(mate=1),
        )
        ctx = make_mock_context([move])
        step = MoveQualityStep()
        result = await step.execute(ctx)
        # Checkmate was delivered — not a missed mate
        assert quality_moves(result)[0].missed_mate_depth is None
        assert quality_moves(result)[0].cp_loss == 0


class TestMateLostClassification:
    """Lichess-style MateLost: had winning mate → now just CP.

    Classification depends on eval_after:
      > 999 → inaccuracy (still crushing)
      > 700 → mistake
      else  → blunder
    """

    @pytest.mark.parametrize(
        ("eval_after", "mate", "label"),
        [
            (1200, 3, "inaccuracy"),
            (800, 5, "mistake"),
            (50, 2, "blunder"),
            (-100, 2, "blunder"),
        ],
    )
    async def test_classification_follows_what_is_left(
        self, eval_after: int, mate: int, label: str
    ):
        move = make_move_eval(
            eval_before=MATE_SCORE_ANALYSIS,
            eval_after=eval_after,
            score_before=make_pov_score(mate=mate),
        )
        result = await MoveQualityStep().execute(make_mock_context([move]))
        classified = quality_moves(result)[0]
        assert classified.classification == class_to_int(label)
        assert classified.missed_mate_depth == mate


class TestFilteringWithMateDepth:
    def test_short_mate_miss_always_valid(self):
        blunder = make_blunder(
            eval_before=MATE_SCORE_ANALYSIS, eval_after=600, missed_mate_depth=2
        )
        assert is_valid_blunder(blunder)

    def test_long_mate_miss_filtered_if_still_winning(self):
        blunder = make_blunder(
            eval_before=MATE_SCORE_ANALYSIS, eval_after=600, missed_mate_depth=10
        )
        # missed_mate_depth > threshold, so the short-mate bypass doesn't apply,
        # and eval_after >= STILL_WINNING_THRESHOLD filters it out
        assert not is_valid_blunder(blunder)

    def test_mate_at_threshold_is_valid(self):
        blunder = make_blunder(
            eval_before=MATE_SCORE_ANALYSIS,
            eval_after=600,
            missed_mate_depth=LONG_MATE_DEPTH_THRESHOLD,
        )
        assert is_valid_blunder(blunder)


class TestTrainerWeightsWithMateDepth:
    @pytest.fixture
    def trainer(self):
        return Trainer(
            games=MagicMock(),
            attempts=MagicMock(),
            analysis=MagicMock(),
        )

    @pytest.mark.parametrize(
        ("missed_mate_depth", "weight"), [(1, 2.0), (4, 1.5), (10, 1.0)]
    )
    async def test_shorter_missed_mates_weigh_more(
        self, trainer, missed_mate_depth: int, weight: float
    ):
        candidates = [
            make_blunder(cp_loss=300, missed_mate_depth=missed_mate_depth),
            make_blunder(cp_loss=300, missed_mate_depth=None),
        ]
        trainer.attempts.get_failure_rates_by_pattern = AsyncMock(return_value={})
        assert await trainer._compute_weights(candidates) == [weight, 1.0]
