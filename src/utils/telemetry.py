"""Low-cardinality process metrics and trace spans without payloads or credentials."""

from collections.abc import Iterator
from contextlib import contextmanager
from time import monotonic

from opentelemetry import trace
from opentelemetry.sdk.trace import SpanProcessor, TracerProvider
from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram

from src.utils.common_logger import logger


class TraceLog(SpanProcessor):
    def on_end(self, span) -> None:
        if span.context is None or span.end_time is None or span.start_time is None:
            return
        parent = span.parent.span_id if span.parent else 0
        logger.debug(
            "trace={:032x} span={:016x} parent={:016x} operation={} status={} duration_ms={:.2f}",
            span.context.trace_id,
            span.context.span_id,
            parent,
            span.name,
            span.status.status_code.name,
            (span.end_time - span.start_time) / 1e6,
        )


_provider = trace.get_tracer_provider()
if not isinstance(_provider, TracerProvider):
    _provider = TracerProvider()
    _provider.add_span_processor(TraceLog())
TRACER = _provider.get_tracer("baize.mcp")
REGISTRY = CollectorRegistry()
HTTP = Histogram("http_request_duration_seconds", "HTTP duration", ["method", "status"], registry=REGISTRY)
IN_FLIGHT = Gauge("http_requests_in_flight", "Active HTTP requests", registry=REGISTRY)
STAGES = Histogram("baize_stage_duration_seconds", "Service stage duration", ["stage", "result"], registry=REGISTRY)
CACHE = Counter("tool_cache_operations", "Compiled definition lookups", ["result"], registry=REGISTRY)
QUEUE = Gauge("usage_queue_depth", "Queued usage events", registry=REGISTRY)
DROPS = Counter("usage_events_dropped", "Lost usage events", ["reason"], registry=REGISTRY)
DB_WAIT = Histogram("db_pool_wait_seconds", "Connection checkout including pre-ping", registry=REGISTRY)
DB_TIMEOUT = Counter("db_pool_timeout", "Pool wait timeouts", registry=REGISTRY)
DB_ACTIVE = Gauge("db_pool_checked_out", "Borrowed connections", registry=REGISTRY)
DB_QUERY = Histogram("db_query_duration_seconds", "Cursor execution time", registry=REGISTRY)
JOB_SUCCESS = Gauge("job_last_success_timestamp_seconds", "Last successful account migration", registry=REGISTRY)


@contextmanager
def stage(name: str) -> Iterator[trace.Span]:
    start = monotonic()
    with TRACER.start_as_current_span(name, record_exception=False, set_status_on_exception=False) as span:
        result = "success"
        try:
            yield span
        except BaseException:
            result = "error"
            span.set_status(trace.StatusCode.ERROR)
            raise
        finally:
            STAGES.labels(name, result).observe(monotonic() - start)
