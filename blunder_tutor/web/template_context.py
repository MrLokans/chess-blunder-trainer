from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from fastapi import Request
from starlette.requests import HTTPConnection

from blunder_tutor.auth.fastapi import get_optional_user_context
from blunder_tutor.core.request_slots import read_slot

LOCALE_DISPLAY_NAMES = frozendict(
    {
        "en": "English",
        "ru": "Русский",
        "uk": "Українська",
        "de": "Deutsch",
        "fr": "Français",
        "es": "Español",
        "pl": "Polski",
        "be": "Беларуская",
        "zh": "中文",
    }
)


def _default_t(key: str, **_: Any) -> str:
    return key


@dataclass(frozen=True, slots=True)
class LocaleContext:
    """What `LocaleMiddleware` resolved for this request."""

    locale: str
    t: Callable[..., str]
    translations_json: str
    features: Mapping[str, bool]
    features_json: str


# For requests `LocaleMiddleware` did not reach (bare test apps, error pages).
DEFAULT_LOCALE_CONTEXT = LocaleContext(
    locale="en",
    t=_default_t,
    translations_json="{}",
    features={},
    features_json="{}",
)


def set_locale_context(conn: HTTPConnection, context: LocaleContext) -> None:
    conn.state.locale_context = context


def get_locale_context(conn: HTTPConnection) -> LocaleContext:
    found = read_slot(conn.state, "locale_context", LocaleContext)
    return found if found is not None else DEFAULT_LOCALE_CONTEXT


def i18n_context(request: Request) -> dict[str, Any]:
    """Context processor pulling the per-request locale context. Writing it to shared
    `templates.env.globals` raced under concurrent requests and rendered one user's map
    for another."""
    context = get_locale_context(request)
    features = context.features
    # `features.get` returns None, which renders as "None" in templates; `bool` makes
    # absence and False identical.
    return {
        "t": context.t,
        "locale": context.locale,
        "translations_json": context.translations_json,
        "features": features,
        "has_feature": lambda key: bool(features.get(key, False)),
        "features_json": context.features_json,
        "locale_display_names": LOCALE_DISPLAY_NAMES,
    }


def user_context(request: Request) -> dict[str, Any]:
    return {"user_ctx": get_optional_user_context(request)}
