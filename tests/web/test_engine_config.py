from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from blunder_tutor.constants import DEFAULT_ENGINE_CONCURRENCY, DEFAULT_ENGINE_HASH_MB
from blunder_tutor.web.app_lifecycle import build_resources
from blunder_tutor.web.config import EngineConfig, config_factory
from tests.helpers.engine import make_pool_engine


def _base_env(**extra: str) -> dict[str, str]:
    return {"STOCKFISH_BINARY": "/fake/stockfish", **extra}


class TestEngineConfigParsing:
    def test_unset_leaves_pool_settings_none(self):
        config = config_factory(None, _base_env())
        assert config.engine.pool_size is None
        assert config.engine.hash_mb is None
        assert config.engine.threads is None

    def test_parses_valid_values(self):
        config = config_factory(
            None,
            _base_env(
                ENGINE_POOL_SIZE="1",
                ENGINE_HASH_MB="32",
                ENGINE_THREADS="2",
            ),
        )
        assert config.engine.pool_size == 1
        assert config.engine.hash_mb == 32
        assert config.engine.threads == 2

    def test_parses_values_with_surrounding_whitespace(self):
        config = config_factory(
            None,
            _base_env(
                ENGINE_POOL_SIZE=" 2 ",
                ENGINE_HASH_MB=" 64 ",
                ENGINE_THREADS=" 1 ",
            ),
        )
        assert config.engine.pool_size == 2
        assert config.engine.hash_mb == 64
        assert config.engine.threads == 1

    @pytest.mark.parametrize(
        "key",
        ["ENGINE_POOL_SIZE", "ENGINE_HASH_MB", "ENGINE_THREADS"],
    )
    @pytest.mark.parametrize("raw", ["0", "-1", "abc", "1.5", "", "   "])
    def test_rejects_invalid_values(self, key: str, raw: str):
        with pytest.raises(ValueError, match=key):
            config_factory(None, _base_env(**{key: raw}))


class TestEngineConfigDirectInstantiation:
    @pytest.mark.parametrize(
        ("field", "expected_var"),
        [
            ("pool_size", "ENGINE_POOL_SIZE"),
            ("hash_mb", "ENGINE_HASH_MB"),
            ("threads", "ENGINE_THREADS"),
        ],
    )
    @pytest.mark.parametrize("value", [0, -4])
    def test_rejects_non_positive_values(
        self, field: str, expected_var: str, value: int
    ):
        with pytest.raises(ValueError, match=expected_var):
            EngineConfig(**{field: value})

    def test_accepts_positive_values(self):
        engine_config = EngineConfig(pool_size=2, hash_mb=64, threads=1)
        assert engine_config.pool_size == 2
        assert engine_config.hash_mb == 64
        assert engine_config.threads == 1


class TestEngineConfigWiring:
    @pytest.fixture
    def mock_popen_uci(self):
        with patch("blunder_tutor.analysis.engine_pool.chess.engine.popen_uci") as mock:
            engines = []

            async def create_engine(path: str):
                engine = make_pool_engine()
                engines.append(engine)
                return (MagicMock(), engine)

            mock.side_effect = create_engine
            yield mock, engines

    async def test_build_resources_forwards_all_engine_settings(self, mock_popen_uci):
        mock, engines = mock_popen_uci
        config = config_factory(
            None,
            _base_env(
                ENGINE_POOL_SIZE="1",
                ENGINE_HASH_MB="32",
                ENGINE_THREADS="2",
            ),
        )
        resources = build_resources(config)
        await resources.work_coordinator.start()
        try:
            assert mock.call_count == 1
            assert len(engines) == 1
            engines[0].configure.assert_called_once_with({"Threads": 2, "Hash": 32})
        finally:
            await resources.work_coordinator.shutdown()

    async def test_build_resources_preserves_defaults_when_unset(
        self, mock_popen_uci, monkeypatch: pytest.MonkeyPatch
    ):
        mock, engines = mock_popen_uci
        monkeypatch.setattr(
            "blunder_tutor.analysis.engine_pool.os.cpu_count", lambda: 8
        )
        config = config_factory(None, _base_env())
        resources = build_resources(config)
        await resources.work_coordinator.start()
        try:
            assert mock.call_count == DEFAULT_ENGINE_CONCURRENCY
            for engine in engines:
                engine.configure.assert_called_once_with(
                    {"Threads": 2, "Hash": DEFAULT_ENGINE_HASH_MB}
                )
        finally:
            await resources.work_coordinator.shutdown()

    async def test_build_resources_partial_override_keeps_derived_threads(
        self, mock_popen_uci, monkeypatch: pytest.MonkeyPatch
    ):
        mock, engines = mock_popen_uci
        monkeypatch.setattr(
            "blunder_tutor.analysis.engine_pool.os.cpu_count", lambda: 4
        )
        config = config_factory(
            None,
            _base_env(ENGINE_POOL_SIZE="1", ENGINE_HASH_MB="32"),
        )
        resources = build_resources(config)
        await resources.work_coordinator.start()
        try:
            assert mock.call_count == 1
            engines[0].configure.assert_called_once_with({"Threads": 4, "Hash": 32})
        finally:
            await resources.work_coordinator.shutdown()
