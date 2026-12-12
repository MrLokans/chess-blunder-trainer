"""Stats results. Each class is also the FastAPI `response_model` of its route, so it
is the single definition of that response shape. Pydantic reads the attribute
docstrings into the OpenAPI field descriptions."""

from __future__ import annotations

import dataclasses


def _docstring_config() -> dict[str, bool]:
    # A fresh dict per class: pydantic reads only the class's own attribute, and a
    # module-level dict would be a shared mutable constant.
    return {"use_attribute_docstrings": True}


@dataclasses.dataclass(frozen=True, slots=True)
class PhaseBlunderItem:
    __pydantic_config__ = _docstring_config()

    phase: str
    """opening, middlegame, endgame or unknown."""
    phase_id: int | None
    count: int
    percentage: float
    avg_cp_loss: float


@dataclasses.dataclass(frozen=True, slots=True)
class BlundersByPhase:
    total_blunders: int
    by_phase: tuple[PhaseBlunderItem, ...]


@dataclasses.dataclass(frozen=True, slots=True)
class ECOBlunderItem:
    __pydantic_config__ = _docstring_config()

    eco_code: str
    """ECO opening code, e.g. B20 or C50."""
    eco_name: str | None
    count: int
    percentage: float
    avg_cp_loss: float
    game_count: int
    """Distinct games represented by the matching blunders."""
    blunders_per_game: float | None
    """Blunders per represented game; null when no games are represented."""


@dataclasses.dataclass(frozen=True, slots=True)
class BlundersByECO:
    total_blunders: int
    by_opening: tuple[ECOBlunderItem, ...]


@dataclasses.dataclass(frozen=True, slots=True)
class ColorBlunderItem:
    __pydantic_config__ = _docstring_config()

    color: str
    """white, black or unknown."""
    color_id: int | None
    """0 = white, 1 = black."""
    count: int
    percentage: float
    avg_cp_loss: float
    game_count: int
    """Distinct eligible analyzed games played in this color."""
    blunders_per_game: float | None
    """Blunders per eligible analyzed game; not a percentage."""


@dataclasses.dataclass(frozen=True, slots=True)
class ColorDateBlunderItem:
    date: str
    color: str
    count: int


@dataclasses.dataclass(frozen=True, slots=True)
class BlundersByColor:
    total_blunders: int
    by_color: tuple[ColorBlunderItem, ...]
    blunders_by_date: tuple[ColorDateBlunderItem, ...]


@dataclasses.dataclass(frozen=True, slots=True)
class TacticalPatternItem:
    __pydantic_config__ = _docstring_config()

    pattern: str
    """Pattern label (Fork, Pin, ...), "Unknown" or "Not Classified"."""
    pattern_id: int | None
    count: int
    percentage: float
    avg_cp_loss: float


@dataclasses.dataclass(frozen=True, slots=True)
class BlundersByTacticalPattern:
    total_blunders: int
    by_pattern: tuple[TacticalPatternItem, ...]


@dataclasses.dataclass(frozen=True, slots=True)
class GameTypeBlunderItem:
    __pydantic_config__ = _docstring_config()

    game_type: str
    """ultrabullet, bullet, blitz, rapid, classical, correspondence or unknown."""
    game_type_id: int
    """-1 when the game type was not recorded."""
    count: int
    percentage: float
    avg_cp_loss: float
    game_count: int
    """Distinct eligible analyzed games of this type."""
    blunders_per_game: float | None
    """Blunders per eligible analyzed game; not a percentage."""


@dataclasses.dataclass(frozen=True, slots=True)
class BlundersByGameType:
    total_blunders: int
    by_game_type: tuple[GameTypeBlunderItem, ...]


@dataclasses.dataclass(frozen=True, slots=True)
class DifficultyBlunderItem:
    __pydantic_config__ = _docstring_config()

    difficulty: str
    """easy, medium, hard or unscored."""
    count: int
    percentage: float
    avg_cp_loss: float


@dataclasses.dataclass(frozen=True, slots=True)
class BlundersByDifficulty:
    total_blunders: int
    by_difficulty: tuple[DifficultyBlunderItem, ...]
