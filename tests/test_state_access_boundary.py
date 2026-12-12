"""Starlette's `app.state` and `request.state` are untyped bags, and `request.app` is
`Any`, so ty cannot catch a raw access. Each slot has an owner module with a typed
setter and getter; everything else goes through those. If this trips, read the value
through its owner's accessor, or add a slot to an owner in this list."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
_SCANNED = ("blunder_tutor", "tests", "scripts", "main.py")
_RAW_ACCESS = re.compile(r"\.state\.[A-Za-z_]|getattr\([^)]*\.state\b|\.state\[")

_OWNERS = frozenset(
    (
        "blunder_tutor/core/request_slots.py",
        "blunder_tutor/auth/fastapi/dependencies.py",
        "blunder_tutor/cache/runtime.py",
        "blunder_tutor/cache/scope.py",
        "blunder_tutor/web/request_helpers.py",
        "blunder_tutor/web/resources.py",
        "blunder_tutor/web/settings_snapshot.py",
        "blunder_tutor/web/template_context.py",
        # Its own samples of what the pattern must catch.
        "tests/test_state_access_boundary.py",
    )
)


def _python_files():
    for entry in _SCANNED:
        path = _ROOT / entry
        if path.is_file():
            yield path
        else:
            yield from path.rglob("*.py")


def test_state_is_only_touched_by_its_owners():
    offenders = sorted(
        f"{rel}:{lineno}"
        for path in _python_files()
        if (rel := path.relative_to(_ROOT).as_posix()) not in _OWNERS
        for lineno, line in enumerate(path.read_text().splitlines(), start=1)
        if _RAW_ACCESS.search(line)
    )
    assert offenders == [], offenders


@pytest.mark.parametrize(
    "line",
    [
        "cache = request.app.state.cache",
        "ctx = request.state.user_ctx",
        'getattr(request.app.state, "i18n", None)',
        "conn.state.locale_context = context",
        'websocket.state["x"]',
    ],
)
def test_pattern_catches_raw_access(line: str):
    assert _RAW_ACCESS.search(line)


@pytest.mark.parametrize(
    "line", ["app_res = resources(request)", "app_state = build()", "the app's state"]
)
def test_pattern_ignores_other_text(line: str):
    assert not _RAW_ACCESS.search(line)
