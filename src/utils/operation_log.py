"""One ADS audit event per completed management API request."""
from datetime import datetime
from time import monotonic
from uuid import uuid4

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from src.utils.common_logger import log_operation
from src.utils.constants import TZ_UTC_8

COMMANDS = {"GET": "查", "POST": "增", "PUT": "改", "PATCH": "改", "DELETE": "删"}
TYPES = {"GET": "查询", "POST": "新增", "PUT": "修改", "PATCH": "修改", "DELETE": "删除"}
SPECIAL_TYPES = {"import_tools_from_spec": "导入", "create_server": "创建"}


def _now() -> str:
    return datetime.now(TZ_UTC_8).isoformat(timespec="milliseconds")


def _record(scope, started, elapsed, status):
    route = scope.get("route")
    method = scope["method"]
    path = scope["path"].removeprefix(scope.get("root_path", ""))
    if method not in (getattr(route, "methods", None) or ()):
        return
    prefix = path.split("/", 2)[1] if path.startswith("/") else ""
    if prefix not in {"api_mkt", "bz_router", "mcp_mkt"}:
        return
    # FastAPI may keep the include_router prefix separate from the route template.
    template = route.path if route.path.startswith(f"/{prefix}/") else f"/{prefix}{route.path}"
    headers = Headers(scope=scope)
    client = scope.get("client")
    log_operation(
        log_ID=uuid4().hex, operator_ip=client[0] if client else "-",
        operator=headers.get("x-user-id") or headers.get("x-app-id") or "-",
        operation_time=started, operation_end_time=_now(),
        object_type="应用API", object_id=f"{method} {template}",
        operation_type=SPECIAL_TYPES.get(route.name, TYPES[method]),
        operation_commands=COMMANDS[method],
        operation_context=f"{method} {scope['path']} HTTP {status} {elapsed:.2f}ms",
        operation_result="成功" if 200 <= status < 300 else "失败",
        log_print_time=_now(),
    )


class OperationLog:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] not in COMMANDS:
            await self.app(scope, receive, send)
            return

        started, clock = _now(), monotonic()
        status = 500

        async def observe_send(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, observe_send)
        except BaseException:
            status = 500
            raise
        finally:
            _record(scope, started, (monotonic() - clock) * 1000, status)
