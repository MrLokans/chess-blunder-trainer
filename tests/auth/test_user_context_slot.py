from __future__ import annotations

import pytest

from blunder_tutor.auth.fastapi import get_optional_user_context
from tests.helpers.http import make_request


def test_foreign_value_in_slot_raises():
    request = make_request(state={"user_ctx": "not-a-context"})
    with pytest.raises(TypeError):
        get_optional_user_context(request)
