"""Stats results. Each class is also the FastAPI `response_model` of its route, so it
is the single definition of that response shape. Pydantic reads the attribute
docstrings into the OpenAPI field descriptions."""

from __future__ import annotations

import dataclasses

from pydantic import ConfigDict

_DOCSTRINGS = ConfigDict(use_attribute_docstrings=True)


@dataclasses.dataclass(frozen=True, slots=True)
class PhaseBlunderItem:
    __pydantic_config__ = _DOCSTRINGS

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
    __pydantic_config__ = _DOCSTRINGS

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
    __pydantic_config__ = _DOCSTRINGS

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
    __pydantic_config__ = _DOCSTRINGS

    date: str | None
    """Game date, YYYY-MM-DD; null when the end time could not be parsed."""
    color: str
    count: int


@dataclasses.dataclass(frozen=True, slots=True)
class BlundersByColor:
    total_blunders: int
    by_color: tuple[ColorBlunderItem, ...]
    blunders_by_date: tuple[ColorDateBlunderItem, ...]


@dataclasses.dataclass(frozen=True, slots=True)
class TacticalPatternItem:
    __pydantic_config__ = _DOCSTRINGS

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
    __pydantic_config__ = _DOCSTRINGS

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
    __pydantic_config__ = _DOCSTRINGS

    difficulty: str
    """easy, medium, hard or unscored."""
    count: int
    percentage: float
    avg_cp_loss: float


@dataclasses.dataclass(frozen=True, slots=True)
class BlundersByDifficulty:
    total_blunders: int
    by_difficulty: tuple[DifficultyBlunderItem, ...]


@dataclasses.dataclass(frozen=True, slots=True)
class DashboardStats:
    total_games: int
    analyzed_games: int
    total_blunders: int
    pending_analysis: int


@dataclasses.dataclass(frozen=True, slots=True)
class GameBreakdownItem:
    source: str
    username: str
    total_games: int
    analyzed_games: int
    pending_games: int
    oldest_game_date: str | None
    newest_game_date: str | None


@dataclasses.dataclass(frozen=True, slots=True)
class DateBlunderCount:
    __pydantic_config__ = _DOCSTRINGS

    date: str | None
    """Game date, YYYY-MM-DD; null when the end time could not be parsed."""
    count: int


@dataclasses.dataclass(frozen=True, slots=True)
class BlunderBreakdown:
    total_blunders: int
    avg_cp_loss: float
    blunders_by_date: tuple[DateBlunderCount, ...]


@dataclasses.dataclass(frozen=True, slots=True)
class AnalysisProgress:
    total_jobs: int
    completed_jobs: int
    failed_jobs: int
    in_progress_jobs: int


@dataclasses.dataclass(frozen=True, slots=True)
class GamesByDateItem:
    __pydantic_config__ = _DOCSTRINGS

    date: str
    game_count: int
    avg_accuracy: float
    """Average game accuracy, 0-100."""


@dataclasses.dataclass(frozen=True, slots=True)
class GamesByHourItem:
    __pydantic_config__ = _DOCSTRINGS

    hour: int
    """Hour of day, 0-23, in the requested timezone."""
    game_count: int
    avg_accuracy: float
    """Average game accuracy, 0-100."""


@dataclasses.dataclass(frozen=True, slots=True)
class CollapseDistributionItem:
    __pydantic_config__ = _DOCSTRINGS

    move_range: str
    """Move-number bucket of the first blunder, e.g. 1-5, 6-10 or 41+."""
    count: int


@dataclasses.dataclass(frozen=True, slots=True)
class CollapsePointResponse:
    __pydantic_config__ = _DOCSTRINGS

    avg_collapse_move: int | None
    """Average move number of the first blunder; null when no game has one."""
    median_collapse_move: int | None
    distribution: tuple[CollapseDistributionItem, ...]
    total_games_with_blunders: int
    total_games_without_blunders: int


@dataclasses.dataclass(frozen=True, slots=True)
class ConversionResilienceResponse:
    __pydantic_config__ = _DOCSTRINGS

    conversion_rate: float
    """Percentage of games with a winning position that the user won."""
    resilience_rate: float
    """Percentage of games with a losing position that the user drew or won."""
    games_with_advantage: int
    games_converted: int
    games_with_disadvantage: int
    games_saved: int


@dataclasses.dataclass(frozen=True, slots=True)
class GameGrowthEntry:
    game_id: str
    end_time_utc: str | None
    blunder_count: int
    avg_cpl: float
    avg_blunder_cpl: float
    catastrophic_count: int
    total_blunders: int


@dataclasses.dataclass(frozen=True, slots=True)
class TrainingStats:
    __pydantic_config__ = _DOCSTRINGS

    total_attempts: int
    correct_attempts: int
    incorrect_attempts: int
    unique_puzzles: int
    accuracy: float
    """Percentage of correct attempts, 0 to 100, rounded to one decimal."""


@dataclasses.dataclass(frozen=True, slots=True)
class DailyActivityItem:
    total: int
    correct: int
    incorrect: int


@dataclasses.dataclass(frozen=True, slots=True)
class ActivityHeatmapResponse:
    __pydantic_config__ = _DOCSTRINGS

    daily_counts: dict[str, DailyActivityItem]
    """Puzzle attempts per day, keyed by YYYY-MM-DD."""
    max_count: int
    total_days: int
    """Number of days with activity."""
    total_attempts: int
