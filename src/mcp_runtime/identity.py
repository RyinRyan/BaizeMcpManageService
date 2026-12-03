import httpx

from src.utils.outbound import outbound_options

from src.config.settings import required


def subscribed(user, app):
    if not user or not app:
        return []
    url = required("mcp", "baizeagent", "subscribed")
    response = httpx.get(url, **outbound_options(url),
                         params={"userId": user, "type": app}, timeout=10)
    response.raise_for_status()
    ids = response.json().get("data")
    if not isinstance(ids, list):
        raise ValueError("Invalid subscription-service response")
    return ids


def app_key(app_id, user, app):
    url = required("mcp", "baizeagent", "apiKey")
    response = httpx.get(url, **outbound_options(url),
                         params={"difyAppId": app_id, "userId": user, "type": app}, timeout=10)
    response.raise_for_status()
    key = response.json().get("data")
    if not isinstance(key, str) or not key:
        raise ValueError("Application credential unavailable")
    return key
