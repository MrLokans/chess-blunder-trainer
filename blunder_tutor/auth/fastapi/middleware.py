from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from fastapi import Request, status
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.middleware.base import BaseHTTPMiddleware

from blunder_tutor.auth.core.service import AuthService
from blunder_tutor.auth.core.types import UserContext
from blunder_tutor.auth.fastapi.dependencies import set_user_context


@dataclass(frozen=True)
class MiddlewareConfig:
    cookie_name: str
    exempt_paths: frozenset[str] = field(default_factory=frozenset)
    exempt_prefixes: tuple[str, ...] = ()


def _wants_html(request: Request) -> bool:
    accept = request.headers.get("accept", "")
    if "text/html" in accept:
        return True
    if "application/json" in accept:
        return False
    # Browsers often omit Accept; treat non-/api paths as HTML so users get a /login
    # redirect, not a JSON 401.
    return not request.url.path.startswith("/api/")


class AuthMiddleware(BaseHTTPMiddleware):
    """Exempt paths run without a user context. Mutually exclusive with
    `BypassAuthMiddleware`. `service_provider` resolves the service per request because
    the host app builds it during startup, after middleware is registered."""

    def __init__(
        self,
        app,
        config: MiddlewareConfig,
        service_provider: Callable[[Request], AuthService],
    ) -> None:
        super().__init__(app)
        self._config = config
        self._service_provider = service_provider

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        service = self._service_provider(request)
        token = request.cookies.get(self._config.cookie_name)
        client_ip = request.client.host if request.client else None
        ctx: UserContext | None = None
        if token:
            ctx = await service.resolve_session(token, client_ip)

        if self._is_exempt(path):
            set_user_context(request, ctx)
            return await call_next(request)

        if ctx is None:
            if _wants_html(request):
                return RedirectResponse(
                    url=f"/login?next={path}", status_code=status.HTTP_302_FOUND
                )
            return JSONResponse(
                {"error": "unauthorized"}, status_code=status.HTTP_401_UNAUTHORIZED
            )

        set_user_context(request, ctx)
        return await call_next(request)

    def _is_exempt(self, path: str) -> bool:
        if path in self._config.exempt_paths:
            return True
        return any(path.startswith(prefix) for prefix in self._config.exempt_prefixes)
