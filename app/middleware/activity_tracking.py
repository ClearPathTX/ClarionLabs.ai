"""
Activity Tracking Middleware

Captures request metadata for:
- Real-time presence tracking (Redis)
- Usage analytics logging (PostgreSQL via Celery)
- Rate limiting enforcement
- Security monitoring
"""
import asyncio
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Optional, Set
from loguru import logger

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response, JSONResponse

from app.services.activity_service import (
    ActivityService,
    check_rate_limit,
    update_presence,
)
from app.services.security_service import SecurityService, is_ip_blocked
from app.workers.activity_tasks import queue_activity_for_batch_insert


# Endpoints to exclude from tracking (health checks, static files, etc.)
EXCLUDED_ENDPOINTS: Set[str] = {
    "/",
    "/health",
    "/docs",
    "/redoc",
    "/openapi.json",
    "/favicon.ico",
}

# Endpoints with stricter rate limits
AUTH_ENDPOINTS: Set[str] = {
    "/auth/login",
    "/auth/register",
    "/auth/forgot-password",
}

# Rate limit configurations
RATE_LIMITS = {
    "auth_login": {"limit": 5, "window": 60},            # 5 attempts per minute
    "auth_register": {"limit": 3, "window": 60},         # 3 per minute
    "auth_forgot_password": {"limit": 3, "window": 900}, # 3 per 15 min per email
    "webhook": {"limit": 60, "window": 60},              # 60 per minute per IP
    "authenticated": {"limit": 100, "window": 60},       # 100 per minute
    "unauthenticated": {"limit": 30, "window": 60},      # 30 per minute
}

# Thread pool for fire-and-forget post-response Redis operations
_post_response_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="activity")


class ActivityTrackingMiddleware(BaseHTTPMiddleware):
    """
    Middleware for tracking user activity, enforcing rate limits,
    and managing real-time presence.
    """

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        # Skip excluded endpoints
        path = request.url.path
        if path in EXCLUDED_ENDPOINTS or path.startswith("/docs") or path.startswith("/static"):
            return await call_next(request)

        start_time = time.time()
        ip_address = self._get_client_ip(request)
        user_agent = request.headers.get("user-agent", "")

        # Check if IP is blocked — only block auth endpoints, not all traffic.
        # This prevents shared office IPs from losing access to the entire app
        # when one user fat-fingers their password.
        if path in AUTH_ENDPOINTS:
            blocked, reason = is_ip_blocked(ip_address)
            if blocked:
                logger.warning(f"Blocked auth request from {ip_address}: {reason}")
                return JSONResponse(
                    status_code=403,
                    content={"detail": f"Access denied: {reason}"}
                )

        # Check rate limits
        rate_limited, response = await self._check_rate_limits(
            request, ip_address, path
        )
        if rate_limited:
            return response

        # Process the request
        response = await call_next(request)

        # Calculate response time
        response_time_ms = int((time.time() - start_time) * 1000)

        # Get user_id from request state (set by auth dependency)
        user_id = getattr(request.state, "user_id", None)

        # Fire-and-forget: post-response tracking in background thread
        # IP blocking and rate limiting above MUST stay synchronous (they gate the request).
        def _post_response_tracking():
            try:
                if user_id:
                    update_presence(user_id, path, ip_address)

                self._queue_activity(
                    user_id=user_id,
                    endpoint=path,
                    method=request.method,
                    status_code=response.status_code,
                    response_time_ms=response_time_ms,
                    ip_address=ip_address,
                    user_agent=user_agent,
                )

                ActivityService.increment_daily_stats()
                if user_id:
                    ActivityService.track_unique_user(user_id)
            except Exception as e:
                logger.warning(f"Post-response tracking error: {e}")

        asyncio.get_event_loop().run_in_executor(_post_response_executor, _post_response_tracking)

        return response

    def _get_client_ip(self, request: Request) -> str:
        """Extract client IP, accounting for proxies"""
        # Check X-Forwarded-For header (from nginx/load balancer)
        forwarded_for = request.headers.get("x-forwarded-for")
        if forwarded_for:
            # Get first IP in chain (original client)
            return forwarded_for.split(",")[0].strip()

        # Check X-Real-IP header
        real_ip = request.headers.get("x-real-ip")
        if real_ip:
            return real_ip

        # Fall back to direct client IP
        if request.client:
            return request.client.host

        return "unknown"

    async def _check_rate_limits(
        self,
        request: Request,
        ip_address: str,
        path: str,
    ) -> tuple[bool, Optional[Response]]:
        """
        Check rate limits based on endpoint and authentication status.

        Returns:
            Tuple of (is_rate_limited, response_if_limited)
        """
        # Special handling for auth endpoints
        if path == "/auth/login":
            config = RATE_LIMITS["auth_login"]
            is_allowed, count = check_rate_limit(
                ip_address, "auth_login", config["limit"], config["window"]
            )
            if not is_allowed:
                logger.warning(f"Rate limit exceeded for login from {ip_address}: {count} attempts")
                return True, JSONResponse(
                    status_code=429,
                    content={
                        "detail": "Too many login attempts. Please try again later.",
                        "retry_after_seconds": config["window"],
                    },
                    headers={"Retry-After": str(config["window"])},
                )

        elif path == "/auth/register":
            config = RATE_LIMITS["auth_register"]
            is_allowed, count = check_rate_limit(
                ip_address, "auth_register", config["limit"], config["window"]
            )
            if not is_allowed:
                return True, JSONResponse(
                    status_code=429,
                    content={
                        "detail": "Too many registration attempts. Please try again later.",
                        "retry_after_seconds": config["window"],
                    },
                    headers={"Retry-After": str(config["window"])},
                )

        elif path == "/auth/forgot-password":
            config = RATE_LIMITS["auth_forgot_password"]
            # Email-based rate limiting: extract email from request body
            identifier = ip_address  # fallback to IP
            try:
                body = await request.body()
                if body:
                    import json
                    data = json.loads(body)
                    email = data.get("email", "").lower().strip()
                    if email:
                        identifier = f"email:{email}"
            except Exception:
                pass  # Fall back to IP-based limiting

            is_allowed, count = check_rate_limit(
                identifier, "auth_forgot_password", config["limit"], config["window"]
            )
            if not is_allowed:
                logger.warning(f"Rate limit exceeded for forgot-password from {identifier}: {count} attempts")
                return True, JSONResponse(
                    status_code=429,
                    content={
                        "detail": "Too many password reset requests. Please try again later.",
                        "retry_after_seconds": config["window"],
                    },
                    headers={"Retry-After": str(config["window"])},
                )

        # Webhook rate limiting
        elif "/webhook/" in path or path.endswith("/webhook"):
            config = RATE_LIMITS["webhook"]
            is_allowed, count = check_rate_limit(
                ip_address, "webhook", config["limit"], config["window"]
            )
            if not is_allowed:
                logger.warning(f"Rate limit exceeded for webhook from {ip_address}: {count} requests/min")
                return True, JSONResponse(
                    status_code=429,
                    content={
                        "detail": "Too many webhook requests. Please slow down.",
                        "retry_after_seconds": config["window"],
                    },
                    headers={"Retry-After": str(config["window"])},
                )

        # General API rate limiting
        elif path.startswith("/api") or path.startswith("/auth"):
            # Check if user is authenticated (will be set by auth middleware)
            user_id = getattr(request.state, "user_id", None)

            if user_id:
                config = RATE_LIMITS["authenticated"]
                identifier = f"user:{user_id}"
            else:
                config = RATE_LIMITS["unauthenticated"]
                identifier = ip_address

            is_allowed, count = check_rate_limit(
                identifier, "global", config["limit"], config["window"]
            )

            if not is_allowed:
                logger.warning(f"Rate limit exceeded for {identifier}: {count} requests/min")
                return True, JSONResponse(
                    status_code=429,
                    content={
                        "detail": "Too many requests. Please slow down.",
                        "retry_after_seconds": config["window"],
                    },
                    headers={"Retry-After": str(config["window"])},
                )

        return False, None

    def _queue_activity(
        self,
        user_id: Optional[int],
        endpoint: str,
        method: str,
        status_code: int,
        response_time_ms: int,
        ip_address: str,
        user_agent: str,
    ) -> None:
        """Queue activity data for batch insertion"""
        try:
            activity_data = {
                "user_id": user_id,
                "endpoint": endpoint,
                "method": method,
                "status_code": status_code,
                "response_time_ms": response_time_ms,
                "ip_address": ip_address,
                "user_agent": user_agent[:500] if user_agent else None,
            }

            # Extract resource info from path if applicable
            resource_type, resource_id = self._extract_resource_info(endpoint)
            if resource_type:
                activity_data["resource_type"] = resource_type
                activity_data["resource_id"] = resource_id

            queue_activity_for_batch_insert(activity_data)

        except Exception as e:
            # Don't fail the request if logging fails
            logger.warning(f"Failed to queue activity: {e}")

    def _extract_resource_info(self, path: str) -> tuple[Optional[str], Optional[str]]:
        """
        Extract resource type and ID from path.

        Examples:
            /conversations/123 -> ('conversation', '123')
            /crm/leads/456 -> ('lead', '456')
            /campaigns/789/details -> ('campaign', '789')
        """
        parts = path.strip("/").split("/")

        # Resource type mappings
        resource_types = {
            "conversations": "conversation",
            "leads": "lead",
            "campaigns": "campaign",
            "tasks": "task",
            "websites": "website",
            "recommendations": "recommendation",
        }

        for i, part in enumerate(parts):
            if part in resource_types and i + 1 < len(parts):
                resource_id = parts[i + 1]
                # Check if next part looks like an ID (numeric or UUID-like)
                if resource_id.isdigit() or len(resource_id) == 36:
                    return resource_types[part], resource_id

        return None, None
