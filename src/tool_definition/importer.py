"""Compile each operation separately and save a self-contained, versioned spec."""
from copy import deepcopy
from dataclasses import dataclass
from urllib.parse import urlsplit

from fastmcp import FastMCP

from .model import check_refs
from .managed_headers import public_spec
from src.utils.outbound import upstream_client

METHODS = {"get", "put", "post", "delete", "patch", "head", "options", "trace"}


def operations(spec):
    if not str(spec.get("openapi", "")).startswith("3."):
        raise ValueError("Expected OpenAPI 3.x")
    if (not isinstance(spec.get("info"), dict) or not spec["info"].get("title")
            or not isinstance(spec.get("paths"), dict)):
        raise ValueError("Missing OpenAPI info.title or paths")
    servers = spec.get("servers") or []
    if not servers or urlsplit(servers[0]["url"]).scheme not in {"http", "https"}:
        raise ValueError("An absolute HTTP(S) server URL is required")
    seen = set()
    for path, path_item in spec["paths"].items():
        for method, op in path_item.items():
            if method not in METHODS:
                continue
            name = op.get("operationId")
            if not name or name in seen:
                raise ValueError("Missing or duplicate operationId")
            seen.add(name)
            one = {key: deepcopy(value) for key, value in spec.items() if key != "paths"}
            item = {k: deepcopy(v) for k, v in path_item.items() if k not in METHODS}
            item[method] = deepcopy(op)
            one["paths"] = {path: item}
            check_refs(one, one)
            yield name, {"format": "openapi-v1", "path": path, "method": method.upper(), "document": one}
    if not seen:
        raise ValueError("No operations in specification")


@dataclass
class ImportedTool:
    tool: object
    route: dict
    input_schema: dict
    output_schema: dict


async def compile_public_tool(spec, client, public_name):
    """Publish the single operation under its external name, retaining its HTTP binding."""
    server = FastMCP.from_openapi(openapi_spec=spec, client=client)
    tools = await server.list_tools()
    if len(tools) != 1:
        raise ValueError(f"Expected one tool for {public_name}, got {len(tools)}")
    tool, = tools
    return tool.model_copy(update={"name": public_name})


async def compile_import(spec):
    definitions = list(operations(spec))
    base = spec["servers"][0]["url"]
    result = []
    async with upstream_client(base, timeout=30) as client:
        for name, route in definitions:
            public, _ = public_spec(route["document"])
            tool = await compile_public_tool(public, client, name)
            result.append(ImportedTool(tool, route, tool.parameters, tool.output_schema or {}))
    return result
