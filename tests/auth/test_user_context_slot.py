from __future__ import annotations

import pytest

from blunder_tutor.auth import UserContext, UserId, Username
from blunder_tutor.auth.fastapi import get_optional_user_context, set_user_context
from tests.helpers.http import make_request


def test_round_trips_the_context():
    request = make_request()
    ctx = UserContext(
        user_id=UserId("u1"), username=Username("alice"), session_token=None
    )
    set_user_context(request, ctx)
    assert get_optional_user_context(request) is ctx


def test_absent_slot_is_none():
    assert get_optional_user_context(make_request()) is None


def test_foreign_value_in_slot_raises():
    request = make_request(state={"user_ctx": "not-a-context"})
    with pytest.raises(TypeError):
        get_optional_user_context(request)
