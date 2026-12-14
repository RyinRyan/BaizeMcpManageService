"""One ADS audit event per completed management API request."""

from contextvars import ContextVar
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


# AnyIO copies the context into worker threads. Mutate the per-request dict in place.
_current: ContextVar[dict | None] = ContextVar("audit_event", default=None)
FAILURES = {
    400: "业务校验失败",
    401: "未认证",
    403: "无操作权限",
    404: "对象不存在",
    409: "名称或资源冲突",
    422: "参数校验失败",
}


def set_operation_context(object_type, object_id, operation_type, operation_context) -> None:
    event = _current.get()
    if event is not None:
        event.update(
            object_type=object_type,
            object_id=str(object_id),
            operation_type=operation_type,
            operation_context=operation_context,
        )


def _business_fields(method, template, route, status):
    fields = dict(_current.get() or {})
    fields.setdefault("object_type", "应用API")
    fields.setdefault("object_id", f"{method} {template}")
    fields.setdefault("operation_type", SPECIAL_TYPES.get(route.name, TYPES[method]))
    detail = fields.get("operation_context", "")
    if status >= 400:
        detail += " " + FAILURES.get(status, "服务异常" if status >= 500 else "请求失败")
    fields["operation_context"] = detail.strip()
    return fields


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
    fields = _business_fields(method, template, route, status)
    detail = fields.pop("operation_context")
    log_operation(
        log_ID=uuid4().hex,
        operator_ip=client[0] if client else "-",
        operator=headers.get("x-user-id") or headers.get("x-app-id") or "-",
        operation_time=started,
        operation_end_time=_now(),
        **fields,
        operation_commands=COMMANDS[method],
        operation_context=f"{detail} {method} {scope['path']} HTTP {status} {elapsed:.2f}ms",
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
        token = _current.set({})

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
            try:
                _record(scope, started, (monotonic() - clock) * 1000, status)
            finally:
                _current.reset(token)
