"""HTTP client for published market tool upstreams.

Remote upstreams keep honouring environment proxies (HTTP_PROXY, HTTPS_PROXY, NO_PROXY and, on
Windows, the system proxy). Loopback upstreams never do: a proxy cannot reach the caller's own
127.0.0.1, so routing a loopback address through it only yields gateway errors.
"""
import ipaddress
from urllib.parse import urlsplit


def is_loopback(url) -> bool:
    """Return True when ``url`` addresses the local machine (127.0.0.0/8, ::1, localhost)."""
    host = (urlsplit(url if isinstance(url, str) else str(url)).hostname or "").lower()
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def upstream_client(base_url, timeout):
    """Build the httpx2 client that calls a published tool's upstream.

    For a loopback ``base_url`` the client ignores environment proxies and CA overrides, so a
    co-located or test upstream is reached directly even on a host with a corporate proxy.
    TLS for those addresses still uses the system trust store.
    """
    import httpx2

    return httpx2.AsyncClient(base_url=base_url, timeout=timeout, trust_env=not is_loopback(base_url))
