"""Compile each operation separately and save a self-contained, versioned spec."""

from collections.abc import Iterator
from copy import deepcopy
from dataclasses import dataclass
from urllib.parse import urlsplit

from fastmcp import FastMCP
from fastmcp.tools import Tool

from src.utils.outbound import upstream_client

from .components import compact_components
from .managed_headers import public_spec
from .model import check_refs

METHODS = {"get", "put", "post", "delete", "patch", "head", "options", "trace"}


def operations(spec) -> Iterator[tuple[str, dict]]:
    if not str(spec.get("openapi", "")).startswith("3."):
        raise ValueError("Expected OpenAPI 3.x")
    if (
        not isinstance(spec.get("info"), dict)
        or not spec["info"].get("title")
        or not isinstance(spec.get("paths"), dict)
    ):
        raise ValueError("Missing OpenAPI info.title or paths")
    servers = spec.get("servers") or []
    if not isinstance(servers, list) or not servers or not isinstance(servers[0], dict):
        raise ValueError("An absolute HTTP(S) server URL is required")
    url = servers[0].get("url")
    if not isinstance(url, str) or urlsplit(url).scheme not in {"http", "https"} or not urlsplit(url).hostname:
        raise ValueError("An absolute HTTP(S) server URL is required")
    check_refs(spec, spec)
    seen = set()
    if not isinstance(spec.get("components", {}), dict):
        raise ValueError("Invalid components")
    for path, path_item in spec["paths"].items():
        if not isinstance(path_item, dict):
            raise ValueError("Invalid path item")
        for method, op in path_item.items():
            if method not in METHODS:
                continue
            name = op.get("operationId") if isinstance(op, dict) else None
            if not isinstance(name, str) or not name or name in seen:
                raise ValueError("Missing or duplicate operationId")
            seen.add(name)
            one = {key: deepcopy(value) for key, value in spec.items() if key not in {"paths", "components"}}
            item = {k: deepcopy(v) for k, v in path_item.items() if k not in METHODS}
            item[method] = deepcopy(op)
            one["paths"] = {path: item}
            if "components" in spec:
                one["components"] = compact_components(spec["components"], one)
            check_refs(one, one)
            yield name, {"format": "openapi-v1", "path": path, "method": method.upper(), "document": one}
    if not seen:
        raise ValueError("No operations in specification")


@dataclass
class ImportedTool:
    tool: Tool
    route: dict
    input_schema: dict
    output_schema: dict


async def compile_public_tool(spec, client, public_name) -> Tool:
    """Publish the single operation under its external name, retaining its HTTP binding."""
    server = FastMCP.from_openapi(openapi_spec=spec, client=client)
    tools = await server.list_tools()
    if len(tools) != 1:
        raise ValueError(f"Expected one tool for {public_name}, got {len(tools)}")
    (tool,) = tools
    return tool.model_copy(update={"name": public_name})


async def compile_import(spec) -> list[ImportedTool]:
    definitions = list(operations(spec))
    base = spec["servers"][0]["url"]
    result = []
    async with upstream_client(base, timeout=30) as client:
        for name, route in definitions:
            public, _ = public_spec(route["document"])
            tool = await compile_public_tool(public, client, name)
            result.append(ImportedTool(tool, route, tool.parameters, tool.output_schema or {}))
    return result
