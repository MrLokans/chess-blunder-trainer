from __future__ import annotations

from pathlib import Path

from fastapi import Request
from starlette.requests import HTTPConnection

from blunder_tutor.auth.fastapi import get_optional_user_context
from blunder_tutor.core.request_slots import read_slot
from blunder_tutor.web.bypass_auth import LOCAL_USER_ID

# Reuses the bypass user's `_local` id so both modes share one key; consumers must call
# `_cache_key`, never the literal.
_NONE_MODE_CACHE_KEY = LOCAL_USER_ID


def _cache_key(request: Request) -> str:
    ctx = get_optional_user_context(request)
    if ctx is not None:
        return ctx.user_id
    return _NONE_MODE_CACHE_KEY


def set_user_db_path(conn: HTTPConnection, path: Path) -> None:
    conn.state.user_db_path = path


def get_user_db_path(request: Request) -> Path | None:
    """None on pre-auth exempt paths so callers use defaults instead of opening an
    un-migrated DB."""
    return read_slot(request.state, "user_db_path", Path)
