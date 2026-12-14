"""Flush usage attempts in bounded batches independently of the synchronous audit log."""

import asyncio
from dataclasses import dataclass
from uuid import UUID

from src.database.conn import get_db_context
from src.database.table.baize_table import BaizeServerUsage
from src.database.table.mcp_crud import McpMarketUsage
from src.utils.common_logger import logger
from src.utils.telemetry import DROPS, QUEUE, stage


@dataclass(frozen=True, slots=True)
class UsageEvent:
    market: bool
    user: str
    tool: str | None
    server_id: UUID | None


def record_usage(batch: list[UsageEvent]) -> None:
    with get_db_context() as db, db.begin():
        for item in batch:
            fields = {"user_id": item.user, "type": "tool" if item.tool else "server", "tool_name": item.tool}
            if item.market:
                if not item.tool:
                    fields["server_id"] = str(item.server_id)
                db.add(McpMarketUsage(**fields))
            else:
                db.add(BaizeServerUsage(**fields))


class UsageWriter:
    def __init__(self, capacity: int = 4096, batch_size: int = 100):
        self.queue = asyncio.Queue(maxsize=capacity)
        self.batch_size = batch_size
        self.worker = None

    async def __aenter__(self):
        self.worker = asyncio.create_task(self._run())
        return self

    async def __aexit__(self, *args) -> None:
        worker, self.worker = self.worker, None
        if worker is None:
            return
        await self.queue.put(None)
        await worker

    def submit(self, item: UsageEvent) -> None:
        if not self.worker or self.worker.done():
            DROPS.labels("offline").inc()
            return
        if len(item.user) > 255 or len(item.tool or "") > 255:
            DROPS.labels("invalid").inc()
            return
        try:
            self.queue.put_nowait(item)
            QUEUE.inc()
        except asyncio.QueueFull:
            DROPS.labels("full").inc()

    async def _run(self) -> None:
        while True:
            item = await self.queue.get()
            if item is None:
                return
            batch = [item]
            if self.queue.empty():
                await asyncio.sleep(0.025)
            while len(batch) < self.batch_size and not self.queue.empty():
                item = self.queue.get_nowait()
                if item is None:
                    break
                batch.append(item)
            QUEUE.dec(len(batch))
            try:
                with stage("usage.write"):
                    await asyncio.to_thread(record_usage, batch)
            except Exception as exc:
                DROPS.labels("database").inc(len(batch))
                logger.error("Usage batch failed: {} events, {}", len(batch), type(exc).__name__)
            if item is None:
                return
