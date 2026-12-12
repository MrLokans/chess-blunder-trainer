from __future__ import annotations

import hashlib
import io
import time
from typing import Any

import chess.pgn
from fastapi.routing import APIRouter
from pydantic import BaseModel, Field

from blunder_tutor.auth.fastapi import UserContextDep
from blunder_tutor.constants import JOB_TYPE_IMPORT_PGN
from blunder_tutor.events.event_types import JobExecutionRequestEvent
from blunder_tutor.repositories.game_types import GameMetadata
from blunder_tutor.web.dependencies import (
    ConfigDep,
    EventBusDep,
    GameRepoDep,
    JobServiceDep,
    SettingsRepoDep,
)

import_router = APIRouter()


# Far above any real single game; bounds the synchronous parse on the event loop.
MAX_PGN_CHARS = 100_000


class ImportRequest(BaseModel):
    pgn: str = Field(max_length=MAX_PGN_CHARS)


class ImportResponse(BaseModel):
    success: bool
    job_id: str | None = None
    game_id: str | None = None
    errors: list[str] | None = None


def _try_read_pgn(pgn_text: str) -> chess.pgn.Game | None:
    try:
        return chess.pgn.read_game(io.StringIO(pgn_text), Visitor=chess.pgn.GameBuilder)
    except Exception:
        return None


def _validate_and_parse_pgn(pgn_text: str) -> tuple[chess.pgn.Game | None, list[str]]:
    pgn_text = pgn_text.strip()
    if not pgn_text:
        return None, ["Invalid PGN format"]
    game = _try_read_pgn(pgn_text)
    if game is None:
        return None, ["Invalid PGN format"]
    if game.errors:
        return None, [f"Illegal move in PGN: {e}" for e in game.errors[:3]]
    if not list(game.mainline_moves()):
        return None, ["PGN contains no moves"]
    return game, []


def _normalize_pgn_date(pgn_date: str) -> str | None:
    if not pgn_date or "?" in pgn_date:
        return None
    return pgn_date.replace(".", "-")


def _generate_game_id(pgn_text: str) -> str:
    ts = int(time.time())
    h = hashlib.sha256(pgn_text.encode()).hexdigest()[:8]
    return f"manual-{ts}-{h}"


def _build_game_metadata(
    game_id: str,
    game: chess.pgn.Game,
    pgn_text: str,
    username: str,
) -> GameMetadata:
    headers = game.headers
    return GameMetadata(
        id=game_id,
        source="manual-import",
        username=username,
        white=headers.get("White", "?"),
        black=headers.get("Black", "?"),
        result=headers.get("Result", "*"),
        date=_normalize_pgn_date(headers.get("Date", "")),
        end_time_utc=_normalize_pgn_date(headers.get("Date", "")),
        time_control=headers.get("TimeControl", ""),
        pgn_content=pgn_text,
    )


@import_router.post("/api/import/pgn", response_model=ImportResponse)
async def import_pgn(
    payload: ImportRequest,
    config: ConfigDep,
    settings_repo: SettingsRepoDep,
    game_repo: GameRepoDep,
    job_service: JobServiceDep,
    event_bus: EventBusDep,
    user_ctx: UserContextDep,
) -> dict[str, Any]:
    game, errors = _validate_and_parse_pgn(payload.pgn)
    if errors:
        return {"success": False, "errors": errors}

    assert game is not None

    username = config.username
    if not username:
        usernames = await settings_repo.get_configured_usernames()
        username = next(iter(usernames.values())) if usernames else "anonymous"

    game_id = _generate_game_id(payload.pgn)

    existing = await game_repo.get_game(game_id)
    if existing:
        return {"success": False, "errors": ["Game already imported"]}

    await game_repo.insert_games(
        [_build_game_metadata(game_id, game, payload.pgn.strip(), username)]
    )

    job_id = await job_service.create_job(
        job_type=JOB_TYPE_IMPORT_PGN,
        username=username,
        max_games=1,
    )

    event = JobExecutionRequestEvent.create_execution_request(
        job_id=job_id,
        job_type=JOB_TYPE_IMPORT_PGN,
        user_id=user_ctx.user_id,
        game_id=game_id,
        username=username,
    )
    await event_bus.publish(event)

    return {"success": True, "job_id": job_id, "game_id": game_id}
