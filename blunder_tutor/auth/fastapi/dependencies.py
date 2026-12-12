from __future__ import annotations

from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from starlette.requests import HTTPConnection

from blunder_tutor.auth.core.types import UserContext


def set_user_context(conn: HTTPConnection, ctx: UserContext | None) -> None:
    conn.state.user_ctx = ctx


def get_optional_user_context(conn: HTTPConnection) -> UserContext | None:
    """None on paths the auth middleware did not resolve (exempt or unmounted)."""
    ctx = getattr(conn.state, "user_ctx", None)
    if ctx is None or isinstance(ctx, UserContext):
        return ctx
    raise TypeError(f"request.state.user_ctx holds {type(ctx).__name__}")


def get_user_context(request: Request) -> UserContext:
    ctx = get_optional_user_context(request)
    if ctx is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="unauthorized"
        )
    return ctx


UserContextDep = Annotated[UserContext, Depends(get_user_context)]
