"""
Sentry SDK initialization for FastAPI backend and Celery workers.

HIPAA-safe: PII is stripped via before_send callback. Request bodies,
cookies, and authorization headers are removed before events leave
the process.

No-ops gracefully when SENTRY_DSN is not set.
"""

import sentry_sdk
from sentry_sdk.integrations.fastapi import FastApiIntegration
from sentry_sdk.integrations.celery import CeleryIntegration
from sentry_sdk.integrations.sqlalchemy import SqlalchemyIntegration
from sentry_sdk.integrations.loguru import LoguruIntegration
from loguru import logger


# -------------------------------------------------------------------------
# PHI / PII scrubber — runs before every event is sent to Sentry
# -------------------------------------------------------------------------
_SENSITIVE_HEADERS = frozenset({
    "authorization", "cookie", "set-cookie", "x-api-key",
    "x-forwarded-for", "x-real-ip",
})


def _scrub_event(event, hint):
    """Strip request bodies, cookies, and PHI-adjacent data."""
    request = event.get("request")
    if request:
        # Remove request body entirely (may contain PHI)
        request.pop("data", None)
        request.pop("body", None)
        # Scrub sensitive headers
        headers = request.get("headers", {})
        if isinstance(headers, dict):
            for key in list(headers.keys()):
                if key.lower() in _SENSITIVE_HEADERS:
                    headers[key] = "[Filtered]"
        # Remove cookies
        request.pop("cookies", None)

    # Scrub user data (never send PII)
    user = event.get("user")
    if user:
        user.pop("email", None)
        user.pop("username", None)
        user.pop("ip_address", None)

    return event


# -------------------------------------------------------------------------
# Init
# -------------------------------------------------------------------------
def init_sentry():
    """
    Initialize Sentry SDK if SENTRY_DSN is configured.

    Safe to call multiple times — sentry_sdk handles deduplication internally.
    Call from app/main.py (before FastAPI creation) and app/workers/celery_app.py.
    """
    from app.core.config import settings

    if not settings.SENTRY_DSN:
        logger.debug("Sentry DSN not configured — skipping initialization")
        return

    sentry_sdk.init(
        dsn=settings.SENTRY_DSN,
        environment=settings.ENVIRONMENT,
        release=settings.APP_VERSION,
        traces_sample_rate=settings.SENTRY_TRACES_SAMPLE_RATE,
        profiles_sample_rate=settings.SENTRY_PROFILES_SAMPLE_RATE,
        send_default_pii=False,
        before_send=_scrub_event,
        integrations=[
            FastApiIntegration(),
            CeleryIntegration(),
            SqlalchemyIntegration(),
            LoguruIntegration(),
        ],
    )
    logger.info(f"Sentry initialized (env={settings.ENVIRONMENT})")
