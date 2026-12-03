"""HTTP client for published market tool upstreams."""
from src.utils.outbound import outbound_options


def upstream_client(base_url, timeout):
    import httpx2

    return httpx2.AsyncClient(base_url=base_url, timeout=timeout, **outbound_options(base_url))
