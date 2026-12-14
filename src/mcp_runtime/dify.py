"""Decode a line-oriented Dify SSE stream. HTTP libraries handle byte boundaries."""

import json
from collections.abc import AsyncIterator


async def frames(lines) -> AsyncIterator[dict]:
    parts = []
    frame_size = 0
    async for line in lines:
        if line.startswith("data:"):
            data = line[5:].removeprefix(" ")
            frame_size += len(data)
            if frame_size > 2_000_000:
                raise ValueError("Dify event exceeds size limit")
            parts.append(data)
        elif not line and parts:
            yield json.loads("\n".join(parts))
            parts.clear()
            frame_size = 0
    if parts:
        raise ValueError("incomplete SSE frame")


async def consume(lines, chat, notify) -> str:
    result = [{"from": "dify"}]
    total_size = 0
    async for item in frames(lines):
        event = item["event"]
        if event == "ping":
            continue
        if event == "error":
            raise ValueError("Dify returned an error event")
        data = item.get("data") or {}
        if event.startswith("message"):
            record = {"event": event, "title": event}
            if "answer" in item:
                record["text"] = item["answer"]
        else:
            fields = ("title", "inputs", "outputs", "status", "elapsed_time", "text", "error")
            record = {"event": event, **{k: data[k] for k in fields if k in data}}
        if event == "workflow_finished" and data.get("status") in {"failed", "stopped"}:
            raise ValueError("Dify workflow did not succeed")
        if event in {"workflow_finished", "node_finished"}:
            total_size += len(json.dumps(record))
            if total_size > 8_000_000:
                raise ValueError("Dify result exceeds size limit")
            result.append(record)
        await notify(record)
        if event == ("message_end" if chat else "workflow_finished"):
            return json.dumps(result, ensure_ascii=False)
    raise ValueError("Dify stream closed before terminal event")
