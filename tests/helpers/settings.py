from __future__ import annotations

from pathlib import Path

from blunder_tutor.repositories.settings import SettingsRepository


async def write_settings(db_path: Path, **settings: str) -> None:
    async with SettingsRepository(db_path=db_path) as repo:
        for key, value in settings.items():
            await repo.write_setting(key, value)
