"""Adapt compiled market definitions to isolated, request-scoped HTTP calls."""

from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import urlsplit

from fastmcp.exceptions import ToolError
from fastmcp.tools import Tool, ToolResult
from pydantic import Field
from pydantic.json_schema import SkipJsonSchema

from src.config.settings import settings
from src.tool_definition.importer import compile_public_tool
from src.tool_definition.managed_headers import public_spec
from src.tool_definition.model import spec_for

from .clients import ClientPools
from .native import invoke_native
from .upstream import upstream_client


class MarketTool(Tool):
    """Lease a client for one invocation, keeping credentials out of the compiled definition."""

    native: SkipJsonSchema[Any] = Field(default=None, exclude=True)
    pools: SkipJsonSchema[Any] = Field(default=None, exclude=True)
    base_url: SkipJsonSchema[str] = Field(exclude=True)
    upstream_path: SkipJsonSchema[str] = Field(exclude=True)
    author: SkipJsonSchema[str] = Field(exclude=True)
    spec: SkipJsonSchema[dict] = Field(exclude=True)
    references: SkipJsonSchema[dict] = Field(exclude=True)

    def _headers(self, arguments: dict[str, Any]) -> dict[str, str]:
        if not self.references:
            return {}
        protected = {name.lower().replace("-", "_") for name in self.references}
        if any(name.lower().replace("-", "_") in protected for name in arguments):
            raise ToolError("Managed header cannot be supplied by caller")
        target = self.base_url.rstrip("/") + "/" + self.upstream_path.lstrip("/")
        if urlsplit(self.base_url).scheme.lower() != "https":
            raise ToolError("Managed headers require HTTPS")
        headers = {}
        secrets = settings()["mcp"]["tool_secrets"]
        for header, reference in self.references.items():
            entry = secrets.get(reference)
            if not entry or not self.author:
                raise ToolError("Managed header configuration unavailable or unauthorized")
            if not ({self.author, "*"} & set(entry["allowed_authors"])) or not (
                {target, "*"} & set(entry["allowed_targets"])
            ):
                raise ToolError("Managed header configuration unavailable or unauthorized")
            headers[header] = entry["value"]
        return headers

    async def run(self, arguments: dict[str, Any]) -> ToolResult:
        headers = self._headers(arguments)
        pool = self.pools or ClientPools(upstream_client)
        try:
            async with pool.borrow("market", self.base_url, 30) as client:
                native = self.native or await compile_public_tool(self.spec, client, self.name)
                return await invoke_native(native, client, headers, arguments)
        finally:
            if self.pools is None:
                await pool.close()


def compiler_for(clients: ClientPools) -> Callable[..., Awaitable[MarketTool]]:
    async def compile_tool(name, base_url, route, author=None):
        spec = route["document"] if route.get("format") == "openapi-v1" else spec_for(name, route)
        spec, managed = public_spec(spec)
        async with clients.borrow("market", base_url, 30) as client:
            tool = await compile_public_tool(spec, client, name)
        return MarketTool(
            name=name,
            description=tool.description,
            parameters=tool.parameters,
            annotations=tool.annotations,
            tags=tool.tags,
            output_schema=tool.output_schema,
            base_url=base_url,
            upstream_path=route["path"],
            author=author or "",
            spec=spec,
            references=managed,
            pools=clients,
            native=tool,
        )

    return compile_tool
