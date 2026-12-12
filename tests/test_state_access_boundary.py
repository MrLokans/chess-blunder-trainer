"""Starlette's `app.state` and `request.state` are untyped bags, and `request.app` is
`Any`, so ty cannot catch a raw access. Each slot has an owner module with a typed
setter and getter; everything else goes through those. If this trips, read the value
through its owner's accessor, or add a slot to an owner in this list."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
_SCANNED = ("blunder_tutor", "tests", "scripts", "main.py")
# Names a Starlette app or connection goes by in this codebase. Matching on the base
# keeps unrelated `.state` attributes, such as an SRS card's, out of scope.
_CONNECTION_NAMES = frozenset(("app", "request", "websocket", "conn", "connection"))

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
        # Exercises `read_slot` itself, which takes a raw `State`.
        "tests/test_request_slots.py",
    )
)


def _is_connection(node: ast.expr) -> bool:
    if isinstance(node, ast.Name):
        return node.id in _CONNECTION_NAMES
    if isinstance(node, ast.Attribute):
        return node.attr == "app"
    return False


def _is_state_getattr(node: ast.Call) -> bool:
    if not (isinstance(node.func, ast.Name) and node.func.id == "getattr"):
        return False
    name_arg = node.args[1] if len(node.args) > 1 else None
    return isinstance(name_arg, ast.Constant) and name_arg.value == "state"


def raw_state_lines(source: str) -> list[int]:
    lines = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Attribute) and node.attr == "state":
            if _is_connection(node.value):
                lines.append(node.lineno)
        elif isinstance(node, ast.Call) and _is_state_getattr(node):
            lines.append(node.lineno)
    return lines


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
        for lineno in raw_state_lines(path.read_text())
    )
    assert not offenders, offenders


@pytest.mark.parametrize(
    "source",
    [
        "cache = request.app.state.cache",
        "ctx = request.state.user_ctx",
        'getattr(request.app.state, "i18n", None)',
        "conn.state.locale_context = context",
        "state = request.app.state\nstate.cache.set(1)",
        'setattr(app.state, "x", 1)',
        "vars(websocket.app.state)",
        'getattr(request, "state").x',
        'getattr(\n    request.app.state,\n    "i18n",\n)',
    ],
)
def test_catches_raw_access(source: str):
    assert raw_state_lines(source)


@pytest.mark.parametrize(
    "source",
    [
        "app_res = resources(request)",
        "card.state.value",
        "# request.app.state.cache in a comment",
        '"""request.state.user_ctx in a docstring"""',
    ],
)
def test_ignores_other_code(source: str):
    assert not raw_state_lines(source)
