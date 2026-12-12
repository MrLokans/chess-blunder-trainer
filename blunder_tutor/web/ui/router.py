from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from blunder_tutor.features import FEATURE_GROUPS, FEATURE_LABELS
from blunder_tutor.web.resources import resources
from blunder_tutor.web.template_context import (
    LOCALE_DISPLAY_NAMES,
    get_locale_context,
)

ui_router = APIRouter()


def _page(
    request: Request, template: str, title: str | None = None, **extra
) -> HTMLResponse:
    context: dict[str, object] = dict(extra)
    if title is not None:
        context["title"] = title
    return resources(request).templates.TemplateResponse(request, template, context)


@ui_router.get("/", response_class=HTMLResponse)
async def home(request: Request) -> HTMLResponse:
    return _page(request, "trainer.html", "Blunder Trainer")


@ui_router.get("/dashboard", response_class=HTMLResponse)
async def dashboard(request: Request) -> HTMLResponse:
    return _page(request, "dashboard.html", "Dashboard")


@ui_router.get("/management", response_class=HTMLResponse)
async def management(request: Request) -> HTMLResponse:
    return _page(request, "management.html", "Management")


@ui_router.get("/settings", response_class=HTMLResponse)
async def settings(request: Request) -> HTMLResponse:
    feature_groups_tuples = [
        (group_label, [(f.value, FEATURE_LABELS[f]) for f in group_features])
        for group_label, group_features in FEATURE_GROUPS
    ]

    locale_context = get_locale_context(request)
    features = locale_context.features
    feature_groups_data = [
        {
            "label": group_label,
            "features": [
                {
                    "id": fid,
                    "label": label_key,
                    "enabled": features.get(fid, True),
                }
                for fid, label_key in group_features
            ],
        }
        for group_label, group_features in feature_groups_tuples
    ]

    i18n = resources(request).i18n
    available_locales_data = [
        {"code": code, "name": LOCALE_DISPLAY_NAMES.get(code, code)}
        for code in i18n.available_locales()
    ]

    current_locale = locale_context.locale

    return _page(
        request,
        "settings.html",
        feature_groups_data=feature_groups_data,
        available_locales_data=available_locales_data,
        current_locale=current_locale,
    )


@ui_router.get("/traps", response_class=HTMLResponse)
async def traps_page(request: Request) -> HTMLResponse:
    return _page(request, "traps.html", "Traps & Attacks")


@ui_router.get("/import", response_class=HTMLResponse)
async def import_page(request: Request) -> HTMLResponse:
    return _page(request, "import.html", "Import PGN")


@ui_router.get("/game/{game_id}", response_class=HTMLResponse)
async def game_review_page(request: Request, game_id: str) -> HTMLResponse:
    return _page(request, "game_review.html", "Game Review", game_id=game_id)


@ui_router.get("/starred", response_class=HTMLResponse)
async def starred_page(request: Request) -> HTMLResponse:
    return _page(request, "starred.html", "Starred Puzzles")


@ui_router.get("/profiles", response_class=HTMLResponse)
async def profiles_page(request: Request) -> HTMLResponse:
    return _page(request, "profiles.html", "Profiles")
