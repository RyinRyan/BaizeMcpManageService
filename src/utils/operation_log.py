"""Write one operation log record for every management request that changes state."""

from json import JSONDecodeError, loads
from time import monotonic

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from src.utils.common_logger import log_operation

WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
# Only the message of a failed JSON response is kept; error responses of the management API are short.
ERROR_BODY_LIMIT = 16 * 1024


class OperationLog:
    """Log POST, PUT, PATCH and DELETE requests that matched a route of the application.

    One record is written after the request has been handled: who called which handler, on which
    path, with which status and how long it took. For a failed request the message of the JSON error
    response is included; an unhandled exception is recorded with its type.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] not in WRITE_METHODS:
            await self.app(scope, receive, send)
            return

        started = monotonic()
        status = None
        error_body = bytearray()

        async def observe_send(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            elif message["type"] == "http.response.body" and status is not None and status >= 400:
                if len(error_body) < ERROR_BODY_LIMIT:
                    error_body.extend(message.get("body", b"")[:ERROR_BODY_LIMIT - len(error_body)])
            await send(message)

        try:
            await self.app(scope, receive, observe_send)
        except Exception as exc:
            # Starlette's outermost error handler turns this into a 500 response after the exception
            # passed this middleware, so only the exception type is known here.
            status, error = 500, type(exc).__name__
            raise
        else:
            error = _error_message(error_body)
        finally:
            # The router stores the matched route in the scope while the request was handled.
            # scope["path"] is the path as the client sent it, including the service context path.
            route = scope.get("route")
            if route is not None:
                log_operation(operator=Headers(scope=scope).get("x-user-id", "-"), action=route.name,
                              method=scope["method"], path=scope["path"],
                              status=status, duration_ms=round((monotonic() - started) * 1000, 2),
                              error=error)


def _error_message(body: bytearray) -> str | None:
    try:
        payload = loads(bytes(body))
    except (UnicodeDecodeError, JSONDecodeError):
        return None
    message = payload.get("message") if isinstance(payload, dict) else None
    return str(message) if message is not None else None
