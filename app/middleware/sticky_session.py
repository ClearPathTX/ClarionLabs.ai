from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.services.auto_dialer_service import INSTANCE_ID


class StickySessionMiddleware(BaseHTTPMiddleware):
    """
    Sets the CLEARPATH_STICKY cookie so the ALB routes subsequent requests
    from the same client to the same ECS task. The ALB target group is
    configured with app_cookie stickiness on this cookie name.

    Without this middleware, the ALB never sees the cookie and round-robins
    requests across tasks — breaking the dialer's in-memory session state.
    """

    async def dispatch(self, request: Request, call_next) -> Response:
        response = await call_next(request)

        if "CLEARPATH_STICKY" not in request.cookies:
            response.set_cookie(
                key="CLEARPATH_STICKY",
                value=INSTANCE_ID,
                max_age=86400,
                httponly=True,
                secure=True,
                samesite="none",  # Required for cross-origin (api.clarionlabs.ai → www.clarionlabs.ai)
            )

        return response
