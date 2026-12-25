from __future__ import annotations

import pytest

from blunder_tutor.utils.pgn_headers import extract_player_elos


class TestExtractPlayerElos:
    @pytest.mark.parametrize(
        ("headers", "elos"),
        [
            ('[WhiteElo "1500"]\n[BlackElo "1480"]', (1500, 1480)),
            ('[WhiteElo "1500"]', (1500, None)),
            ('[BlackElo "1480"]', (None, 1480)),
            ("", (None, None)),
            ('[WhiteElo "?"]\n[BlackElo "?"]', (None, None)),
            ('[WhiteElo ""]\n[BlackElo ""]', (None, None)),
            ('[WhiteElo "abc"]\n[BlackElo "1500"]', (None, 1500)),
            # Some PGNs mark a provisional rating as "1500?".
            ('[WhiteElo "1500?"]\n[BlackElo "1500"]', (1500, 1500)),
        ],
    )
    def test_reads_elo_headers(
        self, headers: str, elos: tuple[int | None, int | None]
    ) -> None:
        pgn = f'[White "A"]\n[Black "B"]\n{headers}\n\n*\n'
        assert extract_player_elos(pgn) == elos

    def test_does_not_match_inside_move_text(self) -> None:
        # Defensive: make sure we don't match a fake header from the move comments.
        pgn = (
            '[White "A"]\n[Black "B"]\n[WhiteElo "1500"]\n[BlackElo "1480"]\n\n'
            '1. e4 { fake [WhiteElo "9999"] in comment } e5 *\n'
        )
        white, black = extract_player_elos(pgn)
        # First match wins for the real header at the top.
        assert white == 1500
        assert black == 1480
