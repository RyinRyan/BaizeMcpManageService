"""Resolve marketplace author names with a bounded, worker-local cache."""

import asyncio
from collections import OrderedDict
from time import monotonic
from typing import Any

import httpx
from anyio import from_thread
from fastapi import Request

from src.utils.common_logger import logger


class AuthorDirectory:
    def __init__(self, client: httpx.AsyncClient, capacity: int = 4096):
        self.client = client
        self.capacity = capacity
        self.cache = OrderedDict()
        self.pending: dict[str, asyncio.Task] = {}
        self.slots = asyncio.Semaphore(8)

    async def resolve(self, author: str) -> str:
        entry = self.cache.get(author)
        if entry and monotonic() < entry[0]:
            self.cache.move_to_end(author)
            return entry[1]
        if author not in self.pending:
            task = asyncio.create_task(self._fetch(author))
            self.pending[author] = task
            task.add_done_callback(lambda done: self.pending.pop(author, None))
        return await asyncio.shield(self.pending[author])

    async def close(self) -> None:
        tasks = list(self.pending.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _fetch(self, author: str) -> str:
        async with self.slots:
            try:
                response = await self.client.get("v1/library/user-info", params={"user_id": author})
                response.raise_for_status()
                payload = response.json()
            except httpx.HTTPStatusError as exc:
                logger.warning("Textwise user-info returned HTTP {}", exc.response.status_code)
                return ""
            except httpx.RequestError as exc:
                logger.warning(
                    "Textwise user-info request to {} failed: {} (cause: {})",
                    self.client.base_url.host,
                    type(exc).__name__,
                    type(exc.__cause__).__name__,
                )
                return ""
            except ValueError:
                logger.warning("Textwise user-info returned invalid JSON")
                return ""
            if not isinstance(payload, dict) or payload.get("code") != 200:
                code = payload.get("code") if isinstance(payload, dict) else None
                logger.warning(
                    "Textwise user-info unexpected business code: {}",
                    code if isinstance(code, int) else type(code).__name__,
                )
                return ""
            data = payload.get("data")
            name = (data.get("fullName") or data.get("full_name")) if isinstance(data, dict) else None
            if not isinstance(name, str) or not name.strip():
                logger.debug("Textwise user-info returned no usable name")
                return ""
            name = name.strip()
            self.cache[author] = (monotonic() + 86400, name)
            self.cache.move_to_end(author)
            if len(self.cache) > self.capacity:
                self.cache.popitem(last=False)
            return name

    async def populate(self, rows) -> None:
        names = {row.author: "" for row in rows if row.author}

        async def lookup(author):
            names[author] = await self.resolve(author)

        await asyncio.gather(*(lookup(author) for author in names))
        for row in rows:
            author = row.author or ""
            name = names.get(author)
            number = author
            if author and not author.startswith("p_") and "a" <= author[0] <= "z":
                number = author[1:]
            if name:
                row.author = f"{name} {number}"


def display_response(request: Request, data, rows) -> Any:
    directory = getattr(request.app.state, "author_directory", None)
    if directory is not None:
        from_thread.run(directory.populate, rows)
    return data
