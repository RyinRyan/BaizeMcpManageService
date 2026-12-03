"""Select proxy and TLS settings for outbound HTTP clients."""
import ipaddress
import ssl
from functools import lru_cache
from urllib.parse import urlsplit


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
