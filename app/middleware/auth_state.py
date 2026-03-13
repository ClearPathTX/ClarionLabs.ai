"""
Authentication State Middleware

Sets request.state.user_id early in the request lifecycle
so that other middleware (like activity tracking) can access it.

This middleware does NOT enforce authentication - it just extracts the user_id
from the JWT token if present. The actual auth enforcement is done by route dependencies.
"""
from loguru import logger
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from jose import JWTError, jwt

# JWT Configuration - Import from security.py to ensure consistent validation
# SECURITY: If SECRET_KEY is misconfigured, security.py will fail at import time
from app.core.security import SECRET_KEY, ALGORITHM


class AuthStateMiddleware(BaseHTTPMiddleware):
    """
    Middleware that extracts user_id from JWT token and sets it in request.state.

    This allows other middleware (like ActivityTrackingMiddleware) to know
    which user is making the request without having to decode the token themselves.
    """

    async def dispatch(self, request: Request, call_next):
        # Initialize user_id and cached JWT payload as None
        request.state.user_id = None
        request.state.jwt_payload = None

        # Try to extract user_id from Authorization header
        auth_header = request.headers.get("authorization")
        if auth_header and auth_header.startswith("Bearer "):
            token = auth_header[7:]  # Remove "Bearer " prefix
            try:
                payload = jwt.decode(
                    token,
                    SECRET_KEY,
                    algorithms=[ALGORITHM],
                    options={"verify_sub": False}
                )
                user_id = payload.get("sub")
                if user_id is not None:
                    request.state.user_id = user_id
                    request.state.jwt_payload = payload
                    logger.debug(f"AuthStateMiddleware: Set user_id={user_id}")
            except JWTError as e:
                # Token is invalid, but we don't block - let auth dependency handle it
                logger.debug(f"AuthStateMiddleware: Invalid token - {e}")
            except Exception as e:
                logger.warning(f"AuthStateMiddleware: Unexpected error - {e}")

        return await call_next(request)
