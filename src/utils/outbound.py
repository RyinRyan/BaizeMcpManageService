"""Select proxy and TLS settings for outbound HTTP clients."""
import ipaddress
import ssl

from functools import lru_cache
from urllib.parse import urlsplit

import httpx
import httpx2


def is_loopback(url: str) -> bool:
    """Return True when ``url`` addresses the local machine (127.0.0.0/8, ::1, localhost)."""
    host = (urlsplit(url if isinstance(url, str) else str(url)).hostname or "").lower().rstrip(".")
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


@lru_cache(maxsize=1)
def _system_tls() -> ssl.SSLContext:
    return ssl.create_default_context()


def outbound_options(url: str) -> dict:
    host = (urlsplit(str(url)).hostname or "").lower().rstrip(".")
    if is_loopback(url) or host == "rnd.huawei.com" or host.endswith(".rnd.huawei.com"):
        return {"trust_env": False, "verify": _system_tls()}
    return {}


def sync_client(url: str, timeout: float) -> httpx.Client:
    return httpx.Client(base_url=url, timeout=timeout, **outbound_options(url))


def async_client(url: str, timeout: float) -> httpx.AsyncClient:
    return httpx.AsyncClient(base_url=url, timeout=timeout, **outbound_options(url))


def upstream_client(base_url: str, timeout: float) -> httpx2.AsyncClient:
    return httpx2.AsyncClient(base_url=base_url, timeout=timeout, **outbound_options(base_url))


def textwise_client(url: str, timeout: float) -> httpx.AsyncClient:
    """Skip TLS verification only for production Textwise user lookups."""
    target = httpx.URL(url)
    if target.scheme == "https" and target.host == "xingyun.rnd.huawei.com" and target.port in (None, 443):
        return httpx.AsyncClient(base_url=url, timeout=timeout, trust_env=False, verify=False)
    return async_client(url, timeout)
