from __future__ import annotations

from typing import TYPE_CHECKING

from blunder_tutor.auth.fastapi import SESSION_COOKIE_NAME

if TYPE_CHECKING:
    from sentry_sdk._types import KeyValueCollectionBehaviour
    from sentry_sdk.types import DataCollectionUserOptions, Hint

_FILTERED = "[Filtered]"

# Project-specific keys; `DENYLIST` adds the usual secret names.
PROJECT_DENYLIST: tuple[str, ...] = (
    "secret_key",
    "invite_code",
    "csrf_token",
    SESSION_COOKIE_NAME,
)

# sentry-sdk 3 dropped `EventScrubber`; its default names live on here.
DENYLIST = frozenset(
    (
        *PROJECT_DENYLIST,
        "password",
        "passwd",
        "pwd",
        "secret",
        "api_key",
        "apikey",
        "x_api_key",
        "auth",
        "authorization",
        "proxy_authorization",
        "credentials",
        "private_key",
        "privatekey",
        "token",
        "session",
        "sessionid",
        "cookie",
        "set_cookie",
        "csrf",
        "csrftoken",
        "x_csrftoken",
        "xsrf_token",
        "x_forwarded_for",
        "x_real_ip",
        "ip_address",
        "remote_addr",
    )
)

# Header, cookie and query names that identify a user (Sentry's 2.x-to-3.x guide).
_IDENTITY_TERMS = ("forwarded", "-ip", "remote-", "via", "-user")


def _is_sensitive(key: object, value: object) -> bool:
    if not isinstance(key, str):
        return False
    # An ASGI scope captured as a stack variable holds headers as (name, value) pairs
    # and the query string as bytes, so there are no key names to match inside.
    if key == "headers" and isinstance(value, list):
        return True
    if key == "query_string" and isinstance(value, str) and value.startswith("b"):
        return value[1:2] in {"'", '"'}
    return key.lower().replace("-", "_") in DENYLIST


def _scrub(node: object) -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            if _is_sensitive(key, value):
                node[key] = _FILTERED
            else:
                _scrub(value)
    elif isinstance(node, list):
        for element in node:
            _scrub(element)


def scrub[T](payload: T, _hint: Hint) -> T:
    """Redact denylisted keys at any depth. The SDK's own filter only checks the names
    of top-level variables, headers, cookies and query parameters."""
    _scrub(payload)
    return payload


def build_data_collection(*, send_default_pii: bool) -> DataCollectionUserOptions:
    """Every category sentry-sdk 3 collects by default is restricted here unless the
    operator opted in; SQL parameters are never collected."""
    terms = list(PROJECT_DENYLIST)
    if not send_default_pii:
        terms.extend(_IDENTITY_TERMS)
    denylist: KeyValueCollectionBehaviour = {"mode": "denylist", "terms": terms}
    options: DataCollectionUserOptions = {
        "user_info": send_default_pii,
        "cookies": denylist if send_default_pii else {"mode": "off"},
        "http_headers": {"request": denylist},
        "url_query_params": denylist,
        "database_query_data": False,
        "stack_frame_variables": {
            "mode": "denylist",
            "terms": list(PROJECT_DENYLIST),
        },
    }
    if not send_default_pii:
        options["http_bodies"] = []
    return options
