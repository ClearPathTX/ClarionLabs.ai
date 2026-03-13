"""
Environment-aware configuration for load tests.

Reads env vars to switch between local and staging targets.
All performance thresholds from the ClickUp task are defined here.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

# Find .env from project root (3 levels up from this file)
_env_path = Path(__file__).resolve().parents[3] / ".env"
load_dotenv(_env_path)


class LoadTestConfig:
    """Central configuration for load test environments."""

    # Target environment: "local" or "staging"
    TARGET_ENV = os.getenv("LOAD_TEST_ENV", "local")

    # Base URLs
    LOCAL_BASE_URL = os.getenv("LOAD_TEST_LOCAL_URL", "http://localhost:8000")
    STAGING_BASE_URL = os.getenv(
        "LOAD_TEST_STAGING_URL", "https://api-staging.clarionlabs.ai"
    )

    @classmethod
    def get_base_url(cls) -> str:
        if cls.TARGET_ENV == "staging":
            return cls.STAGING_BASE_URL
        return cls.LOCAL_BASE_URL

    # Authentication credentials (from env vars, never hardcoded)
    TEST_USER_EMAIL = os.getenv("LOAD_TEST_USER_EMAIL", "loadtest@clarionlabs.ai")
    TEST_USER_PASSWORD = os.getenv("LOAD_TEST_USER_PASSWORD", "")

    # API key for webhook endpoints (no JWT)
    API_KEY = os.getenv("LOAD_TEST_API_KEY", "")

    # Performance thresholds (milliseconds)
    P95_API_THRESHOLD_MS = 500
    DASHBOARD_LOAD_THRESHOLD_MS = 2000
    AI_ANALYST_THRESHOLD_MS = 10000
    WEBHOOK_PROCESSING_THRESHOLD_MS = 1000

    # Infrastructure metrics thresholds
    DB_POOL_EXHAUSTION_WARNING_PCT = 80
    REDIS_HIT_RATE_WARNING_PCT = 90
    CELERY_QUEUE_DEPTH_WARNING = 50

    # Concurrency targets
    DASHBOARD_USERS = 100
    AI_ANALYST_USERS = 50
    WEBHOOK_EVENTS_PER_MINUTE = 500
    CRM_QUERIES = 1000
    MESSENGER_USERS = 200