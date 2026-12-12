from __future__ import annotations

from http import HTTPStatus

import httpx2

from tests.auth.conftest import signup_via_http


async def test_authenticated_json_is_not_stored(
    client_credentials_mode: httpx2.AsyncClient, invite_code: str
):
    # The headers layer is outermost, so it must still see the user context that the
    # inner auth layer stores.
    signup = await signup_via_http(client_credentials_mode, invite_code)
    assert signup.status_code == HTTPStatus.OK, signup.text

    response = await client_credentials_mode.get("/api/settings")

    assert response.status_code == HTTPStatus.OK
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-frame-options"] == "DENY"
