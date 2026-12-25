from __future__ import annotations

import os

from fastapi import FastAPI

from blunder_tutor.web.app_lifecycle import create_app
from blunder_tutor.web.config import config_factory


def create_app_factory() -> FastAPI:
    """Factory function for uvicorn --factory mode."""
    return create_app(config_factory(None, os.environ))
