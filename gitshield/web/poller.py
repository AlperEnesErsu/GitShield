"""A background job that runs once per interval, or at once when triggered."""

import asyncio
from abc import ABC, abstractmethod


class Poller(ABC):
    """``tick`` must handle its own errors: one that escapes would end the loop."""

    def __init__(self, interval_sec: int):
        self.interval = interval_sec
        self._wake = asyncio.Event()
        self._task: asyncio.Task | None = None
        self.next_run_at: float | None = None

    @abstractmethod
    async def tick(self) -> int:
        """Do one round of work and return how many things were done."""

    @property
    def enabled(self) -> bool:
        return self.interval > 0

    def start(self) -> None:
        if self.enabled and not self._task:
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    def trigger(self) -> None:
        self._wake.set()

    def next_run_in_sec(self) -> int | None:
        if self.next_run_at is None:
            return None
        return max(0, round(self.next_run_at - asyncio.get_running_loop().time()))

    async def _loop(self) -> None:
        loop = asyncio.get_running_loop()
        while True:
            # Cleared before the round: a trigger that arrives during it starts another one.
            self._wake.clear()
            await self.tick()
            self.next_run_at = loop.time() + self.interval
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=self.interval)
            except TimeoutError:
                pass
