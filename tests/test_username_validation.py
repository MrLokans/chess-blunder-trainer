from __future__ import annotations

from http import HTTPStatus

import httpx2
import pytest

from blunder_tutor.fetchers import ExistenceCheck
from blunder_tutor.fetchers.resilience import RetryableHTTPError
from blunder_tutor.fetchers.validation import check_username_existence

USER_URLS = [
    ("lichess", "https://lichess.org/api/user/MagnusCarlsen"),
    ("chesscom", "https://api.chess.com/pub/player/magnuscarlsen"),
]


def _answer(
    monkeypatch: pytest.MonkeyPatch, platform: str, status: HTTPStatus
) -> list[str]:
    urls: list[str] = []

    # Stands in for `fetch_with_retry` so 429 and 5xx answers skip its real backoff.
    async def fake_fetch(_client: httpx2.AsyncClient, url: str) -> httpx2.Response:
        urls.append(url)
        response = httpx2.Response(status, request=httpx2.Request("GET", url))
        if status in {
            HTTPStatus.TOO_MANY_REQUESTS,
            HTTPStatus.INTERNAL_SERVER_ERROR,
        }:
            raise RetryableHTTPError(response)
        return response.raise_for_status()

    monkeypatch.setattr(
        f"blunder_tutor.fetchers.{platform}.fetch_with_retry", fake_fetch
    )
    return urls


@pytest.mark.parametrize(("platform", "url"), USER_URLS)
@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (HTTPStatus.OK, ExistenceCheck(exists=True, rate_limited=False)),
        (HTTPStatus.NOT_FOUND, ExistenceCheck(exists=False, rate_limited=False)),
        (HTTPStatus.TOO_MANY_REQUESTS, ExistenceCheck(exists=False, rate_limited=True)),
    ],
)
async def test_status_decides_existence(
    monkeypatch: pytest.MonkeyPatch,
    platform: str,
    url: str,
    status: HTTPStatus,
    expected: ExistenceCheck,
):
    urls = _answer(monkeypatch, platform, status)

    assert await check_username_existence(platform, "MagnusCarlsen") == expected
    assert urls == [url]


@pytest.mark.parametrize("platform", ["lichess", "chesscom"])
@pytest.mark.parametrize(
    ("status", "error"),
    [
        (HTTPStatus.INTERNAL_SERVER_ERROR, RetryableHTTPError),
        (HTTPStatus.FORBIDDEN, httpx2.HTTPStatusError),
    ],
)
async def test_other_failures_are_not_reported_as_missing_user(
    monkeypatch: pytest.MonkeyPatch,
    platform: str,
    status: HTTPStatus,
    error: type[Exception],
):
    _answer(monkeypatch, platform, status)

    with pytest.raises(error):
        await check_username_existence(platform, "MagnusCarlsen")


async def test_unknown_platform_does_not_exist():
    assert await check_username_existence("unknown_platform", "test") == (
        ExistenceCheck(exists=False, rate_limited=False)
    )
