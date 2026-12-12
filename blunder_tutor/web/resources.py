from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from fastapi import HTTPException, Request, status

from blunder_tutor.auth import AuthService, SqliteStorage


@dataclass(frozen=True, slots=True)
class AuthResources:
    """`app.state.auth` is None under `AUTH_MODE=none`; readers must check before
    dereferencing.

    Holds `Storage` (not the raw `AuthDb`); `AuthConfig` lives on `app.state.config`
    because it exists in both modes."""

    storage: SqliteStorage
    service: AuthService
    db_path: Path
    users_dir: Path


def auth_service_provider(request: Request) -> AuthService:
    """404 for the auth router under `AUTH_MODE=none`, where the auth API is not served.
    `AuthMiddleware` is only mounted in credentials mode, so it never hits this."""
    auth = request.app.state.auth
    if auth is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    return auth.service
