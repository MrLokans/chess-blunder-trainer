from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, Sequence
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path
from typing import Self

import aiosqlite

from blunder_tutor.analysis.db import _connect_async
from blunder_tutor.web.config import AppConfig

_pending_discards: set[asyncio.Future] = set()
_inflight_opens: set[asyncio.Future] = set()


async def _open_cancel_safe(db_path: Path) -> aiosqlite.Connection:
    """Open a connection that survives cancellation of the awaiting task.

    If the task is cancelled after aiosqlite's worker opened the handle, the result is
    dropped unclosed and surfaces later as a ResourceWarning. Shielding the open keeps
    it reachable so `_discard_connection` can close it, via the sync `Connection.stop()`
    because a cancelled task cannot be relied on to await."""
    opening = asyncio.ensure_future(_connect_async(db_path))
    _inflight_opens.add(opening)
    opening.add_done_callback(_inflight_opens.discard)
    try:
        return await asyncio.shield(opening)
    except asyncio.CancelledError:
        opening.add_done_callback(_discard_connection)
        raise


def _discard_connection(opening: asyncio.Future[aiosqlite.Connection]) -> None:
    if opening.cancelled() or opening.exception() is not None:
        return
    conn = opening.result()
    stopped = conn.stop()
    if stopped is None:
        return
    # `stop()` only queues the close; keep `conn` reachable until the worker reports
    # back, or GC reaches `__del__` first and emits the ResourceWarning this path
    # prevents.
    _pending_discards.add(stopped)
    stopped.add_done_callback(partial(_finish_discard, conn))


def _finish_discard(conn: aiosqlite.Connection, stopped: asyncio.Future) -> None:
    _pending_discards.discard(stopped)


async def settle_abandoned_connections() -> None:
    """Call before the event loop closes: opens and discards outlive their cancelled
    callers, and aiosqlite's worker thread raises if it reports into a closed loop."""
    loop = asyncio.get_running_loop()
    while True:
        pending = [
            fut
            for fut in (*_inflight_opens, *_pending_discards)
            if fut.get_loop() is loop
        ]
        if not pending:
            return
        await asyncio.wait(pending)


async def fetch_single_row(
    conn: aiosqlite.Connection, query: str, params: Sequence[object] = ()
) -> aiosqlite.Row:
    """For queries that always yield exactly one row, such as an aggregate without
    GROUP BY."""
    async with conn.execute(query, params) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise LookupError(f"Query returned no row: {query}")
    return row


class BaseDbRepository:
    _write_locks: dict[str, asyncio.Lock] = {}

    def __init__(self, db_path: Path):
        self.db_path = db_path
        self._conn: aiosqlite.Connection | None = None
        # Double-checked locking: concurrent callers would otherwise both open a
        # connection and orphan one (ResourceWarning at GC).
        self._conn_lock = asyncio.Lock()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        await self.close()

    @classmethod
    def from_config(cls, config: AppConfig) -> Self:
        return cls(db_path=config.data.db_path)

    async def get_connection(self) -> aiosqlite.Connection:
        if self._conn is not None:
            return self._conn
        async with self._conn_lock:
            if self._conn is None:
                self._conn = await _open_cancel_safe(self.db_path)
            return self._conn

    @asynccontextmanager
    async def write_transaction(self) -> AsyncGenerator[aiosqlite.Connection]:
        lock = self._get_write_lock(self.db_path)
        async with lock:
            conn = await self.get_connection()
            try:
                yield conn
                await conn.commit()
            except Exception:
                await conn.rollback()
                raise

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    @classmethod
    def _get_write_lock(cls, db_path: Path) -> asyncio.Lock:
        key = str(db_path.resolve())
        if key not in cls._write_locks:
            cls._write_locks[key] = asyncio.Lock()
        return cls._write_locks[key]
