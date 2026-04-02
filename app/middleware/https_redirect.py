"""
HTTPS Redirect Middleware — defense-in-depth for production.

Redirects HTTP requests to HTTPS based on the X-Forwarded-Proto header
set by the ALB/nginx reverse proxy. Only active when ENVIRONMENT=production.

Architecture: Client → ALB (TLS termination) → nginx (port 80) → FastAPI.
The ALB normally handles HTTP→HTTPS redirect, but this middleware provides
a fallback in case the ALB rule is misconfigured or bypassed.
"""
from loguru import logger
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import RedirectResponse

from app.core.config import settings


class HTTPSRedirectMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        # Only enforce in production
        if settings.ENVIRONMENT != "production":
            return await call_next(request)

        # Check the original protocol from the reverse proxy
        forwarded_proto = request.headers.get("x-forwarded-proto", "https")

        if forwarded_proto == "http":
            # Build HTTPS URL preserving path and query string
            url = request.url
            redirect_url = url.replace(scheme="https")
            logger.warning(
                f"HTTPS redirect: {request.method} {url.path} "
                f"from {request.client.host if request.client else 'unknown'}"
            )
            return RedirectResponse(str(redirect_url), status_code=301)

        return await call_next(request)
