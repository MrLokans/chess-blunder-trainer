from __future__ import annotations

from datetime import datetime, timedelta
from functools import partial
from pathlib import Path

from fastapi import FastAPI

from blunder_tutor.auth import (
    CREDENTIALS_PROVIDER_NAME,
    AuthDb,
    AuthService,
    BcryptHasher,
    CredentialsProvider,
    InvitePolicy,
    MaxUsersQuota,
    OpenSignup,
    QuotaPolicy,
    SessionConfig,
    SessionRepository,
    SessionToken,
    SqliteStorage,
    Storage,
    UserId,
    ValidationRules,
)
from blunder_tutor.web.auth_hooks import (
    cleanup_user_dir,
    materialize_user_dir,
)
from blunder_tutor.web.resources import AuthResources, app_resources


def build_test_auth_service(
    *,
    auth_db: AuthDb,
    users_dir: Path,
    session_max_age: timedelta = timedelta(days=30),
    session_idle: timedelta = timedelta(days=7),
    max_users: int = 1024,
    invite_policy: InvitePolicy | None = None,
) -> AuthService:
    """Construct an :class:`AuthService` with production-equivalent
    SQLite-backed wiring. ``max_users`` defaults high so the cap is
    effectively off; tests that exercise the cap explicitly pass a
    smaller value (or use the ``credentials_app`` fixture which boots
    via ``MAX_USERS=1`` at the env level).

    ``invite_policy`` defaults to :class:`OpenSignup` so unit tests can
    create users through the production ``signup`` path. Tests of invite
    enforcement pass :class:`HmacInvitePolicy` explicitly.
    """
    storage = SqliteStorage(auth_db)
    return _build_auth_service(
        storage=storage,
        users_dir=users_dir,
        session_max_age=session_max_age,
        session_idle=session_idle,
        quota=MaxUsersQuota(max_users),
        invite_policy=invite_policy or OpenSignup(),
    )


#: Bcrypt cost factor for the test suite. 4 is the bcrypt minimum;
#: it produces ~0.8ms hashes vs. ~160ms at the production default
#: (12), cutting ~84% of auth-suite CPU. Production `BcryptHasher`
#: instances pass no `cost` and inherit the library default.
TEST_BCRYPT_COST = 4
TEST_USER_ID = UserId("testuser")


async def session_last_seen(
    sessions: SessionRepository, token: SessionToken
) -> datetime:
    session = await sessions.get(token)
    assert session is not None, f"no session for {token}"
    return session.last_seen_at


def _build_auth_service(
    *,
    storage: Storage,
    users_dir: Path,
    session_max_age: timedelta,
    session_idle: timedelta,
    quota: QuotaPolicy,
    invite_policy: InvitePolicy,
) -> AuthService:
    rules = ValidationRules.default()
    hasher = BcryptHasher(rules, cost=TEST_BCRYPT_COST)
    return AuthService(
        storage=storage,
        providers={
            CREDENTIALS_PROVIDER_NAME: CredentialsProvider(
                identities=storage.identities, hasher=hasher, rules=rules
            ),
        },
        hasher=hasher,
        quota=quota,
        invite_policy=invite_policy,
        session_config=SessionConfig(max_age=session_max_age, idle=session_idle),
        on_after_register=partial(materialize_user_dir, users_dir),
        on_after_delete=partial(cleanup_user_dir, users_dir),
    )


def auth_resources(app: FastAPI) -> AuthResources:
    auth = app_resources(app).auth
    assert auth is not None, "the app was not built in credentials mode"
    return auth
