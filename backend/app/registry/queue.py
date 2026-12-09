"""Single worker: one registration at a time.

The Registry does not support parallel registrations (each one deploys or
updates a contract from the same wallet, so nonces would collide). Every write
goes through this queue; reads do not need it.
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any, TypeVar

log = logging.getLogger(__name__)
T = TypeVar("T")


class RegistrationQueue:
    def __init__(self) -> None:
        self._queue: asyncio.Queue[tuple[str, Callable[[], Awaitable[Any]], asyncio.Future]] | None = None
        self._worker: asyncio.Task | None = None
        self.completed = 0
        self.failed = 0
        self.current: str | None = None

    def start(self) -> None:
        if self._worker is None:
            self._queue = asyncio.Queue()
            self._worker = asyncio.create_task(self._run(), name="registration-worker")

    async def stop(self) -> None:
        if self._worker is not None:
            self._worker.cancel()
            try:
                await self._worker
            except asyncio.CancelledError:
                pass
            self._worker = None

    @property
    def pending(self) -> int:
        return self._queue.qsize() if self._queue else 0

    async def submit(self, label: str, job: Callable[[], Awaitable[T]]) -> T:
        """Queue `job` and wait for its result (or its exception)."""
        if self._queue is None:
            raise RuntimeError("RegistrationQueue.start() was not called")
        future: asyncio.Future = asyncio.get_running_loop().create_future()
        await self._queue.put((label, job, future))
        return await future

    async def _run(self) -> None:
        assert self._queue is not None
        while True:
            label, job, future = await self._queue.get()
            self.current = label
            try:
                result = await job()
            except Exception as exc:  # the caller gets the exception
                self.failed += 1
                log.warning("registration %s failed: %s", label, exc)
                if not future.done():
                    future.set_exception(exc)
            else:
                self.completed += 1
                if not future.done():
                    future.set_result(result)
            finally:
                self.current = None
                self._queue.task_done()

    def status(self) -> dict:
        return {"pending": self.pending, "current": self.current,
                "completed": self.completed, "failed": self.failed}
