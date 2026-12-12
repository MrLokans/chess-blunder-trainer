"""Tests for GameRepository."""

from __future__ import annotations

from datetime import UTC, datetime

import chess.pgn
import pytest

from blunder_tutor.repositories.game_repository import GameRepository
from tests.helpers.factories import make_game_metadata, make_stored_game


class TestGetLatestGameTime:
    async def test_returns_none_when_no_games(self, game_repo: GameRepository):
        result = await game_repo.get_latest_game_time("lichess", "testuser")
        assert result is None

    async def test_returns_latest_game_time(self, game_repo: GameRepository):
        await game_repo.insert_games(
            [
                make_game_metadata(
                    id="game1", end_time_utc="2024-01-10T12:00:00+00:00"
                ),
                make_game_metadata(
                    id="game2",
                    end_time_utc="2024-01-15T14:30:00+00:00",
                    date="2024.01.15",
                ),
            ]
        )
        result = await game_repo.get_latest_game_time("lichess", "testuser")
        assert result is not None
        assert result.day == 15

    async def test_filters_by_source(self, game_repo: GameRepository):
        await game_repo.insert_games(
            [
                make_game_metadata(
                    id="lg", source="lichess", end_time_utc="2024-01-10T12:00:00+00:00"
                ),
                make_game_metadata(
                    id="cg", source="chesscom", end_time_utc="2024-01-20T12:00:00+00:00"
                ),
            ]
        )
        assert await game_repo.get_latest_game_time("lichess", "testuser") == datetime(
            2024, 1, 10, 12, tzinfo=UTC
        )
        assert await game_repo.get_latest_game_time("chesscom", "testuser") == datetime(
            2024, 1, 20, 12, tzinfo=UTC
        )

    async def test_filters_by_username(self, game_repo: GameRepository):
        await game_repo.insert_games(
            [
                make_game_metadata(id="u1g", username="user1", white="user1"),
                make_game_metadata(
                    id="u2g",
                    username="user2",
                    white="user2",
                    end_time_utc="2024-01-20T12:00:00+00:00",
                ),
            ]
        )
        assert await game_repo.get_latest_game_time("lichess", "user1") == datetime(
            2024, 1, 10, 12, tzinfo=UTC
        )
        assert await game_repo.get_latest_game_time("lichess", "user2") == datetime(
            2024, 1, 20, 12, tzinfo=UTC
        )


class TestInsertAndListGames:
    async def test_insert_returns_count(self, game_repo: GameRepository):
        count = await game_repo.insert_games(
            [make_game_metadata(), make_game_metadata(id="game2")]
        )
        assert count == 2

    async def test_duplicate_insert_ignored(self, game_repo: GameRepository):
        await game_repo.insert_games([make_game_metadata()])
        count = await game_repo.insert_games([make_game_metadata()])
        assert count == 0

    async def test_list_games_returns_all(self, game_repo: GameRepository):
        await game_repo.insert_games(
            [make_game_metadata(id="g1"), make_game_metadata(id="g2")]
        )
        games = [g async for g in game_repo.list_games()]
        assert len(games) == 2

    async def test_list_games_source_filter(self, game_repo: GameRepository):
        await game_repo.insert_games(
            [
                make_game_metadata(id="g1", source="lichess"),
                make_game_metadata(id="g2", source="chesscom"),
            ]
        )
        games = [g async for g in game_repo.list_games(source="lichess")]
        assert len(games) == 1
        assert games[0].source == "lichess"

    async def test_list_games_username_filter(self, game_repo: GameRepository):
        await game_repo.insert_games(
            [
                make_game_metadata(id="g1", username="alice"),
                make_game_metadata(id="g2", username="bob"),
            ]
        )
        games = [g async for g in game_repo.list_games(username="alice")]
        assert len(games) == 1
        assert games[0].username == "alice"

    async def test_list_games_limit(self, game_repo: GameRepository):
        await game_repo.insert_games([make_game_metadata(id=f"g{i}") for i in range(5)])
        games = [g async for g in game_repo.list_games(limit=2)]
        assert len(games) == 2


class TestGetAllGameSideMap:
    async def test_white_player(self, game_repo: GameRepository):
        await game_repo.insert_games(
            [make_game_metadata(id="g1", username="testuser", white="testuser")]
        )
        result = await game_repo.get_all_game_side_map()
        assert result["g1"] == 0

    async def test_black_player(self, game_repo: GameRepository):
        await game_repo.insert_games(
            [
                make_game_metadata(
                    id="g1", username="testuser", white="opponent", black="testuser"
                ),
            ]
        )
        result = await game_repo.get_all_game_side_map()
        assert result["g1"] == 1

    async def test_no_username_skipped(self, game_repo: GameRepository):
        await game_repo.insert_games([make_game_metadata(id="g1", username="")])
        result = await game_repo.get_all_game_side_map()
        assert "g1" not in result


class TestGetPgnContentAndLoadGame:
    async def test_get_pgn_content(self, game_repo: GameRepository):
        await game_repo.insert_games([make_game_metadata(id="g1")])
        pgn = await game_repo.get_pgn_content("g1")
        assert pgn == make_game_metadata().pgn_content

    async def test_get_pgn_content_not_found(self, game_repo: GameRepository):
        with pytest.raises(FileNotFoundError):
            await game_repo.get_pgn_content("nonexistent")

    async def test_load_game(self, game_repo: GameRepository):
        await game_repo.insert_games([make_game_metadata(id="g1")])
        game = await game_repo.load_game("g1")
        assert isinstance(game, chess.pgn.Game)


class TestGetGame:
    async def test_found(self, game_repo: GameRepository):
        await game_repo.insert_games([make_game_metadata(id="g1")])
        result = await game_repo.get_game("g1")
        assert result is not None
        assert result == make_stored_game(make_game_metadata(id="g1"))

    async def test_not_found(self, game_repo: GameRepository):
        result = await game_repo.get_game("nonexistent")
        assert result is None


class TestMarkGameAnalyzedAndUnanalyzed:
    async def test_mark_analyzed(self, game_repo: GameRepository):
        await game_repo.insert_games([make_game_metadata(id="g1")])
        unanalyzed = await game_repo.list_unanalyzed_game_ids()
        assert "g1" in unanalyzed

        await game_repo.mark_game_analyzed("g1")
        unanalyzed = await game_repo.list_unanalyzed_game_ids()
        assert "g1" not in unanalyzed

    async def test_list_unanalyzed_filters(self, game_repo: GameRepository):
        await game_repo.insert_games(
            [
                make_game_metadata(id="g1", source="lichess", username="alice"),
                make_game_metadata(id="g2", source="chesscom", username="bob"),
            ]
        )
        ids = await game_repo.list_unanalyzed_game_ids(source="lichess")
        assert ids == ["g1"]

        ids = await game_repo.list_unanalyzed_game_ids(username="bob")
        assert ids == ["g2"]
