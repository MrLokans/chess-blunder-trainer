from __future__ import annotations

from blunder_tutor.analysis.pipeline.steps._move_quality_classifier import (
    _classify_wc,
    class_to_int,
)
from blunder_tutor.analysis.pipeline.steps.move_quality import MoveQualityStep
from blunder_tutor.analysis.thresholds import Thresholds
from blunder_tutor.constants import MATE_SCORE_ANALYSIS
from tests.helpers.pipeline import (
    make_mock_context,
    make_move_eval,
    make_pov_score,
    quality_moves,
)


class TestClassifyWc:
    def test_small_loss_is_good(self):
        assert _classify_wc(0.03, Thresholds()) == "good"

    def test_inaccuracy(self):
        assert _classify_wc(0.12, Thresholds()) == "inaccuracy"

    def test_mistake(self):
        assert _classify_wc(0.25, Thresholds()) == "mistake"

    def test_blunder(self):
        assert _classify_wc(0.35, Thresholds()) == "blunder"


class TestAlreadyLostPositionNotBlunder:
    async def test_losing_to_mate_not_blunder_when_already_lost(self):
        move = make_move_eval(eval_before=-800, eval_after=-MATE_SCORE_ANALYSIS)
        ctx = make_mock_context([move])
        step = MoveQualityStep()
        result = await step.execute(ctx)
        m = quality_moves(result)[0]
        assert m.classification == class_to_int("mistake")

    async def test_losing_to_mate_is_blunder_from_decent_position(self):
        move = make_move_eval(eval_before=-200, eval_after=-MATE_SCORE_ANALYSIS)
        ctx = make_mock_context([move])
        step = MoveQualityStep()
        result = await step.execute(ctx)
        m = quality_moves(result)[0]
        assert m.classification == class_to_int("blunder")

    async def test_equal_to_large_loss_is_blunder(self):
        move = make_move_eval(eval_before=50, eval_after=-350)
        ctx = make_mock_context([move])
        step = MoveQualityStep()
        result = await step.execute(ctx)
        m = quality_moves(result)[0]
        assert m.classification == class_to_int("blunder")

    async def test_deeply_lost_to_slightly_more_lost_not_blunder(self):
        move = make_move_eval(eval_before=-1000, eval_after=-MATE_SCORE_ANALYSIS)
        ctx = make_mock_context([move])
        step = MoveQualityStep()
        result = await step.execute(ctx)
        m = quality_moves(result)[0]
        assert m.classification <= class_to_int("inaccuracy")

    async def test_within_mate_sequence_is_good(self):
        move = make_move_eval(
            eval_before=-MATE_SCORE_ANALYSIS,
            eval_after=-MATE_SCORE_ANALYSIS,
            score_before=make_pov_score(mate=-4),
        )
        ctx = make_mock_context([move])
        step = MoveQualityStep()
        result = await step.execute(ctx)
        m = quality_moves(result)[0]
        assert m.classification == class_to_int("good")
