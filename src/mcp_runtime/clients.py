"""Application-owned pools with per-upstream budgets and no cross-request cookies."""

import asyncio
from collections import OrderedDict
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from http.cookiejar import DefaultCookiePolicy
from typing import Any, TypeVar

import httpx
import httpx2
from fastmcp.exceptions import ToolError

from src.utils.outbound import async_client
from src.utils.telemetry import stage


class RejectCookies(DefaultCookiePolicy):
    def set_ok(self, cookie, request) -> bool:
        return False


ClientT = TypeVar("ClientT", httpx.AsyncClient, httpx2.AsyncClient)


def stateless(client: ClientT) -> ClientT:
    client.cookies.jar.set_policy(RejectCookies())
    return client


@dataclass
class Entry:
    client: Any
    slots: asyncio.Semaphore
    active: int = 0


class ClientPools:
    """One instance per event loop. Never evict a borrowed client."""

    def __init__(self, market_factory, capacity: int = 64):
        self.factory = market_factory
        self.capacity = capacity
        self.fixed = {}
        self.market = OrderedDict()

    @asynccontextmanager
    async def borrow(self, role: str, url: str, timeout: float) -> AsyncIterator[Any]:
        if role == "market":
            entry = await self._market_entry(url)
        else:
            if role not in self.fixed:
                self.fixed[role] = Entry(stateless(async_client(url, timeout)), asyncio.Semaphore(64))
            entry = self.fixed[role]
        entry.active += 1
        try:
            with stage(role):
                async with asyncio.timeout(timeout), entry.slots:
                    yield entry.client
        except (TimeoutError, httpx.TimeoutException, httpx2.TimeoutException) as exc:
            raise ToolError(f"{role} deadline exceeded") from exc
        finally:
            entry.active -= 1

    async def _market_entry(self, url: str) -> Entry:
        while url not in self.market:
            if len(self.market) < self.capacity:
                self.market[url] = Entry(stateless(self.factory(url, 30)), asyncio.Semaphore(16))
                break
            idle = next((key for key, item in self.market.items() if not item.active), None)
            if idle is None:
                raise ToolError("Upstream client capacity reached")
            await self.market.pop(idle).client.aclose()
        self.market.move_to_end(url)
        return self.market[url]

    async def close(self) -> None:
        clients = [entry.client for entry in (*self.fixed.values(), *self.market.values())]
        self.fixed.clear()
        self.market.clear()
        await asyncio.gather(*(client.aclose() for client in clients))
