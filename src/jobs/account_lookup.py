"""Resolve account replacements without loading user data into logs."""

import httpx


def lookup(client: httpx.Client, url: str, accounts: list[str]) -> dict[str, str]:
    response = client.post(url, json={"accountList": accounts})
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or type(payload.get("code")) is not int or payload["code"] < 0:
        raise ValueError("Account lookup failed")
    if not isinstance(payload.get("data"), list):
        raise ValueError("Invalid account lookup data")
    requested = {value.lower() for value in accounts}
    changes = {}
    for item in payload["data"]:
        if not isinstance(item, dict):
            continue
        old = item.get("old_w3account", item.get("oldW3Account"))
        new = item.get("new_w3account", item.get("newW3Account"))
        if not isinstance(old, str) or not isinstance(new, str) or not new.strip():
            continue
        key = old.lower()
        if key in requested and key != new.lower():
            if key in changes and changes[key] != new:
                raise ValueError("Conflicting account mappings")
            changes[key] = new
    return {value: changes[value.lower()] for value in accounts if value.lower() in changes}
