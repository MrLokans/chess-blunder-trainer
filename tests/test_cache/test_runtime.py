from __future__ import annotations

from fastapi import Request

from blunder_tutor.cache.runtime import get_cache_runtime
from blunder_tutor.web.app_lifecycle import build_app
from blunder_tutor.web.config import AppConfig
from blunder_tutor.web.resources import app_resources


def test_cached_routes_and_invalidation_share_one_backend(test_config: AppConfig):
    app = build_app(test_config)
    request = Request({"type": "http", "headers": [], "app": app})
    assert get_cache_runtime(request) is app_resources(app).cache
