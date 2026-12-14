"""Record HTTP request diagnostics without consuming the ASGI request stream."""

import asyncio
import json
import os
import tempfile
from datetime import datetime
from pathlib import Path
from time import monotonic
from urllib.parse import parse_qsl
from uuid import uuid4

from opentelemetry.trace import SpanKind, StatusCode
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from src.utils.common_logger import logger
from src.utils.constants import TZ_UTC_8
from src.utils.telemetry import HTTP, IN_FLIGHT, TRACER

MAX_BODY_BYTES = 64 * 1024
ERROR_DIRECTORY = Path("logs/request-errors")
DIAGNOSTIC_HEADERS = ("x-user-id", "x-app-id")
SENSITIVE_KEYS = (
    "authorization",
    "cookie",
    "password",
    "passwd",
    "secret",
    "apikey",
    "token",
    "credential",
    "privatekey",
)


def _sensitive(key: str) -> bool:
    normalized = "".join(character for character in key.lower() if character.isalnum())
    return any(marker in normalized for marker in SENSITIVE_KEYS)


def _redact(value: object) -> object:
    if isinstance(value, dict):
        return {key: "[REDACTED]" if _sensitive(key) else _redact(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_redact(item) for item in value]
    return value


def _form_parameters(raw: bytes | bytearray) -> list[tuple[str, str]]:
    return [
        (key, "[REDACTED]" if _sensitive(key) else value)
        for key, value in parse_qsl(raw.decode("utf-8", errors="replace"), keep_blank_values=True)
    ]


def _write_failure(directory: Path, record: dict) -> None:
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = directory / f"{record['request_id']}.json"
    stream = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=directory, delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            json.dump(record, stream, ensure_ascii=True, indent=2)
            stream.write("\n")
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


class RequestDiagnostics:
    def __init__(self, app: ASGIApp, error_directory: Path = ERROR_DIRECTORY, *, debug: bool = True) -> None:
        self.debug = debug
        self.app = app
        self.error_directory = error_directory

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        carrier = {"traceparent": Headers(scope=scope).get("traceparent", "")}
        parent = TraceContextTextMapPropagator().extract(carrier)
        with (
            IN_FLIGHT.track_inprogress(),
            TRACER.start_as_current_span(
                "http.request",
                context=parent,
                kind=SpanKind.SERVER,
                record_exception=False,
                set_status_on_exception=False,
            ) as span,
        ):
            await self._observe(scope, receive, send, span)

    async def _observe(self, scope, receive, send, span):
        started = monotonic()
        headers = Headers(scope=scope)
        record = {
            "request_id": uuid4().hex,
            "trace_id": f"{span.get_span_context().trace_id:032x}",
            "time": datetime.now(TZ_UTC_8).isoformat(timespec="milliseconds"),
            "method": scope["method"],
            "path": scope["path"],
            "headers": {name: headers[name] for name in DIAGNOSTIC_HEADERS if name in headers},
        }
        observe_receive, capture_parameters = _body_observer(receive, headers, record)
        status_code = None
        exception_type = None

        def capture() -> None:
            if "query" not in record:
                record["query"] = _form_parameters(scope.get("query_string", b""))
                capture_parameters()

        def debug_request() -> None:
            if not self.debug:
                return
            capture()
            logger.debug("HTTP request {}", json.dumps(record, ensure_ascii=True))

        async def observe_send(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                message = {**message, "headers": list(message.get("headers", []))}
                message["headers"].append((b"x-request-id", record["request_id"].encode()))
                message["headers"].append((b"x-trace-id", record["trace_id"].encode()))
                debug_request()
            await send(message)

        try:
            await self.app(scope, observe_receive, observe_send)
        except Exception as exc:
            exception_type = type(exc).__name__
            raise
        finally:
            method = scope["method"]
            if method not in {"GET", "HEAD", "POST", "PUT", "DELETE", "OPTIONS", "PATCH"}:
                method = "OTHER"
            code = 500 if exception_type else status_code or 500
            HTTP.labels(method, str(code)).observe(monotonic() - started)
            span.set_attribute("http.response.status_code", code)
            if code >= 500:
                span.set_status(StatusCode.ERROR)
            if status_code is None:
                debug_request()
            if exception_type is not None or (status_code is not None and status_code >= 400):
                capture()
                record.update(
                    status_code=status_code if status_code is not None else 500,
                    exception_type=exception_type,
                    duration_ms=round((monotonic() - started) * 1000, 2),
                )
                try:
                    await asyncio.to_thread(_write_failure, self.error_directory, record)
                except OSError:
                    logger.exception("Failed to write HTTP request error record {}", record["request_id"])


def _body_observer(receive, headers, record):
    content_type = headers.get("content-type", "").split(";", 1)[0].strip().lower()
    is_json = content_type == "application/json" or content_type.endswith("+json")
    is_form = content_type == "application/x-www-form-urlencoded"
    body = bytearray()
    complete = False
    oversized = False

    async def observe_receive() -> Message:
        nonlocal complete, oversized
        message = await receive()
        if message["type"] == "http.request":
            complete = not message.get("more_body", False)
            if (is_json or is_form) and not oversized:
                chunk = message.get("body", b"")
                if len(body) + len(chunk) > MAX_BODY_BYTES:
                    oversized = True
                    body.clear()
                else:
                    body.extend(chunk)
        return message

    def capture_parameters():
        if oversized:
            record["body_capture"] = "size_limit"
        elif not (is_json or is_form):
            record["body_capture"] = "unsupported_content_type" if content_type else "no_content_type"
        elif not complete:
            record["body_capture"] = "not_fully_read"
        elif body:
            try:
                record["body"] = _redact(json.loads(body)) if is_json else _form_parameters(body)
            except (ValueError, RecursionError):
                record["body_capture"] = "invalid_body"

    return observe_receive, capture_parameters
