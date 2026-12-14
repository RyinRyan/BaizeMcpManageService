"""Translate the legacy stored route without importing a FastMCP 2.x class."""

from collections.abc import Mapping
from copy import deepcopy


def spec_for(name, route) -> dict:
    route = deepcopy(route)
    path = route["path"]
    method = route["method"].lower()
    if not path.startswith("/") or method not in {"get", "post", "put", "delete", "patch", "head", "options", "trace"}:
        raise ValueError(f"{name}: invalid route")
    op = {"operationId": name, "parameters": []}
    for key in ("summary", "description"):
        if route.get(key):
            op[key] = route[key]
    for param in route.get("parameters", []):
        item = dict(param)
        location = item.get("in", item.get("location"))
        schema = item.get("schema", item.get("schema_"))
        if location not in {"query", "header", "cookie", "path"} or not isinstance(schema, dict):
            raise ValueError(f"{name}: unsupported parameter {item.get('name')}")
        converted = {
            k: item[k]
            for k in ("name", "description", "required", "style", "explode", "allowReserved")
            if item.get(k) is not None
        }
        converted.update({"in": location, "schema": schema})
        op["parameters"].append(converted)
    _set_request_body(name, route, op)
    responses = route.get("responses")
    if not isinstance(responses, Mapping) or not responses:
        raise ValueError(f"{name}: missing response definitions")
    op["responses"] = _legacy_responses(responses)
    doc = {
        "openapi": route.get("openapi_version") or "3.0.3",
        "info": {"title": name, "version": "1"},
        "paths": {path: {method: op}},
        "components": {"schemas": route.get("schema_definitions") or {}},
    }
    check_refs(doc, doc)
    return doc


def _legacy_responses(responses):
    """Convert FastMCP 2.x ResponseInfo dumps into OpenAPI Response objects."""
    converted = {}
    for status, response in responses.items():
        if isinstance(response, Mapping):
            response = dict(response)
            legacy = response.pop("content_schema", None)
            if isinstance(legacy, Mapping) and "content" not in response:
                response["content"] = {media: {"schema": schema} for media, schema in legacy.items()}
            elif legacy is not None:
                response["content_schema"] = legacy
        converted[str(status)] = response
    return converted


def check_refs(node, root) -> None:
    if isinstance(node, list):
        for value in node:
            check_refs(value, root)
    elif isinstance(node, dict):
        if "$ref" in node:
            ref = node["$ref"]
            if not isinstance(ref, str) or not ref.startswith("#/"):
                raise ValueError("external reference requires a bundled document")
            current = root
            for piece in ref[2:].split("/"):
                key = piece.replace("~1", "/").replace("~0", "~")
                if not isinstance(current, dict) or key not in current:
                    raise ValueError(f"unresolved reference {ref}")
                current = current[key]
        for value in node.values():
            check_refs(value, root)


def _set_request_body(name, route, op):
    body = route.get("requestBody") or route.get("request_body")
    if body:
        if "content" in body:
            op["requestBody"] = body
        else:
            schema = body.get("content_schema")
            media = body.get("mime_type") or body.get("media_type") or body.get("content_type")
            media_map = isinstance(schema, dict) and bool(schema) and media is None
            if media_map and all("/" in k for k in schema):
                content = {k: {"schema": v} for k, v in schema.items()}
                op["requestBody"] = {"required": bool(body.get("required")), "content": content}
            elif not isinstance(schema, dict) or not isinstance(media, str):
                raise ValueError(f"{name}: cannot recover request body; import original OpenAPI")
            else:
                op["requestBody"] = {"required": bool(body.get("required")), "content": {media: {"schema": schema}}}
