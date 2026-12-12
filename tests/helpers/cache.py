from __future__ import annotations

from fastapi import FastAPI, Request

from blunder_tutor.auth import UserContext, UserId, Username
from blunder_tutor.auth.fastapi import set_user_context
from blunder_tutor.cache.backend import CacheBackend
from blunder_tutor.cache.runtime import CacheRuntime, set_cache_runtime
from blunder_tutor.web.dependencies import set_request_scope


def make_user_ctx(user_id: str, username: str | None = None) -> UserContext:
    return UserContext(
        user_id=UserId(user_id),
        username=Username(username or user_id),
        session_token=None,
    )


async def scoped_request(
    ctx: UserContext,
    backend: CacheBackend,
    *,
    default_ttl: int = 300,
    method: str = "GET",
    path: str = "/x",
) -> Request:
    """A Request whose `user_scope` was resolved by the production
    `set_request_scope` dependency from `ctx` — cache tests must exercise
    the real write-path scope derivation, never a hard-coded literal that
    could mask a write-vs-invalidate key mismatch.
    """
    app = FastAPI()
    set_cache_runtime(app, CacheRuntime(backend, default_ttl))
    request = Request(
        {"type": "http", "method": method, "path": path, "headers": [], "app": app}
    )
    set_user_context(request, ctx)
    await set_request_scope(request)
    return request
