from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from blunder_tutor.core.request_slots import read_slot
from blunder_tutor.repositories.settings import SettingsRepository
from blunder_tutor.web.request_helpers import _cache_key, get_user_db_path
from blunder_tutor.web.resources import resources

if TYPE_CHECKING:
    from fastapi import Request


@dataclass(frozen=True, slots=True)
class SettingsSnapshot:
    """A field is None when the DB was unavailable (pre-auth, initializing); callers use
    defaults."""

    setup_completed: bool | None
    locale: str | None
    features: dict[str, bool] | None


_EMPTY = SettingsSnapshot(setup_completed=None, locale=None, features=None)


def _store(request: Request, snapshot: SettingsSnapshot) -> None:
    request.state.settings_snapshot = snapshot


async def get_settings_snapshot(request: Request) -> SettingsSnapshot:
    cached = read_slot(request.state, "settings_snapshot", SettingsSnapshot)
    if cached is not None:
        return cached

    db_path = get_user_db_path(request)
    if db_path is None:
        _store(request, _EMPTY)
        return _EMPTY

    try:
        async with SettingsRepository(db_path=db_path) as repo:
            setup_completed = await repo.is_setup_completed()
            locale = await repo.read_setting("locale")
            features = await repo.read_feature_flags()
    except Exception:
        _store(request, _EMPTY)
        return _EMPTY

    snapshot = SettingsSnapshot(
        setup_completed=setup_completed,
        locale=locale,
        features=features,
    )
    _store(request, snapshot)

    app_res = resources(request)
    key = _cache_key(request)
    app_res.setup_completed_cache.set(key, setup_completed)
    if locale:
        app_res.locale_cache.set(key, locale)
    app_res.features_cache.set(key, features)
    return snapshot
