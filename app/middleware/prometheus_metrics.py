"""
Prometheus HTTP instrumentation middleware.

Records request duration, total count, and in-progress gauge for every
HTTP request.  Path segments that look like numeric IDs or UUIDs are
collapsed to ``{id}`` so Prometheus label cardinality stays bounded.

Only active when ``ENABLE_INTERNAL_METRICS=true`` — the middleware is
registered conditionally in ``app/main.py``.
"""

import re
import time

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from prometheus_client import Counter, Gauge, Histogram

# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------
REQUEST_DURATION = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["method", "endpoint", "status_code"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
)

REQUEST_COUNT = Counter(
    "http_requests_total",
    "Total HTTP requests",
    ["method", "endpoint", "status_code"],
)

IN_PROGRESS = Gauge(
    "http_requests_in_progress",
    "HTTP requests currently being processed",
    ["method"],
)

# ---------------------------------------------------------------------------
# Path normalisation — collapse IDs to {id}
# ---------------------------------------------------------------------------
_UUID_RE = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)
_NUMERIC_RE = re.compile(r"^\d+$")


def _normalise_path(path: str) -> str:
    """Replace numeric and UUID path segments with ``{id}``."""
    parts = path.split("/")
    normalised = []
    for part in parts:
        if _NUMERIC_RE.match(part) or _UUID_RE.match(part):
            normalised.append("{id}")
        else:
            normalised.append(part)
    return "/".join(normalised)


# ---------------------------------------------------------------------------
# Middleware
# ---------------------------------------------------------------------------
class PrometheusMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        method = request.method
        IN_PROGRESS.labels(method=method).inc()
        start = time.perf_counter()

        try:
            response = await call_next(request)
        except Exception:
            # Let the exception propagate; record as 500
            endpoint = _normalise_path(request.url.path)
            duration = time.perf_counter() - start
            REQUEST_DURATION.labels(method=method, endpoint=endpoint, status_code="500").observe(duration)
            REQUEST_COUNT.labels(method=method, endpoint=endpoint, status_code="500").inc()
            raise
        finally:
            IN_PROGRESS.labels(method=method).dec()

        endpoint = _normalise_path(request.url.path)
        status = str(response.status_code)
        duration = time.perf_counter() - start

        REQUEST_DURATION.labels(method=method, endpoint=endpoint, status_code=status).observe(duration)
        REQUEST_COUNT.labels(method=method, endpoint=endpoint, status_code=status).inc()

        return response
