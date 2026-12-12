from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.requests import HTTPConnection

from blunder_tutor.core.request_slots import read_slot

if TYPE_CHECKING:
    from blunder_tutor.auth import UserContext
    from blunder_tutor.core.dependencies import DependencyContext


def user_scope(ctx: UserContext | DependencyContext) -> str:
    """`ctx.user_id` is the real id in credentials mode and `_local` in none mode, so cache
    isolation matches data isolation."""
    return ctx.user_id


def set_cache_scope(conn: HTTPConnection, scope: str) -> None:
    conn.state.user_scope = scope


def get_cache_scope(conn: HTTPConnection) -> str | None:
    return read_slot(conn.state, "user_scope", str)
