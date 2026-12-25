from __future__ import annotations

from blunder_tutor.fetchers import ExistenceCheck, chesscom, lichess

_EXISTENCE_CHECKERS = {  # noqa: WPS407
    "lichess": lichess.check_username_existence,
    "chesscom": chesscom.check_username_existence,
}


async def check_username_existence(platform: str, username: str) -> ExistenceCheck:
    """Reports rate limits via `ExistenceCheck.rate_limited`."""
    checker = _EXISTENCE_CHECKERS.get(platform)
    if checker is None:
        return ExistenceCheck(exists=False, rate_limited=False)
    return await checker(username)
