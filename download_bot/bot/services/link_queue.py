from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

logger = logging.getLogger(__name__)

LinkJob = Callable[[], Awaitable[None]]


class LinkQueue:
    """Очередь ссылок одного пользователя: обрабатываем все принятые ссылки по порядку."""

    def __init__(self) -> None:
        self._queues: dict[int, asyncio.Queue[LinkJob]] = {}
        self._workers: dict[int, asyncio.Task[None]] = {}
        self._cancelled: set[int] = set()

    def is_cancelled(self, user_id: int) -> bool:
        return user_id in self._cancelled

    def cancel(self, user_id: int) -> None:
        self._cancelled.add(user_id)
        queue = self._queues.get(user_id)
        if queue is None:
            return
        while True:
            try:
                queue.get_nowait()
            except asyncio.QueueEmpty:
                break
            queue.task_done()

    async def submit(self, user_id: int, job: LinkJob) -> None:
        self._cancelled.discard(user_id)
        queue = self._queues.setdefault(user_id, asyncio.Queue())
        await queue.put(job)
        worker = self._workers.get(user_id)
        if worker is None or worker.done():
            self._workers[user_id] = asyncio.create_task(self._run(user_id))

    async def _run(self, user_id: int) -> None:
        queue = self._queues[user_id]
        try:
            while True:
                job = await queue.get()
                try:
                    if user_id not in self._cancelled:
                        await job()
                except Exception:
                    logger.exception("Queued link failed for user %s", user_id)
                finally:
                    queue.task_done()
                if queue.empty():
                    return
        finally:
            self._workers.pop(user_id, None)
            if not queue.empty():
                self._workers[user_id] = asyncio.create_task(self._run(user_id))


link_queue = LinkQueue()
