from __future__ import annotations

from pathlib import Path

import pytest

from blunder_tutor.core.request_slots import read_slot
from tests.helpers.http import make_request


def test_returns_the_stored_value():
    request = make_request(state={"user_db_path": Path("/tmp/u.sqlite3")})
    assert read_slot(request.state, "user_db_path", Path) == Path("/tmp/u.sqlite3")


def test_absent_slot_is_none():
    assert read_slot(make_request().state, "user_db_path", Path) is None


def test_wrong_type_raises():
    request = make_request(state={"user_db_path": "/tmp/u.sqlite3"})
    with pytest.raises(TypeError, match="user_db_path holds str, not Path"):
        read_slot(request.state, "user_db_path", Path)
