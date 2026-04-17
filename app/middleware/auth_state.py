"""
Authentication State Middleware

Sets request.state.user_id early in the request lifecycle so that other
middleware (like activity tracking) can access it.

Sliding-window renewal for SaaS tokens:
  - This middleware does NOT mint renewal tokens. It only emits the
    X-New-Access-Token header if the auth dependency (get_current_user)
    has already verified the caller and flagged the request for renewal.
    That ensures renewals go through every auth check — revocation,
    tokens_invalidated_at, blacklist, is_active, absolute session cap —
    instead of being issued based on JWT signature + expiry alone.

This middleware does NOT enforce authentication. The actual enforcement
is done by route dependencies.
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
    Extracts user_id from JWT and stores on request.state so downstream
    middleware can read it without re-decoding.

    For SaaS sliding-window renewal, emits X-New-Access-Token only when the
    auth dependency has set request.state.renew_saas_token = True.
    """

    async def dispatch(self, request: Request, call_next):
        request.state.user_id = None
        request.state.jwt_payload = None
        request.state.renew_saas_token = False
        request.state.renew_saas_new_token = None
        request.state.renew_saas_expires_in = None

        auth_header = request.headers.get("authorization")
        if auth_header and auth_header.startswith("Bearer "):
            token = auth_header[7:]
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
                # Let the auth dependency surface the error.
                logger.debug(f"AuthStateMiddleware: Invalid token - {e}")
            except Exception as e:
                logger.warning(f"AuthStateMiddleware: Unexpected error - {e}")

        response = await call_next(request)

        # Emit renewal header only if get_current_user vouched for this request.
        if getattr(request.state, "renew_saas_token", False):
            new_token = getattr(request.state, "renew_saas_new_token", None)
            expires_in = getattr(request.state, "renew_saas_expires_in", None)
            if new_token:
                response.headers["X-New-Access-Token"] = new_token
                if expires_in is not None:
                    response.headers["X-Token-Expires-In"] = str(expires_in)

        return response
