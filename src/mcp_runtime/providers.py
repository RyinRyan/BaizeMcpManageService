"""Provider base class for MCP components that depend on the handling HTTP request."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from fastmcp.server.providers import Provider

from src.utils.common_logger import logger
from src.utils.telemetry import stage

if TYPE_CHECKING:
    from fastmcp.tools import Tool
    from fastmcp.utilities.versions import VersionSpec


class RequestScopedProvider(Provider):
    """Provider whose tools are resolved per request from headers and the request path.

    FastMCP evaluates every provider when the server starts, to find components eligible as
    background tasks. These providers own none and cannot be listed outside a request, so
    ``get_tasks`` answers without listing instead of failing with "No active HTTP request found".

    Inside a request, FastMCP degrades a failing provider to an empty result and logs only the
    summary line of the wrapped ExceptionGroup. The failure is logged here first with its
    complete traceback, then re-raised so that behaviour is unchanged.
    """

    async def get_tasks(self) -> Sequence[object]:
        """No background-task components: tools exist only inside a request."""
        return ()

    async def list_tools(self) -> Sequence[Tool]:
        try:
            with stage("provider.list"):
                return await super().list_tools()
        except Exception:
            logger.exception("{}: listing tools failed", type(self).__name__)
            raise

    async def get_tool(self, name: str, version: VersionSpec | None = None) -> Tool | None:
        try:
            with stage("provider.resolve"):
                return await super().get_tool(name, version)
        except Exception:
            logger.exception("{}: looking up tool {} failed", type(self).__name__, name)
            raise
