from __future__ import annotations

from collections.abc import Mapping

from starlette.requests import Request


def make_request(
    *,
    headers: Mapping[str, str] | None = None,
    state: Mapping[str, object] | None = None,
) -> Request:
    raw_headers = [
        (name.lower().encode("latin-1"), value.encode("latin-1"))
        for name, value in (headers or {}).items()
    ]
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/",
            "headers": raw_headers,
            "state": dict(state or {}),
        }
    )
