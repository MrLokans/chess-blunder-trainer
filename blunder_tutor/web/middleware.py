from __future__ import annotations

import json
import re
from functools import partial

from fastapi import Request, status
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import HTTPConnection

from blunder_tutor.auth.fastapi import get_optional_user_context
from blunder_tutor.features import DEFAULTS
from blunder_tutor.web.paths import AUTH_API_PREFIX, AUTH_UI_PATHS
from blunder_tutor.web.request_helpers import _cache_key, set_user_db_path
from blunder_tutor.web.settings_snapshot import get_settings_snapshot
from blunder_tutor.web.template_context import (
    DEFAULT_LOCALE_CONTEXT,
    LocaleContext,
    set_locale_context,
)
from blunder_tutor.web.tls import is_https_request


class UserDbPathMiddleware(BaseHTTPMiddleware):
    """With no `user_ctx` (pre-auth exempt paths) no path is set and `_db_path_for` returns
    None."""

    async def dispatch(self, request: Request, call_next):
        ctx = get_optional_user_context(request)
        if ctx is not None:
            resolver = request.app.state.db_path_resolver
            set_user_db_path(request, resolver(ctx.user_id))
        return await call_next(request)  # noqa: WPS204 — Starlette dispatch idiom; every middleware ends with this call.


_HTTP_POST = "POST"
MUTATION_METHODS = frozenset((_HTTP_POST, "PUT", "PATCH", "DELETE"))


# Empty by design; the hook lets a future public webhook in without gutting CSRF.
CSRF_EXEMPT_PREFIXES: tuple[str, ...] = ()


class CsrfOriginMiddleware(BaseHTTPMiddleware):
    """A belt over SameSite=Lax for the browsers it misses."""

    async def dispatch(self, request: Request, call_next):
        if request.method not in MUTATION_METHODS:
            return await call_next(request)

        path = request.url.path
        if any(path.startswith(p) for p in CSRF_EXEMPT_PREFIXES):
            return await call_next(request)

        if not _origin_matches_host(request):
            return JSONResponse(
                {"error": "csrf", "message": "Origin header mismatch"},
                status_code=status.HTTP_403_FORBIDDEN,
            )
        return await call_next(request)


def _origin_matches_host(request: HTTPConnection) -> bool:
    # Origin, else Referer. With neither it's a non-browser client or strict referrer
    # policy; SameSite=Lax is the primary defense, and browser CSRF needs cookies,
    # cross-origin initiation and headers, so absence isn't exploitable (Django's
    # posture).
    origin = request.headers.get("origin")
    referer = request.headers.get("referer")
    expected_host = _expected_host(request)

    if origin:
        return _extract_host(origin) == expected_host
    if referer:
        return _extract_host(referer) == expected_host
    return True


def _expected_host(request: HTTPConnection) -> str | None:
    host = request.headers.get("host")
    if host is None:
        return None
    return host.split(":", 1)[0].lower()


def _extract_host(url: str) -> str | None:
    # Not urllib.parse on purpose: crafted credentials or unicode could slip past a
    # lenient parser.
    if "://" not in url:
        return None
    after_scheme = url.split("://", 1)[1]
    for sep in ("/", "?", "#"):
        if sep in after_scheme:
            after_scheme = after_scheme.split(sep, 1)[0]
            break
    if "@" in after_scheme:
        after_scheme = after_scheme.rsplit("@", 1)[1]
    return after_scheme.split(":", 1)[0].lower()


_HTTP_PATCH = "PATCH"
_HTTP_DELETE = "DELETE"

# Profile endpoints are demo-safe: the in-memory repo intercepts mutations. `/sync` and
# `/stats/refresh` still make real read-only upstream calls, bounded by the provider's
# limits; accepted.
DEMO_ALLOWED_MUTATIONS: tuple[tuple[str, re.Pattern], ...] = (
    (_HTTP_POST, re.compile(r"^/api/submit$")),
    (_HTTP_POST, re.compile(r"^/api/analyze$")),
    (_HTTP_POST, re.compile(r"^/api/settings/locale$")),
    # Allowed in demo: SetupCheckMiddleware short-circuits on `demo_mode`, so the
    # persisted flag is never read.
    (_HTTP_POST, re.compile(r"^/api/setup/complete$")),
    (_HTTP_POST, re.compile(r"^/api/profiles/validate$")),
    (_HTTP_POST, re.compile(r"^/api/profiles$")),
    (_HTTP_PATCH, re.compile(r"^/api/profiles/\d+$")),
    (_HTTP_DELETE, re.compile(r"^/api/profiles/\d+$")),
    (_HTTP_POST, re.compile(r"^/api/profiles/\d+/sync$")),
    (_HTTP_POST, re.compile(r"^/api/profiles/\d+/stats/refresh$")),
)


class DemoModeMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if not getattr(request.app.state, "demo_mode", False):
            return await call_next(request)

        method = request.method
        path = request.url.path

        if method in MUTATION_METHODS:
            for m, pattern in DEMO_ALLOWED_MUTATIONS:
                if method == m and pattern.search(path):
                    return await call_next(request)

            return JSONResponse(
                status_code=status.HTTP_403_FORBIDDEN,
                content={
                    "error": "demo_mode",
                    "message": "This action is disabled in demo mode",
                },
            )

        return await call_next(request)


# Listed explicitly so tightening `/api/` later doesn't trap the auth API behind setup.
_SETUP_EXEMPT_PATHS = AUTH_UI_PATHS | frozenset(
    ("/api/", "/health", "/static", "/favicon.ico", AUTH_API_PREFIX)
)


class SetupCheckMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if getattr(request.app.state, "demo_mode", False):
            return await call_next(request)

        if any(request.url.path.startswith(path) for path in _SETUP_EXEMPT_PATHS):
            return await call_next(request)

        cache = request.app.state.setup_completed_cache
        key = _cache_key(request)
        completed = cache.get(key)
        if completed is None:
            # Snapshot warms the caches as a side effect; keep the cache check above so
            # a warm path skips the DB open.
            snapshot = await get_settings_snapshot(request)
            completed = snapshot.setup_completed
            if completed is None:
                # DB unavailable (pre-auth or initializing): let the request through;
                # downstream auth/route logic decides.
                return await call_next(request)

        if not completed:
            return RedirectResponse(url="/setup", status_code=status.HTTP_303_SEE_OTHER)

        return await call_next(request)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Baseline non-CSP hardening headers.

    No CSP yet: the Vite frontend mixes bundles with inline module scripts and would
    need per-render nonces.

    - `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy:
      strict-origin-when-cross-origin`.
    - `Strict-Transport-Security` only over HTTPS; on plain HTTP it would poison the
      browser's HSTS cache.
    - `Cache-Control: no-store` on authenticated responses so shared caches cannot serve
      one user's payload to another."""

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault(
            "Referrer-Policy", "strict-origin-when-cross-origin"
        )
        auth_config = getattr(request.app.state, "auth_config", None)
        if auth_config is not None and is_https_request(request, auth_config):
            response.headers.setdefault(
                "Strict-Transport-Security",
                "max-age=31536000; includeSubDomains",
            )
        # no-store on HTML and authenticated JSON so shared caches never serve one
        # user's payload to another (OWASP Session Management 6.4).
        content_type = response.headers.get("content-type", "")
        ctx = get_optional_user_context(request)
        authenticated = ctx is not None and ctx.is_authenticated
        if "text/html" in content_type or authenticated:
            response.headers["Cache-Control"] = "no-store"
        return response


def _match_accept_language(header: str, available) -> str | None:
    for part in header.split(","):
        lang = part.split(";")[0].strip().split("-")[0].lower()
        if lang in available:
            return lang
    return None


class LocaleMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        locale = await self._detect_locale(request)

        i18n = getattr(request.app.state, "i18n", None)
        if i18n is not None:
            translate = partial(i18n.t, locale)
            translations_json = json.dumps(i18n.get_all(locale), ensure_ascii=False)
        else:
            translate = DEFAULT_LOCALE_CONTEXT.t
            translations_json = "{}"

        path = request.url.path
        if not path.startswith(("/static", "/api/", "/health", "/favicon")):
            features = await self._load_features(request)
        else:
            features = {f.value: v for f, v in DEFAULTS.items()}

        set_locale_context(
            request,
            LocaleContext(
                locale=locale,
                t=translate,
                translations_json=translations_json,
                features=features,
                features_json=json.dumps(features),
            ),
        )
        return await call_next(request)

    async def _load_features(self, request: Request) -> dict[str, bool]:
        cache = request.app.state.features_cache
        key = _cache_key(request)
        cached = cache.get(key)
        if cached is not None:
            return cached
        snapshot = await get_settings_snapshot(request)
        if snapshot.features is None:
            return {f.value: v for f, v in DEFAULTS.items()}
        return snapshot.features

    async def _detect_locale(self, request: Request) -> str:
        i18n = getattr(request.app.state, "i18n", None)
        available = i18n.available_locales() if i18n else ()

        cookie_locale = request.cookies.get("locale")
        if cookie_locale is not None and cookie_locale in available:
            return cookie_locale

        cached = request.app.state.locale_cache.get(_cache_key(request))
        if cached is not None:
            return cached

        snapshot = await get_settings_snapshot(request)
        if snapshot.locale is not None and snapshot.locale in available:
            return snapshot.locale

        accept = request.headers.get("accept-language", "")
        return _match_accept_language(accept, available) or "en"
