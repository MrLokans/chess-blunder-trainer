from __future__ import annotations

from http import HTTPStatus

import httpx2
from fastapi import FastAPI

from blunder_tutor.auth import SessionToken
from blunder_tutor.repositories.settings import SettingsRepository
from blunder_tutor.web.resources import app_resources
from tests.auth.conftest import DEFAULT_USERNAME
from tests.auth.conftest import signup_via_http as _signup
from tests.helpers.auth import auth_resources


class TestLoginPage:
    async def test_renders_login_form_when_logged_out(
        self, client_credentials_mode: httpx2.AsyncClient
    ):
        r = await client_credentials_mode.get("/login")
        assert r.status_code == HTTPStatus.OK
        assert "auth-root" in r.text
        assert "src/auth/login.tsx" in r.text

    async def test_redirects_to_home_when_already_authenticated(
        self,
        client_credentials_mode: httpx2.AsyncClient,
        invite_code: str,
    ):
        await _signup(client_credentials_mode, invite_code)
        r = await client_credentials_mode.get("/login", follow_redirects=False)
        assert r.status_code == HTTPStatus.FOUND
        assert r.headers["location"] == "/"


class TestSignupPage:
    async def test_redirects_to_setup_when_no_users_exist(
        self, client_credentials_mode: httpx2.AsyncClient
    ):
        r = await client_credentials_mode.get("/signup", follow_redirects=False)
        assert r.status_code == HTTPStatus.FOUND
        assert r.headers["location"] == "/setup"

    async def test_renders_instance_full_page_when_cap_reached(
        self,
        client_credentials_mode: httpx2.AsyncClient,
        invite_code: str,
    ):
        # MAX_USERS=1 in the fixture — signing up once fills the instance.
        await _signup(client_credentials_mode, invite_code)
        client_credentials_mode.cookies.clear()

        r = await client_credentials_mode.get("/signup", follow_redirects=False)
        assert r.status_code == HTTPStatus.FORBIDDEN
        # Renders the signup_full template, not a JSON error page. The
        # user-cap message is the load-bearing copy.
        assert "text/html" in r.headers["content-type"]
        assert "auth-card" in r.text

    async def test_redirects_to_home_when_already_authenticated(
        self,
        client_credentials_mode: httpx2.AsyncClient,
        invite_code: str,
    ):
        await _signup(client_credentials_mode, invite_code)
        r = await client_credentials_mode.get("/signup", follow_redirects=False)
        assert r.status_code == HTTPStatus.FOUND
        assert r.headers["location"] == "/"


class TestSetupPage:
    async def test_renders_first_setup_when_no_users_exist(
        self, client_credentials_mode: httpx2.AsyncClient
    ):
        r = await client_credentials_mode.get("/setup")
        assert r.status_code == HTTPStatus.OK
        assert "auth-root" in r.text
        assert "src/auth/first-setup.tsx" in r.text

    async def test_redirects_to_login_when_users_exist_but_unauthenticated(
        self,
        client_credentials_mode: httpx2.AsyncClient,
        invite_code: str,
    ):
        await _signup(client_credentials_mode, invite_code)
        client_credentials_mode.cookies.clear()

        r = await client_credentials_mode.get("/setup", follow_redirects=False)
        assert r.status_code == HTTPStatus.FOUND
        assert r.headers["location"] == "/login"


class TestAuthLayoutBodyClass:
    """The `auth-layout` body class scopes the flex-center layout away from
    non-auth pages — an unscoped `body { display: flex; ... }` rule used to
    lay the demo banner and the auth card out side-by-side."""

    async def test_login_page_body_has_auth_layout_class(
        self, client_credentials_mode: httpx2.AsyncClient
    ):
        r = await client_credentials_mode.get("/login")
        assert r.status_code == HTTPStatus.OK
        assert 'class="auth-layout"' in r.text

    async def test_setup_page_body_has_auth_layout_class(
        self, client_credentials_mode: httpx2.AsyncClient
    ):
        r = await client_credentials_mode.get("/setup")
        assert r.status_code == HTTPStatus.OK
        assert 'class="auth-layout"' in r.text

    async def test_signup_full_page_body_has_auth_layout_class(
        self,
        client_credentials_mode: httpx2.AsyncClient,
        invite_code: str,
    ):
        await _signup(client_credentials_mode, invite_code)
        client_credentials_mode.cookies.clear()

        r = await client_credentials_mode.get("/signup", follow_redirects=False)
        assert r.status_code == HTTPStatus.FORBIDDEN
        assert 'class="auth-layout"' in r.text


class TestLogoutUi:
    async def test_post_logout_deletes_session_and_redirects_to_login(
        self,
        credentials_app: FastAPI,
        client_credentials_mode: httpx2.AsyncClient,
        invite_code: str,
    ):
        await _signup(client_credentials_mode, invite_code)
        token = SessionToken(client_credentials_mode.cookies["session_token"])
        sessions = auth_resources(credentials_app).storage.sessions
        assert await sessions.get(token) is not None

        r = await client_credentials_mode.post("/logout", follow_redirects=False)
        assert r.status_code == HTTPStatus.SEE_OTHER
        assert r.headers["location"] == "/login"

        # Dropping the cookie alone would leave a copied token usable.
        assert await sessions.get(token) is None

    async def test_post_logout_is_idempotent_without_session(
        self, client_credentials_mode: httpx2.AsyncClient
    ):
        r = await client_credentials_mode.post("/logout", follow_redirects=False)
        assert r.status_code == HTTPStatus.SEE_OTHER
        assert r.headers["location"] == "/login"


class TestNavUser:
    async def test_nav_shows_the_signed_in_username(
        self,
        credentials_app: FastAPI,
        client_credentials_mode: httpx2.AsyncClient,
        invite_code: str,
    ):
        r = await _signup(client_credentials_mode, invite_code)
        user_db = app_resources(credentials_app).db_path_resolver(r.json()["id"])
        async with SettingsRepository(db_path=user_db) as settings:
            await settings.mark_setup_completed()

        r = await client_credentials_mode.get("/settings", follow_redirects=False)

        assert r.status_code == HTTPStatus.OK
        assert f'<span class="nav-user" title="{DEFAULT_USERNAME}">' in r.text
