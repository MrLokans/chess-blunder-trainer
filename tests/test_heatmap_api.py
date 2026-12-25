"""Tests for activity heatmap API endpoint."""

from http import HTTPStatus

import pytest

from blunder_tutor.repositories import puzzle_attempt_repository
from blunder_tutor.repositories.puzzle_attempt_repository import PuzzleAttemptRepository
from blunder_tutor.utils.time import now_iso


def test_get_activity_heatmap_returns_empty_when_no_data(app):
    response = app.get("/api/stats/activity-heatmap")
    assert response.status_code == HTTPStatus.OK

    data = response.json()
    assert data["daily_counts"] == {}
    assert data["max_count"] == 0
    assert data["total_days"] == 0
    assert data["total_attempts"] == 0


def test_get_activity_heatmap_rejects_invalid_days(app):
    response = app.get("/api/stats/activity-heatmap?days=10")
    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY

    response = app.get("/api/stats/activity-heatmap?days=500")
    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY


async def test_heatmap_reflects_puzzle_attempts(
    db_path, app, monkeypatch: pytest.MonkeyPatch
):
    same_moment = now_iso()
    monkeypatch.setattr(puzzle_attempt_repository, "now_iso", lambda: same_moment)
    repo = PuzzleAttemptRepository(db_path)
    try:
        await repo.record_attempt("game1", 10, True, "e2e4", "e2e4")
        await repo.record_attempt("game1", 20, False, "d2d4", "e2e4")
    finally:
        await repo.close()

    response = app.get("/api/stats/activity-heatmap?days=30")
    assert response.status_code == HTTPStatus.OK
    data = response.json()
    assert data["total_attempts"] == 2
    assert data["max_count"] == 2
    assert data["total_days"] == 1
