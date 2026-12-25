"""Tests for traps API endpoints."""

from __future__ import annotations

from http import HTTPStatus
from pathlib import Path

from fastapi.testclient import TestClient

from blunder_tutor.repositories.trap_repository import TrapRepository
from tests.helpers.seeding import insert_game_index_row

EXPECTED_CATALOG_KEYS = {
    "id",
    "name",
    "category",
    "rating_range",
    "victim_side",
    "mistake_san",
    "refutation_pgn",
    "refutation_move",
    "refutation_note",
    "recognition_tip",
    "tags",
    "entry_san",
    "trap_san",
    "refutation_san",
}


class TestGetTrapCatalog:
    def test_returns_list(self, app: TestClient):
        response = app.get("/api/traps/catalog")
        assert response.status_code == HTTPStatus.OK
        data = response.json()
        assert isinstance(data, list)
        assert len(data) > 0

    def test_items_have_expected_keys(self, app: TestClient):
        response = app.get("/api/traps/catalog")
        data = response.json()
        for item in data:
            assert EXPECTED_CATALOG_KEYS.issubset(item.keys())

    def test_move_sequences_come_from_the_trap_pgn(self, app: TestClient):
        catalog = app.get("/api/traps/catalog").json()
        trap = next(item for item in catalog if item["id"] == "scholars_mate")
        entry = ["e4", "e5", "Bc4", "Nc6", "Qh5"]
        assert trap["entry_san"] == [entry]
        assert trap["trap_san"] == [[*entry, "Nf6"]]
        assert trap["refutation_san"] == [*entry, "g6", "Qf3", "Nf6"]


class TestGetTrapStats:
    async def test_stats_carry_the_trap_name_and_category(
        self, app: TestClient, db_path: Path
    ):
        insert_game_index_row(db_path, game_id="game1", analyzed=1)
        trap_repo = TrapRepository(db_path=db_path)
        try:
            for trap_id in ("scholars_mate", "retired_trap"):
                await trap_repo.save_trap_match(
                    game_id="game1",
                    trap_id=trap_id,
                    match_type="sprung",
                    victim_side="black",
                    user_was_victim=True,
                    mistake_ply=6,
                )
        finally:
            await trap_repo.close()

        response = app.get("/api/traps/stats")
        assert response.status_code == HTTPStatus.OK
        data = response.json()
        assert {(s["trap_id"], s["name"], s["category"]) for s in data["stats"]} == {
            ("scholars_mate", "Scholar's Mate", "checkmate"),
            ("retired_trap", "retired_trap", "unknown"),
        }
        assert data["summary"]["total_sprung"] == 2


class TestGetTrapDetail:
    def test_valid_trap_id(self, app: TestClient):
        response = app.get("/api/traps/scholars_mate")
        assert response.status_code == HTTPStatus.OK
        data = response.json()
        assert "trap" in data
        assert "history" in data
        assert data["trap"] is not None
        assert data["trap"]["id"] == "scholars_mate"
        assert EXPECTED_CATALOG_KEYS.issubset(data["trap"].keys())

    def test_invalid_trap_id(self, app: TestClient):
        response = app.get("/api/traps/nonexistent_trap_xyz")
        assert response.status_code == HTTPStatus.OK
        data = response.json()
        assert data["trap"] is None
        assert isinstance(data["history"], list)
