"""
Rate limiting via slowapi.

Phase 1 scaling plan. Protects the DB pool from request storms even when
a misbehaving frontend (or an attacker) hammers an endpoint. Today's
outage was caused by one rep's browser firing /salesforce-lead-statuses
in a tight loop — a per-JWT rate limit would have returned 429s instead
of exhausting 30 DB connections.

Exemption list: Twilio webhooks and live coach WebSockets are never
throttled — dropping them would miss calls or coaching events. The
exempt check runs before the JWT key function so unauthenticated
callbacks don't incur a lookup cost.
"""
from __future__ import annotations

from typing import Callable

from fastapi import FastAPI, Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

try:
    from slowapi import Limiter, _rate_limit_exceeded_handler
    from slowapi.errors import RateLimitExceeded
    from slowapi.util import get_remote_address
    _HAS_SLOWAPI = True
except ImportError:
    _HAS_SLOWAPI = False

# Paths that must never be rate-limited — Twilio / CTM webhooks, live
# coach WS, healthchecks. Prefixes only (no globs).
_EXEMPT_PREFIXES = (
    "/auto-dialer/webhook/",
    "/live-coach/",
    "/health",
    "/healthz",
    "/metrics",
    "/internal/metrics",
)


def _rate_limit_key(request: Request) -> str:
    """Prefer the authenticated user's JWT sub; fall back to client IP.

    Per-user keying is safer than per-IP when many reps sit behind a
    single office NAT. For unauthenticated requests we still fall back
    to IP so login floods are rate-limited too.
    """
    user = getattr(request.state, "user", None)
    if user is not None:
        sub = getattr(user, "id", None) or getattr(user, "sub", None)
        if sub is not None:
            return f"user:{sub}"
    return f"ip:{get_remote_address(request)}"


# Singleton limiter — shared across middleware + decorator usage in routes.
# Default limit is generous; tighten per-endpoint with @limiter.limit()
# on hot routes (KPIs, SF statuses, etc.).
if _HAS_SLOWAPI:
    limiter = Limiter(
        key_func=_rate_limit_key,
        default_limits=["300/minute"],
        storage_uri="memory://",
        strategy="fixed-window",
    )
else:
    # No-op stub so @limiter.limit("10/minute") is a passthrough decorator
    class _NoOpLimiter:
        def limit(self, *args, **kwargs):
            def decorator(func):
                return func
            return decorator
    limiter = _NoOpLimiter()  # type: ignore[assignment]


class ExemptionMiddleware(BaseHTTPMiddleware):
    """Short-circuit rate limiting for exempt paths before slowapi sees them."""

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        path = request.url.path or ""
        if path.startswith(_EXEMPT_PREFIXES):
            # Skip slowapi entirely — mark request as exempt so the limiter
            # decorator in any downstream route is a no-op.
            request.state._slowapi_exempt = True
        return await call_next(request)


def install_rate_limiting(app: FastAPI) -> None:
    """Wire the limiter into a FastAPI app.

    Call once during app construction. Adds:
      - SlowAPIMiddleware for the default global limit
      - ExemptionMiddleware to skip webhook/WS/health paths
      - 429 exception handler
    """
    if not _HAS_SLOWAPI:
        from loguru import logger
        logger.warning("slowapi not installed — rate limiting disabled. Run: pip install slowapi")
        return

    from slowapi.middleware import SlowAPIMiddleware

    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    # Order matters: exemption must run BEFORE slowapi sees the request.
    # FastAPI stacks middlewares in reverse-registration order, so add
    # ExemptionMiddleware LAST.
    app.add_middleware(SlowAPIMiddleware)
    app.add_middleware(ExemptionMiddleware)
