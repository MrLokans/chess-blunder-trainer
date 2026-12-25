from __future__ import annotations

from pathlib import Path

from blunder_tutor.repositories.settings import SettingsRepository


async def write_settings(db_path: Path, **settings: str) -> None:
    async with SettingsRepository(db_path=db_path) as repo:
        for key, value in settings.items():
            await repo.write_setting(key, value)


async def read_feature_flags(db_path: Path) -> dict[str, bool]:
    async with SettingsRepository(db_path=db_path) as repo:
        return await repo.read_feature_flags()
