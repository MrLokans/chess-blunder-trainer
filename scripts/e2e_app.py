"""App for the demo E2E suite: every username exists, so no test depends on Lichess."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, patch

from blunder_tutor.fetchers import ExistenceCheck
from blunder_tutor.web.app import create_app_factory as create_real_app

if TYPE_CHECKING:
    from fastapi import FastAPI


def create_app_factory() -> FastAPI:
    patch(
        "blunder_tutor.web.api._profile_helpers.check_username_existence",
        AsyncMock(return_value=ExistenceCheck(exists=True, rate_limited=False)),
    ).start()
    return create_real_app()
