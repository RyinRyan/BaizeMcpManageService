"""Share bounded compilation work per definition, never endpoint membership or credentials."""
import asyncio
import hashlib
import json
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Iterable
from typing import Any


class Catalog:
    def __init__(self, compile_tool: Callable[..., Awaitable[Any]], limit: int = 256, parallelism: int = 4):
        self.compile_tool = compile_tool
        self.limit = limit
        self.cache = OrderedDict()
        self._pending: dict[bytes, asyncio.Task] = {}
        self._slots = asyncio.Semaphore(parallelism)

    async def _compile(self, key: bytes, row: tuple) -> Any:
        async with self._slots:
            tool = await self.compile_tool(*row)
            self.cache[key] = tool
            if len(self.cache) > self.limit:
                self.cache.popitem(last=False)
            return tool

    def _finished(self, key: bytes, task: asyncio.Task) -> None:
        self._pending.pop(key, None)
        if not task.cancelled():
            task.exception()  # Observe failures even if every waiter disconnected.

    async def _resolve_one(self, row: tuple) -> Any:
        key = hashlib.sha256(json.dumps(row, sort_keys=True).encode()).digest()
        if key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key]
        # No suspension between lookup and publication on the application event loop.
        task = self._pending.get(key)
        if task is None:
            task = asyncio.create_task(self._compile(key, row))
            self._pending[key] = task
            task.add_done_callback(lambda done: self._finished(key, done))
        return await asyncio.shield(task)

    async def resolve(self, rows: Iterable[tuple]) -> list:
        tools = []
        seen = set()
        for row in rows:
            if row[0] in seen:
                raise ValueError(f"ambiguous tool {row[0]}")
            seen.add(row[0])
            tools.append(await self._resolve_one(row))
        return tools
