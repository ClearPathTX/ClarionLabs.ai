"""
CSRF Protection Middleware

Defense-in-depth for state-changing requests (POST, PUT, DELETE, PATCH):

1. **Origin/Referer validation** — rejects requests from unknown origins
2. **Custom header requirement** — requires X-Requested-With: XMLHttpRequest

Bearer-token APIs are inherently CSRF-resistant (browser doesn't auto-attach
Authorization headers), but these checks catch edge cases like CORS misconfig
and block simple cross-origin form submissions.
"""
from urllib.parse import urlparse

from loguru import logger
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.core.config import settings

# Methods that change state and need CSRF protection
_STATE_CHANGING_METHODS = {"POST", "PUT", "DELETE", "PATCH"}

# Path prefixes exempt from CSRF checks (public endpoints, webhooks, callbacks)
_EXEMPT_PATH_PREFIXES = (
    # Public auth — no session to protect
    "/auth/register",
    "/auth/login",
    "/auth/forgot-password",
    "/auth/validate-reset-token",
    "/auth/reset-password",
    "/saas/register",
    "/saas/login",
    "/saas/verify-email",
    "/saas/resend-verification",
    "/saas/demo-login",
    # Public legal endpoints — cookie consent works for unauthenticated visitors
    "/legal/cookie-consent",
    # Webhooks — called by external services, not browsers
    "/salesforce/",
    "/meta-leads-webhook/",
    "/meta-leads/webhook",
    "/meta-leads/sync-all",
    "/auto-dialer/webhook/",
    "/live-coach/webhook/",
    "/webhooks/ses",
    "/crm/ctm-lead-sync/webhook",
    # Mac Mini device agents — server-to-server with X-Device-Key auth, not browsers
    "/device/",
    # Twilio Voice SDK forensic breadcrumb. The browser fetch uses
    # `keepalive: true` (so the post survives page teardown when a rep
    # closes the tab mid-call), which strips the X-Requested-With header
    # in Chromium/WebKit. The endpoint is authenticated by Bearer token
    # and has no DB writes — only a log line — so CSRF protection isn't
    # adding value here. Without this exemption every Twilio lifecycle
    # event posts a 403 in the rep's console.
    "/auto-dialer/my/client-event",
    # Public website intake — unauthenticated form submissions from external websites
    "/website-intake/",
    # Infrastructure
    "/health",
    "/docs",
    "/openapi.json",
    "/metrics",
)


class CSRFProtectionMiddleware(BaseHTTPMiddleware):
    """
    Validates Origin header and requires X-Requested-With on state-changing requests.
    """

    async def dispatch(self, request: Request, call_next):
        if not settings.CSRF_ENABLED:
            return await call_next(request)

        # Only check state-changing methods
        if request.method not in _STATE_CHANGING_METHODS:
            return await call_next(request)

        # OPTIONS is handled by CORS middleware before we get here, but guard anyway
        if request.method == "OPTIONS":
            return await call_next(request)

        # Check exemptions
        path = request.url.path
        if self._is_exempt(path):
            return await call_next(request)

        # --- Check 1: X-Requested-With header ---
        requested_with = request.headers.get("x-requested-with", "").lower()
        if requested_with != "xmlhttprequest":
            logger.warning(
                f"CSRF blocked: missing X-Requested-With header | "
                f"method={request.method} path={path} "
                f"ip={request.client.host if request.client else 'unknown'}"
            )
            return JSONResponse(
                status_code=403,
                content={"detail": "Missing required X-Requested-With header"},
            )

        # --- Check 2: Origin / Referer validation ---
        origin = request.headers.get("origin")
        if not origin:
            # Fall back to Referer header
            referer = request.headers.get("referer")
            if referer:
                parsed = urlparse(referer)
                origin = f"{parsed.scheme}://{parsed.netloc}" if parsed.scheme and parsed.netloc else None

        if origin:
            # Validate against allowed origins
            allowed = settings.get_allowed_origins
            if "*" not in allowed and origin not in allowed:
                logger.warning(
                    f"CSRF blocked: disallowed origin | "
                    f"origin={origin} method={request.method} path={path} "
                    f"ip={request.client.host if request.client else 'unknown'}"
                )
                return JSONResponse(
                    status_code=403,
                    content={"detail": "Origin not allowed"},
                )
        # If no Origin/Referer: allow through — the X-Requested-With check above
        # already blocks simple form POSTs. Server-to-server calls (Celery, CLI,
        # health probes) typically don't send Origin.

        return await call_next(request)

    @staticmethod
    def _is_exempt(path: str) -> bool:
        """Check if the path is exempt from CSRF protection."""
        # Built-in exemptions
        for prefix in _EXEMPT_PATH_PREFIXES:
            if path.startswith(prefix):
                return True

        # User-configured additional exemptions
        extra = settings.CSRF_EXEMPT_PATHS
        if extra:
            for exempt in extra.split(","):
                exempt = exempt.strip()
                if exempt and path.startswith(exempt):
                    return True

        return False
