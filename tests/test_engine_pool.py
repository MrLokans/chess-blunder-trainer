from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import MagicMock, patch

import chess
import chess.engine
import pytest

from blunder_tutor.analysis import engine_pool
from blunder_tutor.analysis.engine_pool import EnginePool, WorkCoordinator
from tests.helpers.engine import make_pool_engine

# Speaks the UCI handshake but never answers `go`: a real hung engine process.
FAKE_STOCKFISH = Path(__file__).parents[1] / "e2e" / "fake-stockfish.sh"


@pytest.fixture
def mock_popen_uci():
    with patch("blunder_tutor.analysis.engine_pool.chess.engine.popen_uci") as mock:
        engines = []

        async def create_engine(path):
            engine = make_pool_engine()
            engines.append(engine)
            return (MagicMock(), engine)

        mock.side_effect = create_engine
        yield mock, engines


class TestEnginePool:
    async def test_start_spawns_correct_number(self, mock_popen_uci):
        mock, engines = mock_popen_uci
        pool = EnginePool("/fake/stockfish", 3)
        await pool.start()

        assert mock.call_count == 3
        assert len(engines) == 3

        await pool.shutdown()

    async def test_start_configures_threads_and_hash(self, mock_popen_uci):
        _, engines = mock_popen_uci
        pool = EnginePool("/fake/stockfish", 2, threads_per_engine=4, hash_mb=256)
        await pool.start()

        for engine in engines:
            engine.configure.assert_called_once_with({"Threads": 4, "Hash": 256})

        await pool.shutdown()

    async def test_submit_distributes_across_workers(self, mock_popen_uci):
        _, engines = mock_popen_uci
        pool = EnginePool("/fake/stockfish", 2)
        await pool.start()

        seen_engines: list[object] = []
        lock = asyncio.Lock()

        async def work(engine):
            async with lock:
                seen_engines.append(engine)
            await asyncio.sleep(0)

        for _ in range(4):
            pool.submit(work)

        await pool.drain()
        await pool.shutdown()

        assert len(seen_engines) == 4
        assert set(seen_engines) == set(engines)

    async def test_submit_returns_future_with_result(self, mock_popen_uci):
        pool = EnginePool("/fake/stockfish", 1)
        await pool.start()

        async def work(engine):
            return 42

        future = pool.submit(work)
        await pool.drain()

        assert future.result() == 42
        await pool.shutdown()

    async def test_submit_returns_future_with_exception(self, mock_popen_uci):
        pool = EnginePool("/fake/stockfish", 1)
        await pool.start()

        async def work(engine):
            raise ValueError("boom")

        future = pool.submit(work)
        await pool.drain()

        with pytest.raises(ValueError, match="boom"):
            future.result()
        await pool.shutdown()

    async def test_dead_engine_replaced_during_work(self, mock_popen_uci):
        mock, engines = mock_popen_uci
        pool = EnginePool("/fake/stockfish", 1)
        await pool.start()
        assert mock.call_count == 1

        engines[0].returncode.set_result(0)

        used_engines: list[object] = []

        async def work(engine):
            used_engines.append(engine)

        pool.submit(work)
        await pool.drain()

        assert mock.call_count == 2
        assert used_engines[0] is engines[1]
        await pool.shutdown()

    async def test_shutdown_quits_and_closes_all_alive(self, mock_popen_uci):
        _, engines = mock_popen_uci
        pool = EnginePool("/fake/stockfish", 3)
        await pool.start()
        await pool.shutdown()

        for engine in engines:
            engine.quit.assert_called_once()
            engine.transport.close.assert_called_once()

    async def test_shutdown_skips_dead_engines(self, mock_popen_uci):
        _, engines = mock_popen_uci
        pool = EnginePool("/fake/stockfish", 2)
        await pool.start()

        engines[0].returncode.set_result(0)
        await pool.shutdown()

        engines[0].quit.assert_not_called()
        engines[1].quit.assert_called_once()

    async def test_shutdown_tolerates_quit_errors(self, mock_popen_uci):
        _, engines = mock_popen_uci
        pool = EnginePool("/fake/stockfish", 2)
        await pool.start()

        engines[0].quit.side_effect = Exception("process already dead")
        await pool.shutdown()

        engines[0].transport.close.assert_called_once()
        engines[1].quit.assert_called_once()

    async def test_shutdown_kills_engine_that_ignores_quit(
        self, mock_popen_uci, monkeypatch: pytest.MonkeyPatch
    ):
        _, engines = mock_popen_uci
        monkeypatch.setattr(engine_pool, "_QUIT_TIMEOUT_S", 0.05)
        pool = EnginePool("/fake/stockfish", 1)
        await pool.start()

        async def never_exits():
            await asyncio.sleep(999)

        engines[0].quit.side_effect = never_exits
        async with asyncio.timeout(1):
            await pool.shutdown()

        engines[0].transport.close.assert_called_once()

    async def test_sequential_jobs_reuse_engine(self, mock_popen_uci):
        mock, engines = mock_popen_uci
        pool = EnginePool("/fake/stockfish", 1)
        await pool.start()

        used_engines: list[object] = []

        async def work(engine):
            used_engines.append(engine)

        for _ in range(5):
            pool.submit(work)

        await pool.drain()
        await pool.shutdown()

        assert mock.call_count == 1
        assert all(e is engines[0] for e in used_engines)

    async def test_no_respawn_during_shutdown(self, mock_popen_uci):
        mock, engines = mock_popen_uci
        pool = EnginePool("/fake/stockfish", 1)
        await pool.start()
        assert mock.call_count == 1

        engines[0].returncode.set_result(0)

        spawn_count_before = mock.call_count
        await pool.shutdown()

        assert mock.call_count == spawn_count_before

    async def test_worker_exits_on_cancellation(self, mock_popen_uci):
        pool = EnginePool("/fake/stockfish", 1)
        await pool.start()

        stall = asyncio.Event()

        async def slow_work(engine):
            await stall.wait()

        future = pool.submit(slow_work)
        await asyncio.sleep(0)

        for w in pool._workers:
            w.cancel()
        results = await asyncio.gather(*pool._workers, return_exceptions=True)

        # Worker must exit via CancelledError, not the latent ValueError
        # from a double `task_done()` call (was a bug pre-TREK-93).
        for outcome in results:
            assert isinstance(outcome, asyncio.CancelledError) or outcome is None

        assert future.cancelled()
        await pool.shutdown()

    async def test_task_timeout_kills_engine_and_next_task_respawns(
        self, mock_popen_uci
    ):
        mock, engines = mock_popen_uci
        pool = EnginePool("/fake/stockfish", 1, task_timeout=0.05)
        await pool.start()

        async def hang_forever(engine):
            await asyncio.sleep(999)

        async def work(engine):
            return engine

        future = pool.submit(hang_forever)
        await pool.drain()

        with pytest.raises(TimeoutError):
            future.result()
        engines[0].transport.close.assert_called_once()
        assert mock.call_count == 1

        assert await pool.submit(work) is engines[1]
        assert mock.call_count == 2
        await pool.shutdown()

    async def test_failed_respawn_fails_the_task_not_the_worker(self, mock_popen_uci):
        mock, _ = mock_popen_uci
        pool = EnginePool("/fake/stockfish", 1, task_timeout=0.05)
        await pool.start()
        spawn = mock.side_effect

        async def hang_forever(engine):
            await asyncio.sleep(999)

        async def work(engine):
            return "ok"

        pool.submit(hang_forever)
        await pool.drain()

        mock.side_effect = OSError("stockfish binary missing")
        with pytest.raises(OSError, match="binary missing"):
            await asyncio.wait_for(pool.submit(work), 1)

        mock.side_effect = spawn
        assert await asyncio.wait_for(pool.submit(work), 1) == "ok"
        await pool.shutdown()

    async def test_task_timeout_worker_continues_after_timeout(self, mock_popen_uci):
        mock, engines = mock_popen_uci
        pool = EnginePool("/fake/stockfish", 1, task_timeout=0.05)
        await pool.start()

        async def hang(engine):
            await asyncio.sleep(999)

        async def fast(engine):
            return "ok"

        f1 = pool.submit(hang)
        f2 = pool.submit(fast)
        await pool.drain()

        with pytest.raises(TimeoutError):
            f1.result()
        assert f2.result() == "ok"
        await pool.shutdown()

    async def test_no_timeout_when_disabled(self, mock_popen_uci):
        pool = EnginePool("/fake/stockfish", 1, task_timeout=None)
        await pool.start()

        async def work(engine):
            return 42

        future = pool.submit(work)
        await pool.drain()
        assert future.result() == 42
        await pool.shutdown()

    async def test_cancelled_caller_stops_work_and_worker_survives(
        self, mock_popen_uci
    ):
        pool = EnginePool("/fake/stockfish", 1)
        await pool.start()
        started = asyncio.Event()
        stopped = asyncio.Event()

        async def hang(engine):
            started.set()
            try:
                await asyncio.sleep(999)
            except asyncio.CancelledError:
                stopped.set()
                raise

        async def fast(engine):
            return 42

        caller = asyncio.create_task(asyncio.wait_for(pool.submit(hang), 999))
        await started.wait()
        caller.cancel()
        await asyncio.wait_for(stopped.wait(), 1)

        assert await asyncio.wait_for(pool.submit(fast), 1) == 42
        await pool.shutdown()


class TestWorkCoordinator:
    async def test_run_all_returns_results_and_exceptions(self, mock_popen_uci):
        mock, engines = mock_popen_uci
        coord = WorkCoordinator("/fake/stockfish", pool_size=2)
        await coord.start()

        async def work(engine):
            return 1

        async def boom(engine):
            raise ValueError("boom")

        results = await coord.run_all([work, work, boom, work])

        assert results[:2] == [1, 1]
        assert isinstance(results[2], ValueError)
        assert results[3] == 1
        assert mock.call_count == 2
        await coord.shutdown()

    async def test_run_all_leaves_queue_room_for_other_callers(self, mock_popen_uci):
        coord = WorkCoordinator("/fake/stockfish", pool_size=2)
        await coord.start()
        order: list[str] = []

        async def slow(engine):
            await asyncio.sleep(0.01)
            order.append("batch")

        async def interactive(engine):
            order.append("interactive")

        batch = asyncio.create_task(coord.run_all([slow for _ in range(10)]))
        await asyncio.sleep(0)
        await coord.submit(interactive)
        assert order.index("interactive") <= 2
        await batch
        await coord.shutdown()

    async def test_submit_returns_awaitable_future(self, mock_popen_uci):
        coord = WorkCoordinator("/fake/stockfish", pool_size=1)
        await coord.start()

        async def work(engine):
            return "hello"

        future = coord.submit(work)
        result = await future

        assert result == "hello"
        await coord.shutdown()

    async def test_lifecycle(self, mock_popen_uci):
        mock, engines = mock_popen_uci
        coord = WorkCoordinator("/fake/stockfish", pool_size=2)
        await coord.start()
        assert mock.call_count == 2

        await coord.shutdown()
        for engine in engines:
            engine.quit.assert_called_once()


class TestEnginePoolSubprocess:
    async def test_timed_out_engine_process_is_killed(self):
        pool = EnginePool(str(FAKE_STOCKFISH), 1, task_timeout=0.2)
        await pool.start()
        used: list[chess.engine.UciProtocol] = []

        async def analyse(engine: chess.engine.UciProtocol) -> None:
            used.append(engine)
            await engine.analyse(chess.Board(), chess.engine.Limit(depth=1))

        future = pool.submit(analyse)
        await pool.drain()

        with pytest.raises(TimeoutError):
            future.result()
        transport = used[0].transport
        assert transport is not None
        async with asyncio.timeout(5):
            while transport.get_returncode() is None:
                await asyncio.sleep(0.02)

        async def engine_name(engine: chess.engine.UciProtocol) -> str:
            return engine.id["name"]

        assert await pool.submit(engine_name) == "fake-stockfish"
        await pool.shutdown()
