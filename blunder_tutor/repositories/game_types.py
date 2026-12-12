"""Game records stored in game_index_cache."""

from __future__ import annotations

import dataclasses


@dataclasses.dataclass(frozen=True, slots=True)
class GameMetadata:
    id: str
    source: str
    username: str
    pgn_content: str
    white: str | None
    black: str | None
    result: str | None
    date: str | None
    end_time_utc: str | None
    time_control: str | None
