"""Read subscriptions and credentials from AM on every request without sharing user state."""

import httpx
from fastmcp.exceptions import ToolError
from fastmcp.server.dependencies import get_http_request

from src.config.settings import required

from .clients import ClientPools


def pools() -> ClientPools:
    return get_http_request().state.clients


async def _lookup(field: str, params: dict) -> object:
    url = required("mcp", "baizeagent", field)
    try:
        async with pools().borrow("am." + field, url, 10) as client:
            response = await client.get(url, params=params)
            response.raise_for_status()
            payload = response.json()
            return payload.get("data") if isinstance(payload, dict) else None
    except (httpx.HTTPError, ValueError):
        raise ToolError("AM lookup failed") from None


async def subscribed(user: str, app: str) -> list[str]:
    if not user or not app:
        return []
    ids = await _lookup("subscribed", {"userId": user, "type": app})
    if not isinstance(ids, list) or not all(isinstance(item, str) for item in ids):
        raise ToolError("Invalid subscription-service response")
    return ids


async def app_key(app_id: str, user: str, app: str) -> str:
    key = await _lookup("apiKey", {"difyAppId": app_id, "userId": user, "type": app})
    if not isinstance(key, str) or not key:
        raise ToolError("Application credential unavailable")
    return key
