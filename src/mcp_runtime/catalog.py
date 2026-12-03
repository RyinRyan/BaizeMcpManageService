"""Cache compiled market tools by definition; endpoint membership and identity are never cached."""
import asyncio
import hashlib
import json
from collections import OrderedDict


class Catalog:
    """Cache compiled definitions only. Never cache endpoint membership or identity."""
    def __init__(self, compile_tool, limit=256):
        self.compile_tool = compile_tool
        self.limit = limit
        self.cache = OrderedDict()
        self.lock = asyncio.Lock()

    async def resolve(self, rows):
        tools = []
        seen = set()
        for row in rows:
            name, base_url, route = row[:3]
            author = row[3] if len(row) > 3 else None
            if name in seen:
                raise ValueError(f"ambiguous tool {name}")
            seen.add(name)
            payload = json.dumps([name, base_url, route, author], sort_keys=True).encode()
            key = hashlib.sha256(payload).digest()
            async with self.lock:
                if key not in self.cache:
                    self.cache[key] = await (self.compile_tool(name, base_url, route, author) if len(row) > 3
                                             else self.compile_tool(name, base_url, route))
                self.cache.move_to_end(key)
                tools.append(self.cache[key])
                if len(self.cache) > self.limit:
                    self.cache.popitem(last=False)
        return tools
