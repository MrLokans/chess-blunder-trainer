from __future__ import annotations

import asyncio
import logging
from collections.abc import Coroutine, MutableMapping
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from datetime import timedelta
from functools import partial
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi_throttle import RateLimiter
from starlette.middleware.trustedhost import TrustedHostMiddleware

from blunder_tutor import auth as auth_pkg
from blunder_tutor.analysis.engine_pool import WorkCoordinator
from blunder_tutor.auth.fastapi import SESSION_COOKIE_NAME
from blunder_tutor.background.executor import DbPathResolver, JobExecutor
from blunder_tutor.background.scheduler import BackgroundScheduler
from blunder_tutor.cache.backend import InMemoryCacheBackend, NullCacheBackend
from blunder_tutor.cache.invalidation import CacheInvalidator
from blunder_tutor.constants import AUTH_MODE_CREDENTIALS, AUTH_MODE_NONE
from blunder_tutor.events.event_bus import EventBus
from blunder_tutor.events.websocket_manager import ConnectionManager
from blunder_tutor.i18n.manager import TranslationManager
from blunder_tutor.migrations import run_migrations
from blunder_tutor.observability import init_observability, shutdown_observability
from blunder_tutor.repositories.base import settle_abandoned_connections
from blunder_tutor.repositories.job_repository import JobRepository
from blunder_tutor.repositories.settings import SettingsRepository
from blunder_tutor.web import routes
from blunder_tutor.web.auth_hooks import (
    BlunderTutorFilePermissionPolicy,
    make_after_delete_hook,
    materialize_user_dir,
    resolve_user_db_path,
)
from blunder_tutor.web.bypass_auth import LOCAL_USER_ID, BypassAuthMiddleware
from blunder_tutor.web.config import AppConfig, AuthConfig
from blunder_tutor.web.host_policy import LOOPBACK_HOSTS, LocalHostOnlyMiddleware
from blunder_tutor.web.middleware import (
    CsrfOriginMiddleware,
    DemoModeMiddleware,
    LocaleMiddleware,
    SecurityHeadersMiddleware,
    SetupCheckMiddleware,
    UserDbPathMiddleware,
)
from blunder_tutor.web.paths import AUTH_API_PREFIX, AUTH_UI_PATHS
from blunder_tutor.web.per_user_cache import PerUserCache
from blunder_tutor.web.resources import (
    AppResources,
    AuthResources,
    app_resources,
    auth_service_provider,
    set_app_resources,
)
from blunder_tutor.web.template_context import i18n_context, user_context
from blunder_tutor.web.throttle import create_engine_throttle
from blunder_tutor.web.vite import vite_asset

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Background:
    """What startup starts and shutdown stops; no request reads it, so it stays out of
    `app.state`."""

    job_executor: JobExecutor
    scheduler: BackgroundScheduler
    broadcast_task: asyncio.Task
    cache_invalidator: CacheInvalidator


async def _list_users_none_mode() -> list[auth_pkg.UserId]:
    return [LOCAL_USER_ID]


async def _list_users_credentials_mode(users_repo) -> list[auth_pkg.UserId]:
    return [u.id for u in await users_repo.list_all()]


def _build_auth_service(
    storage: auth_pkg.SqliteStorage,
    rules: auth_pkg.ValidationRules,
    auth_config,
    users_dir: Path,
    per_user_caches: tuple[PerUserCache, ...],
) -> auth_pkg.AuthService:
    hasher = auth_pkg.BcryptHasher(rules, cost=auth_config.bcrypt_cost)
    return auth_pkg.AuthService(
        storage=storage,
        providers={
            auth_pkg.CREDENTIALS_PROVIDER_NAME: auth_pkg.CredentialsProvider(
                identities=storage.identities, hasher=hasher, rules=rules
            ),
        },
        hasher=hasher,
        quota=auth_pkg.MaxUsersQuota(auth_config.max_users),
        invite_policy=auth_pkg.HmacInvitePolicy(setup_repo=storage.setup),
        session_config=auth_pkg.SessionConfig(
            max_age=timedelta(seconds=auth_config.session_max_age_seconds),
            idle=timedelta(seconds=auth_config.session_idle_seconds),
        ),
        on_after_register=partial(materialize_user_dir, users_dir),
        on_after_delete=make_after_delete_hook(users_dir, *per_user_caches),
    )


async def _handle_first_user_invite(
    storage: auth_pkg.SqliteStorage, secret_key: str | None
) -> None:
    try:
        invite = await storage.setup.get(auth_pkg.INVITE_CODE_SETUP_KEY)
        if invite is None:
            assert secret_key is not None  # validated at boot
            invite = auth_pkg.generate_invite_code(secret_key)
            await storage.setup.put(auth_pkg.INVITE_CODE_SETUP_KEY, invite)
    except Exception:
        # Non-fatal: a bad invite-code write shouldn't block the app
        # from booting. Operators can always re-bootstrap via the CLI.
        log.exception("Failed to generate or persist first-user invite code")
        return
    log.warning("=" * 60)
    log.warning("FIRST-USER SETUP: invite code required at /setup")
    log.warning("Invite code: %s", invite)
    log.warning("=" * 60)


def _warn_insecure_cookie_posture(auth_config) -> None:
    if auth_config.cookie_secure is None and not auth_config.trust_proxy:
        log.warning(
            "AUTH_MODE=credentials is configured but neither "
            "AUTH_COOKIE_SECURE nor AUTH_TRUST_PROXY is set. Session "
            "cookies will drop the Secure flag on plain HTTP. Set "
            "AUTH_COOKIE_SECURE=true (HTTPS-direct) or AUTH_TRUST_PROXY"
            "=true + X-Forwarded-Proto in your reverse proxy."
        )


def _build_auth_resources(
    config: AppConfig, per_user_caches: tuple[PerUserCache, ...]
) -> AuthResources:
    """Nothing here opens the database; `_bootstrap_auth` does that on the app's loop."""
    auth_db_path = config.data.db_path.parent / "auth.sqlite3"
    users_dir = config.data.db_path.parent / "users"
    users_dir.mkdir(parents=True, exist_ok=True)
    storage = auth_pkg.SqliteStorage(auth_pkg.AuthDb(auth_db_path))
    service = _build_auth_service(
        storage,
        auth_pkg.ValidationRules.default(),
        config.auth,
        users_dir,
        per_user_caches,
    )
    return AuthResources(
        storage=storage, service=service, db_path=auth_db_path, users_dir=users_dir
    )


async def _bootstrap_auth(auth: AuthResources, auth_config: AuthConfig) -> None:
    """Runs on the app's event loop so aiosqlite connections match the request handlers'
    loop."""
    await auth_pkg.initialize_auth_schema(
        auth.db_path, BlunderTutorFilePermissionPolicy()
    )
    await auth.storage.auth_db.connect()

    _warn_insecure_cookie_posture(auth_config)

    if await auth.service.user_count() == 0:
        await _handle_first_user_invite(auth.storage, auth_config.secret_key)

    await scan_orphans(auth.storage.users, auth.users_dir)


def _user_lister(app_res: AppResources):
    if app_res.auth is not None:
        return partial(_list_users_credentials_mode, app_res.auth.storage.users)
    return _list_users_none_mode


async def _fail_interrupted_jobs(app_res: AppResources) -> None:
    for user_id in await _user_lister(app_res)():
        db_path = app_res.db_path_resolver(user_id)
        if not db_path.exists():
            continue
        async with JobRepository(db_path) as repo:
            failed = await repo.fail_interrupted_jobs()
        if failed:
            log.warning("Marked %d interrupted job(s) as failed in %s", failed, db_path)


def _build_job_executor(app_res: AppResources) -> JobExecutor:
    return JobExecutor(
        event_bus=app_res.event_bus,
        db_path_resolver=app_res.db_path_resolver,
        engine_path=app_res.config.engine_path,
        work_coordinator=app_res.work_coordinator,
    )


def _build_scheduler(app_res: AppResources) -> BackgroundScheduler:
    return BackgroundScheduler(
        event_bus=app_res.event_bus,
        engine_path=app_res.config.engine_path,
        list_users=_user_lister(app_res),
        db_path_resolver=app_res.db_path_resolver,
    )


async def scan_orphans(users: auth_pkg.UserRepo, users_dir: Path) -> None:
    """Diagnostic only: deletion is the operator's call, since orphans appear after partial
    restores or crashes mid-delete."""
    if not users_dir.exists():
        return
    known = {u.id for u in await users.list_all()}
    for child in users_dir.iterdir():
        if (
            child.is_dir()
            and auth_pkg.is_user_id_shape(child.name)
            and child.name not in known
        ):
            log.warning("Orphan user directory found (not deleted): %s", child)


async def _seed_locale_cache(app_res: AppResources) -> None:
    config = app_res.config
    # None-mode only: credentials mode resolves settings per request, so the locale
    # cache starts empty there.
    if config.auth.mode != AUTH_MODE_NONE:
        return
    async with SettingsRepository.from_config(config) as settings_repo:
        saved_locale = await settings_repo.read_setting("locale")
    if saved_locale:
        app_res.locale_cache.set(LOCAL_USER_ID, saved_locale)


def _on_supervised_exit(name: str, task: asyncio.Task) -> None:
    if task.cancelled():
        return
    exc = task.exception()
    if exc is not None:
        log.error("Supervised task %r crashed", name, exc_info=exc)
    else:
        log.error(
            "Supervised task %r exited unexpectedly; it must run for the "
            "process lifetime",
            name,
        )


def _supervise(name: str, coro: Coroutine[Any, Any, None]) -> asyncio.Task:
    # A fire-and-forget task's crash is invisible until GC, which never happens for a
    # process-lifetime task; the done-callback logs it. `job_executor.run()` has the
    # same issue (separate ticket).
    task = asyncio.create_task(coro, name=name)
    task.add_done_callback(partial(_on_supervised_exit, name))
    return task


async def _run_startup(app_res: AppResources) -> Background:  # noqa: WPS217 — ordered startup sequence; splitting it hides the ordering constraints.
    # First, so any later startup exception is captured by Sentry.
    init_observability(app_res.config.observability)

    await app_res.work_coordinator.start()

    # Must precede executor/scheduler: the multi-user `UserLister` needs the AuthDb.
    if app_res.auth is not None:
        await _bootstrap_auth(app_res.auth, app_res.config.auth)

    await _seed_locale_cache(app_res)
    await _fail_interrupted_jobs(app_res)

    job_executor = _build_job_executor(app_res)
    scheduler = _build_scheduler(app_res)
    scheduler.start()

    # Subscribe before yield so events published during requests don't race the
    # subscription.
    await job_executor.subscribe()

    broadcast_task = _supervise(
        "ws-broadcast", app_res.connection_manager.start_broadcasting()
    )
    asyncio.create_task(job_executor.run())
    cache_invalidator = CacheInvalidator(
        cache=app_res.cache, event_bus=app_res.event_bus
    )
    await cache_invalidator.start()
    return Background(
        job_executor=job_executor,
        scheduler=scheduler,
        broadcast_task=broadcast_task,
        cache_invalidator=cache_invalidator,
    )


async def _close_storage(app_res: AppResources) -> None:
    # After executor/scheduler shutdown, which is what abandons in-flight opens.
    await settle_abandoned_connections()
    # AuthDb owns the shared connection. Providers hold no resources, so `AuthService`
    # has no close.
    if app_res.auth is not None:
        await app_res.auth.storage.auth_db.close()


async def _run_cleanup(app_res: AppResources, background: Background) -> None:
    # Cancelling runs the broadcaster's finally, which closes the coalescer;
    # `_on_supervised_exit` stays silent on cancel.
    broadcast_task = background.broadcast_task
    broadcast_task.cancel()
    with suppress(asyncio.CancelledError):
        await broadcast_task
    await background.cache_invalidator.stop()
    await background.job_executor.shutdown()
    background.scheduler.shutdown()
    await app_res.work_coordinator.shutdown()
    await _close_storage(app_res)


async def _run_shutdown(app_res: AppResources, background: Background) -> None:
    try:  # noqa: WPS501 — bare try/finally is intentional: re-raise the original cleanup failure but still flush Sentry.
        await _run_cleanup(app_res, background)
    finally:
        # In `finally` so a failure in earlier cleanup still flushes buffered events;
        # the flush has its own 2s timeout.
        shutdown_observability()


@asynccontextmanager
async def lifespan(app: FastAPI):
    app_res = app_resources(app)
    background = await _run_startup(app_res)
    yield
    await _run_shutdown(app_res, background)


def _register_template_globals(
    template_globals: MutableMapping[str, Any],
    i18n: TranslationManager,
    config: AppConfig,
) -> None:
    # A parameter, not a local alias: ty infers the unannotated Environment.globals
    # from Jinja's defaults and keeps that narrow type through an assignment.
    template_globals["available_locales"] = i18n.available_locales
    template_globals["vite_asset"] = partial(vite_asset, dev_mode=config.vite_dev)
    template_globals["demo_mode"] = config.demo_mode
    template_globals["analytics_enabled"] = config.analytics.enabled
    template_globals["plausible_domain"] = config.analytics.plausible_domain
    template_globals["plausible_script_url"] = config.analytics.plausible_script_url


def _build_templates(config: AppConfig, i18n: TranslationManager) -> Jinja2Templates:
    templates = Jinja2Templates(
        directory=str(config.data.template_dir),
        context_processors=[i18n_context, user_context],
    )
    _register_template_globals(templates.env.globals, i18n, config)
    return templates


def _rate_limiter(
    times: int, seconds: int, trust_proxy: bool, what: str
) -> RateLimiter:
    # RateLimiter is stateful (in-memory window): one instance per process.
    # `trust_proxy` defaults False so a spoofed `X-Forwarded-For` can't bypass it;
    # enable only behind a proxy that overwrites the header.
    return RateLimiter(
        times=times,
        seconds=seconds,
        trust_proxy=trust_proxy,
        add_headers=True,
        detail=f"Too many {what} attempts; please wait and try again.",
    )


def _db_path_resolver(config: AppConfig, auth: AuthResources | None) -> DbPathResolver:
    if auth is not None:
        # Per-user DB topology lives here, not in the auth core; the middleware and the
        # background workers share this one mapping.
        return partial(resolve_user_db_path, auth.users_dir)
    # Single-user topology: every request resolves to the legacy DB.
    none_db_path = config.data.db_path
    return lambda _user_id: none_db_path


def build_resources(config: AppConfig) -> AppResources:
    """Builds without I/O beyond creating directories; the lifespan opens databases and
    starts workers."""
    event_bus = EventBus()
    # Always present so middleware never lazy-inits.
    setup_completed_cache = PerUserCache[bool]()
    locale_cache = PerUserCache[str]()
    features_cache = PerUserCache[dict[str, bool]]()
    auth = None
    if config.auth.mode == AUTH_MODE_CREDENTIALS:
        auth = _build_auth_resources(
            config, (setup_completed_cache, locale_cache, features_cache)
        )
    i18n = TranslationManager(Path(__file__).parent.parent.parent / "locales")
    auth_config = config.auth
    return AppResources(
        config=config,
        auth=auth,
        db_path_resolver=_db_path_resolver(config, auth),
        event_bus=event_bus,
        connection_manager=ConnectionManager(event_bus),
        work_coordinator=WorkCoordinator(engine_path=config.engine_path),
        i18n=i18n,
        templates=_build_templates(config, i18n),
        cache=InMemoryCacheBackend() if config.cache.enabled else NullCacheBackend(),
        setup_completed_cache=setup_completed_cache,
        locale_cache=locale_cache,
        features_cache=features_cache,
        login_rate_limiter=_rate_limiter(
            auth_config.login_rate_limit,
            auth_config.login_rate_window_seconds,
            auth_config.trust_proxy,
            "login",
        ),
        signup_rate_limiter=_rate_limiter(
            auth_config.signup_rate_limit,
            auth_config.signup_rate_window_seconds,
            auth_config.trust_proxy,
            "signup",
        ),
        engine_throttle=create_engine_throttle(config),
    )


def _mirror_legacy_state(app: FastAPI, app_res: AppResources) -> None:
    # shortcut: readers still on the old keys; removed once they read `resources()`.
    app.state.config = app_res.config
    app.state.auth = app_res.auth
    app.state.db_path_resolver = app_res.db_path_resolver
    app.state.event_bus = app_res.event_bus
    app.state.connection_manager = app_res.connection_manager
    app.state.work_coordinator = app_res.work_coordinator
    app.state.i18n = app_res.i18n
    app.state.templates = app_res.templates
    app.state.cache = app_res.cache
    app.state.setup_completed_cache = app_res.setup_completed_cache
    app.state.locale_cache = app_res.locale_cache
    app.state.features_cache = app_res.features_cache
    app.state.login_rate_limiter = app_res.login_rate_limiter
    app.state.signup_rate_limiter = app_res.signup_rate_limiter
    app.state.engine_throttle = app_res.engine_throttle


def _register_middleware(app: FastAPI, config: AppConfig) -> None:
    # Middleware runs in reverse add order: the last one added is outermost.
    app.add_middleware(SetupCheckMiddleware)
    app.add_middleware(DemoModeMiddleware)
    app.add_middleware(LocaleMiddleware)
    # Must run after `AuthMiddleware` (sets `user_ctx`) and before middleware that opens
    # per-user DBs; added before Auth, so it executes after.
    app.add_middleware(UserDbPathMiddleware)
    # Auth and Bypass middleware are mutually exclusive: both write `user_ctx`, so the
    # inner would overwrite the outer.
    if config.auth.mode == AUTH_MODE_CREDENTIALS:
        app.add_middleware(
            auth_pkg.AuthMiddleware,
            config=auth_pkg.MiddlewareConfig(
                cookie_name=SESSION_COOKIE_NAME,
                exempt_paths=AUTH_UI_PATHS | {"/health", "/favicon.ico"},
                exempt_prefixes=("/static", AUTH_API_PREFIX),
            ),
            service_provider=auth_service_provider,
        )
    else:
        app.add_middleware(BypassAuthMiddleware)
    # Added late so CSRF runs before Auth: a cross-origin mutation must be rejected
    # before Auth's /login redirect or any other side effect.
    app.add_middleware(CsrfOriginMiddleware)
    # Added last so the Host allowlist runs first: without it, a shared-vhost deploy
    # lets a cross-origin attacker pass the CSRF Origin/Host check with a spoofed Host,
    # and a no-login instance is open to DNS rebinding.
    if config.allowed_hosts is not None:
        app.add_middleware(
            TrustedHostMiddleware,
            allowed_hosts=[*config.allowed_hosts, *LOOPBACK_HOSTS],
        )
    elif config.auth.mode == AUTH_MODE_NONE and not config.demo_mode:
        app.add_middleware(LocalHostOnlyMiddleware)
    # Outermost so the headers reach every response, including the rejections and
    # redirects that the Host, CSRF and Auth layers return without calling the app.
    app.add_middleware(SecurityHeadersMiddleware)


def build_app(config: AppConfig) -> FastAPI:
    if config.auth.mode == AUTH_MODE_NONE:
        run_migrations(config.data.db_path)
    app = FastAPI(lifespan=lifespan)
    app_res = build_resources(config)
    set_app_resources(app, app_res)
    _mirror_legacy_state(app, app_res)

    static_dir = Path(__file__).parent / "static"
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    _register_middleware(app, config)
    return routes.configure_router(app)
