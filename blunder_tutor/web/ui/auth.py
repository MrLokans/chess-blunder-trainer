from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse

from blunder_tutor.auth import AuthService
from blunder_tutor.auth.fastapi import clear_session_cookie, get_optional_user_context
from blunder_tutor.repositories.settings import SettingsRepository
from blunder_tutor.web.dependencies import get_db_path
from blunder_tutor.web.resources import resources

auth_ui_router = APIRouter()


def _service(request: Request) -> AuthService | None:
    auth = resources(request).auth
    return auth.service if auth is not None else None


def _is_authenticated(request: Request) -> bool:
    ctx = get_optional_user_context(request)
    return ctx is not None and ctx.is_authenticated


@auth_ui_router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    service = _service(request)
    if service is None:
        return RedirectResponse(url="/", status_code=status.HTTP_302_FOUND)
    if _is_authenticated(request):
        return RedirectResponse(url="/", status_code=status.HTTP_302_FOUND)
    templates = resources(request).templates
    return templates.TemplateResponse(request, "login.html", {})


@auth_ui_router.get("/signup", response_class=HTMLResponse)
async def signup_page(request: Request):
    service = _service(request)
    if service is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    if _is_authenticated(request):
        return RedirectResponse(url="/", status_code=status.HTTP_302_FOUND)
    count = await service.user_count()
    if count == 0:
        # First user must come through the invite-gated /setup flow.
        return RedirectResponse(url="/setup", status_code=status.HTTP_302_FOUND)
    templates = resources(request).templates
    config = resources(request).config
    if count >= config.auth.max_users:
        return templates.TemplateResponse(
            request, "signup_full.html", {}, status_code=status.HTTP_403_FORBIDDEN
        )
    return templates.TemplateResponse(request, "signup.html", {})


@auth_ui_router.get("/setup", response_class=HTMLResponse)
async def setup_page(request: Request):
    service = _service(request)
    ctx = get_optional_user_context(request)
    templates = resources(request).templates

    if service is not None:
        count = await service.user_count()
        if count == 0:
            return templates.TemplateResponse(request, "first_setup.html", {})
        if ctx is None or not ctx.is_authenticated:
            return RedirectResponse(url="/login", status_code=status.HTTP_302_FOUND)

    async with SettingsRepository(db_path=get_db_path(request)) as settings_repo:
        if await settings_repo.is_setup_completed():
            return RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)

    return templates.TemplateResponse(request, "setup.html", {})


@auth_ui_router.post("/logout")
async def logout_ui(request: Request):
    service = _service(request)
    ctx = get_optional_user_context(request)
    if service is not None and ctx is not None and ctx.is_authenticated:
        # ctx.session_token is non-None by ctx.is_authenticated; narrow for mypy.
        assert ctx.session_token is not None
        await service.revoke_session(ctx.session_token)

    target = "/login" if service is not None else "/"
    response = RedirectResponse(url=target, status_code=status.HTTP_303_SEE_OTHER)
    clear_session_cookie(response)
    return response
