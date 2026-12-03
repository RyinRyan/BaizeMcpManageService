"""Look up application subscriptions and credentials for a user and app on every call; nothing is cached."""
from src.utils.outbound import sync_client

from src.config.settings import required


def subscribed(user, app):
    if not user or not app:
        return []
    url = required("mcp", "baizeagent", "subscribed")
    with sync_client(url, timeout=10) as client:
        response = client.get(url, params={"userId": user, "type": app})
    response.raise_for_status()
    ids = response.json().get("data")
    if not isinstance(ids, list):
        raise ValueError("Invalid subscription-service response")
    return ids


def app_key(app_id, user, app):
    url = required("mcp", "baizeagent", "apiKey")
    with sync_client(url, timeout=10) as client:
        response = client.get(url, params={"difyAppId": app_id, "userId": user, "type": app})
    response.raise_for_status()
    key = response.json().get("data")
    if not isinstance(key, str) or not key:
        raise ValueError("Application credential unavailable")
    return key
