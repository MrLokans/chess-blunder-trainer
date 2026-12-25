from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from fastapi import HTTPException, Request, status
from starlette.applications import Starlette
from starlette.requests import HTTPConnection

from blunder_tutor.auth import AuthService, SqliteStorage
from blunder_tutor.cache.runtime import CacheRuntime, set_cache_runtime
from blunder_tutor.core.request_slots import read_slot

if TYPE_CHECKING:
    from fastapi.templating import Jinja2Templates
    from fastapi_throttle import RateLimiter

    from blunder_tutor.analysis.engine_pool import WorkCoordinator
    from blunder_tutor.background.executor import DbPathResolver
    from blunder_tutor.events.event_bus import EventBus
    from blunder_tutor.events.websocket_manager import ConnectionManager
    from blunder_tutor.i18n.manager import TranslationManager
    from blunder_tutor.web.config import AppConfig
    from blunder_tutor.web.per_user_cache import PerUserCache


@dataclass(frozen=True, slots=True)
class AuthResources:
    """Holds `Storage` (not the raw `AuthDb`); `AuthConfig` lives on
    `AppResources.config` because it exists in both modes."""

    storage: SqliteStorage
    service: AuthService
    db_path: Path
    users_dir: Path


def auth_service_provider(request: Request) -> AuthService:
    """404 for the auth router under `AUTH_MODE=none`, where the auth API is not served.
    `AuthMiddleware` is only mounted in credentials mode, so it never hits this."""
    auth = resources(request).auth
    if auth is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    return auth.service


@dataclass(frozen=True, slots=True)
class AppResources:
    """Everything the app builds once and requests share. `auth` is None under
    `AUTH_MODE=none`."""

    config: AppConfig
    auth: AuthResources | None
    db_path_resolver: DbPathResolver
    event_bus: EventBus
    connection_manager: ConnectionManager
    work_coordinator: WorkCoordinator
    i18n: TranslationManager
    templates: Jinja2Templates
    cache: CacheRuntime
    setup_completed_cache: PerUserCache[bool]
    locale_cache: PerUserCache[str]
    features_cache: PerUserCache[dict[str, bool]]
    login_rate_limiter: RateLimiter
    signup_rate_limiter: RateLimiter
    engine_throttle: RateLimiter


def set_app_resources(app: Starlette, app_res: AppResources) -> None:
    app.state.resources = app_res
    # `@cached` reads the cache from its own slot; installing both here keeps them one
    # object.
    set_cache_runtime(app, app_res.cache)


def app_resources(app: Starlette) -> AppResources:
    found = read_slot(app.state, "resources", AppResources)
    if found is None:
        raise RuntimeError(
            "app.state.resources is unset; build the app with create_app"
        )
    return found


def resources(conn: HTTPConnection) -> AppResources:
    return app_resources(conn.app)
