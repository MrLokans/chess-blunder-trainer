from __future__ import annotations

from dataclasses import dataclass

from starlette.applications import Starlette
from starlette.requests import HTTPConnection

from blunder_tutor.cache.backend import CacheBackend
from blunder_tutor.core.request_slots import read_slot


@dataclass(frozen=True, slots=True)
class CacheRuntime:
    """The cache package sits below `web`, so `@cached` reads its own slot rather than
    `AppResources`."""

    backend: CacheBackend
    default_ttl: int


def set_cache_runtime(app: Starlette, runtime: CacheRuntime) -> None:
    app.state.cache_runtime = runtime


def get_cache_runtime(conn: HTTPConnection) -> CacheRuntime:
    found = read_slot(conn.app.state, "cache_runtime", CacheRuntime)
    if found is None:
        raise RuntimeError(
            "app.state.cache_runtime is unset; build the app with create_app"
        )
    return found
