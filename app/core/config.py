import os
from typing import Optional, Dict

from pydantic_settings import BaseSettings
from dotenv import load_dotenv

# Load .env.local first (for local development), then .env (for production)
# This allows local development without modifying production .env
load_dotenv('.env.local', override=True)
load_dotenv('.env')

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

class Settings(BaseSettings):
    API_V1_STR: str = "/api/v1"
    PROJECT_NAME: str = "ClearPath ML Analytics"

    # Consolidated Database (clarion_postgres) - All tables in one database
    POSTGRES_SERVER: str = os.getenv("POSTGRES_SERVER", "clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com")
    POSTGRES_USER: str = os.getenv("POSTGRES_USER", "postgres")
    POSTGRES_PASSWORD: str = os.getenv("POSTGRES_PASSWORD")
    POSTGRES_DB: str = os.getenv("POSTGRES_DB", "clarion_postgres")
    POSTGRES_PORT: str = os.getenv("POSTGRES_PORT", "5432")

    # Standalone CRM Database (clarion_crm) - Normalized CRM tables only
    CRM_POSTGRES_SERVER: str = os.getenv("CRM_POSTGRES_SERVER", "clarion-crm-postgres-local")
    CRM_POSTGRES_USER: str = os.getenv("CRM_POSTGRES_USER", "postgres")
    CRM_POSTGRES_PASSWORD: str = os.getenv("CRM_POSTGRES_PASSWORD", "")
    CRM_POSTGRES_DB: str = os.getenv("CRM_POSTGRES_DB", "clarion_crm")
    CRM_POSTGRES_PORT: str = os.getenv("CRM_POSTGRES_PORT", "5432")

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        env = os.getenv("ENVIRONMENT", "development")
        is_dev = env == "development"

        # In production, block localhost connections and enforce DB names
        if not is_dev:
            if "localhost" in self.POSTGRES_SERVER or "127.0.0.1" in self.POSTGRES_SERVER:
                raise ValueError(
                    "❌ LOCAL DATABASE CONNECTIONS ARE DISABLED IN PRODUCTION.\n"
                    "This application requires AWS Clarion Postgres connection.\n"
                    f"Current POSTGRES_SERVER: {self.POSTGRES_SERVER}"
                )
            allowed_dbs = {"clarion_postgres", "clarion_postgres_staging"}
            if self.POSTGRES_DB not in allowed_dbs:
                raise ValueError(
                    "❌ INVALID DATABASE NAME.\n"
                    f"Allowed databases: {allowed_dbs}\n"
                    f"Current POSTGRES_DB: {self.POSTGRES_DB}"
                )

        # In dev, block accidental connections to prod RDS when BLOCK_PROD_DB=1.
        # Set during the multi-facility epic so destructive migrations can't run
        # against prod even if .env gets reverted. Lift by setting BLOCK_PROD_DB=0.
        if is_dev and os.getenv("BLOCK_PROD_DB", "1") == "1":
            prod_host_markers = ("cnqa0yi2ao9u.us-east-2.rds.amazonaws.com", ".rds.amazonaws.com")
            if any(marker in self.POSTGRES_SERVER for marker in prod_host_markers):
                raise ValueError(
                    "❌ PROD DB CONNECTION BLOCKED IN DEV.\n"
                    f"Current POSTGRES_SERVER points at prod RDS: {self.POSTGRES_SERVER}\n"
                    "This block exists to protect prod during the multi-facility refactor.\n"
                    "To temporarily lift: set BLOCK_PROD_DB=0 in .env."
                )

        # Validate SECRET_KEY in production
        if env == "production":
            if not self.SECRET_KEY or "dev-only" in self.SECRET_KEY or "CHANGE-THIS" in self.SECRET_KEY:
                raise ValueError(
                    "❌ SECRET_KEY NOT CONFIGURED FOR PRODUCTION.\n"
                    "Please set a secure SECRET_KEY in .env file.\n"
                    "Generate one with: openssl rand -hex 32"
                )
            if len(self.SECRET_KEY) < 32:
                raise ValueError(
                    "❌ SECRET_KEY TOO SHORT.\n"
                    "SECRET_KEY must be at least 32 characters for security.\n"
                    "Generate one with: openssl rand -hex 32"
                )

    @staticmethod
    def _resolve_sslmode(host: str) -> str:
        """SSL mode: disable for localhost / local Docker, require for remote (RDS) connections."""
        if "localhost" in host or "127.0.0.1" in host or "postgres-local" in host:
            return "disable"
        return "require"

    @property
    def _sslmode(self) -> str:
        return self._resolve_sslmode(self.POSTGRES_SERVER)

    @property
    def _crm_sslmode(self) -> str:
        return self._resolve_sslmode(self.CRM_POSTGRES_SERVER)

    @property
    def DATABASE_URI(self) -> str:
        """Primary database URI (clarion_postgres — consolidated single database)"""
        return f"postgresql://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}@{self.POSTGRES_SERVER}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}?sslmode={self._sslmode}"

    @property
    def CRM_DATABASE_URI(self) -> str:
        """CRM database URI (clarion_crm — standalone normalized CRM database)"""
        return f"postgresql://{self.CRM_POSTGRES_USER}:{self.CRM_POSTGRES_PASSWORD}@{self.CRM_POSTGRES_SERVER}:{self.CRM_POSTGRES_PORT}/{self.CRM_POSTGRES_DB}?sslmode={self._crm_sslmode}"

    # API settings
    API_KEY: Optional[str] = os.getenv("API_KEY")

    # reCAPTCHA (for brute-force protection — optional, CAPTCHA skipped if unset)
    RECAPTCHA_SECRET_KEY: Optional[str] = os.getenv("RECAPTCHA_SECRET_KEY")

    # Zapier Webhook Authentication (for Power Dialer lead ingestion)
    ZAPIER_WEBHOOK_SECRET: Optional[str] = os.getenv("ZAPIER_WEBHOOK_SECRET")

    # Webhook signature validation (enabled by default — set to "false" to disable for debugging)
    TWILIO_WEBHOOK_VALIDATION_ENABLED: bool = os.getenv("TWILIO_WEBHOOK_VALIDATION_ENABLED", "true").lower() == "true"
    CTM_WEBHOOK_VALIDATION_ENABLED: bool = os.getenv("CTM_WEBHOOK_VALIDATION_ENABLED", "true").lower() == "true"

    # CTM (Call Tracking Metrics) Lambda Webhook Authentication
    CTM_WEBHOOK_SECRET: Optional[str] = os.getenv("CTM_WEBHOOK_SECRET")

    # Salesforce DNC Webhook Authentication
    SALESFORCE_WEBHOOK_SECRET: Optional[str] = os.getenv("SALESFORCE_WEBHOOK_SECRET")
    SALESFORCE_DNC_STATUSES: str = os.getenv("SALESFORCE_DNC_STATUSES", "Do Not Call,Not Valid,Deceased")
    SALESFORCE_DIALABLE_STATUSES: str = os.getenv(
        "SALESFORCE_DIALABLE_STATUSES",
        "Open,Not Answering,Needs Follow Up,Needs Follow Up - Insurance,Missed Call,Booked and Backed Out,Hang Up/Dead Air,Looking for treatment in there area"
    )

    # Webhook replay prevention — reject payloads older than this (seconds)
    WEBHOOK_TIMESTAMP_TOLERANCE_SECONDS: int = int(os.getenv("WEBHOOK_TIMESTAMP_TOLERANCE_SECONDS", "300"))

    # JWT Authentication settings
    # SECURITY: In production, this MUST be set via environment variable (validated in __init__)
    SECRET_KEY: str = os.getenv("SECRET_KEY", "dev-only-insecure-key-do-not-use-in-production")

    # OAuth Token Encryption
    # SECURITY: Used to encrypt OAuth tokens at rest (Fernet symmetric encryption)
    # Generate with: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    ENCRYPTION_KEY: Optional[str] = os.getenv("ENCRYPTION_KEY")
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", str(60 * 24 * 7)))  # 7 days

    # Previous encryption key for key rotation (optional)
    # Set this when rotating keys to allow decryption of old tokens
    ENCRYPTION_KEY_PREVIOUS: Optional[str] = os.getenv("ENCRYPTION_KEY_PREVIOUS")

    # PII/PHI Encryption (HIPAA)
    # Separate key lifecycle from OAuth encryption above
    PII_ENCRYPTION_KEY: Optional[str] = os.getenv("PII_ENCRYPTION_KEY")
    PII_ENCRYPTION_KEY_PREVIOUS: Optional[str] = os.getenv("PII_ENCRYPTION_KEY_PREVIOUS")
    PII_HASH_KEY: Optional[str] = os.getenv("PII_HASH_KEY")

    # Celery settings
    REDIS_URL: Optional[str] = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    CELERY_BROKER_URL: Optional[str] = os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0")
    CELERY_RESULT_BACKEND: Optional[str] = os.getenv("CELERY_RESULT_BACKEND", "redis://localhost:6379/0")

    # MLflow settings
    MLFLOW_TRACKING_URI: Optional[str] = os.getenv("MLFLOW_TRACKING_URI", "http://localhost:5000")
    MLFLOW_EXPERIMENT_NAME: str = os.getenv("MLFLOW_EXPERIMENT_NAME", "clearpath-marketing-ml")

    # Anthropic API settings
    ANTHROPIC_API_KEY: Optional[str] = os.getenv("ANTHROPIC_API_KEY")
    ANTHROPIC_MODEL: str = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-6")
    ANTHROPIC_MAX_TOKENS: int = int(os.getenv("ANTHROPIC_MAX_TOKENS", "8192"))

    # LLM Timeout & Circuit Breaker settings
    LLM_TIMEOUT_SECONDS: float = float(os.getenv("LLM_TIMEOUT_SECONDS", "90.0"))
    LLM_CONNECT_TIMEOUT_SECONDS: float = float(os.getenv("LLM_CONNECT_TIMEOUT_SECONDS", "5.0"))
    LLM_CB_FAILURE_THRESHOLD: int = int(os.getenv("LLM_CB_FAILURE_THRESHOLD", "5"))
    LLM_CB_FAILURE_WINDOW: int = int(os.getenv("LLM_CB_FAILURE_WINDOW", "60"))
    LLM_CB_RECOVERY_TIMEOUT: int = int(os.getenv("LLM_CB_RECOVERY_TIMEOUT", "30"))

    # Google Ads conversion-action categories that count as "leads" for AI Analyst
    # cross-platform CPL comparisons. Comma-separated list of
    # `conversion_action_category` values (Google Ads API ConversionActionCategory).
    # Default includes PHONE_CALL_LEAD + SUBMIT_LEAD_FORM so form submissions are
    # not excluded from lead counts (see PR #183 §3.1). Other reasonable values:
    # BOOK_APPOINTMENT, SUBSCRIBE_PAID, SIGN_UP, QUALIFIED_LEAD, CONVERTED_LEAD,
    # REQUEST_QUOTE, IMPORTED_LEAD, CONTACT.
    GOOGLE_ADS_LEAD_ACTION_CATEGORIES: str = os.getenv(
        "GOOGLE_ADS_LEAD_ACTION_CATEGORIES",
        "PHONE_CALL_LEAD,SUBMIT_LEAD_FORM,BOOK_APPOINTMENT,SIGN_UP,QUALIFIED_LEAD,CONVERTED_LEAD,REQUEST_QUOTE,IMPORTED_LEAD,SUBSCRIBE_PAID",
    )

    @property
    def google_ads_lead_action_categories(self) -> list:
        """Parsed list of Google Ads lead-action categories, uppercased."""
        raw = self.GOOGLE_ADS_LEAD_ACTION_CATEGORIES or ""
        return [c.strip().upper() for c in raw.split(",") if c.strip()]

    # Anthropic API Pricing (cents per million tokens)
    # Updated: 2026-02-03
    # Source: https://www.anthropic.com/pricing
    ANTHROPIC_PRICING: Dict[str, Dict[str, int]] = {
        "claude-sonnet-4-6": {
            "input_per_mtok_cents": 300,   # $3.00 per 1M tokens = 300 cents
            "output_per_mtok_cents": 1500  # $15.00 per 1M tokens = 1500 cents
        },
        "claude-sonnet-4-5-20250929": {
            "input_per_mtok_cents": 300,   # $3.00 per 1M tokens = 300 cents
            "output_per_mtok_cents": 1500  # $15.00 per 1M tokens = 1500 cents
        },
        "claude-3-5-sonnet-20241022": {
            "input_per_mtok_cents": 300,   # $3.00 per 1M tokens = 300 cents
            "output_per_mtok_cents": 1500  # $15.00 per 1M tokens = 1500 cents
        },
        "default": {
            "input_per_mtok_cents": 300,
            "output_per_mtok_cents": 1500
        }
    }

    # Per-user LLM query quota limits by subscription tier
    # None = unlimited. daily_queries = max API calls per day, monthly_tokens = max tokens per month.
    LLM_QUOTA_LIMITS: Dict[str, Dict] = {
        "internal":     {"daily_queries": None,      "monthly_tokens": None},
        "standard":     {"daily_queries": 1000,      "monthly_tokens": 5_000_000},
        "free":         {"daily_queries": 100,        "monthly_tokens": 500_000},
    }

    # BAA (Business Associate Agreement) version
    BAA_CURRENT_VERSION: str = "1.0"

    # Subscription tiers — Free Trial → Standard ($500/mo). Internal = unlimited.
    SUBSCRIPTION_TIERS: Dict[str, Dict] = {
        "free": {
            "display_name": "Free Trial",
            "price_monthly_cents": 0,
            "features": ["dashboard", "connections", "analyst", "crm", "auto_dialer",
                          "meta_dashboard", "google_ads_dashboard"],
        },
        "standard": {
            "display_name": "Standard",
            "price_monthly_cents": 50000,
            "stripe_price_id_env": "STRIPE_PRICE_ID_STANDARD",
            "features": ["dashboard", "connections", "analyst", "crm", "auto_dialer",
                          "meta_dashboard", "google_ads_dashboard"],
        },
        "internal": {
            "display_name": "Internal",
            "price_monthly_cents": 0,
            "features": ["all"],
        },
    }

    # Add-on modules — flat monthly fee on top of Standard subscription
    ADD_ON_MODULES: Dict[str, Dict] = {
        "ben": {
            "display_name": "B.E.N. (Benefits Eligibility Navigator)",
            "feature": "ben",
            "stripe_price_id_env": "STRIPE_PRICE_ID_BEN",
        },
        "media_generator": {
            "display_name": "Media Generator",
            "feature": "media_generator",
            "stripe_price_id_env": "STRIPE_PRICE_ID_MEDIA_GENERATOR",
        },
    }

    # Google Places API settings (for Lead Prospector)
    GOOGLE_PLACES_API_KEY: Optional[str] = os.getenv("GOOGLE_PLACES_API_KEY")

    # Fireflies.ai API settings (for Task Management)
    FIREFLIES_API_KEY: Optional[str] = os.getenv("FIREFLIES_API_KEY")

    # ClickUp API settings (for Project Management)
    CLICKUP_API_TOKEN: Optional[str] = os.getenv("CLICKUP_API_TOKEN")

    # Website Builder - External API settings
    GITHUB_TOKEN: Optional[str] = os.getenv("GITHUB_TOKEN")  # GitHub personal access token with 'repo' scope
    GITHUB_ORG: Optional[str] = os.getenv("GITHUB_ORG")  # Optional: GitHub organization for repos
    VERCEL_TOKEN: Optional[str] = os.getenv("VERCEL_TOKEN")  # Vercel API token
    VERCEL_TEAM_ID: Optional[str] = os.getenv("VERCEL_TEAM_ID")  # Optional: Vercel team ID
    FREEPIK_API_KEY: Optional[str] = os.getenv("FREEPIK_API_KEY")  # Freepik API key
    UNSPLASH_ACCESS_KEY: Optional[str] = os.getenv("UNSPLASH_ACCESS_KEY")  # Unsplash API access key

    # Website Builder - Asset storage settings
    ASSET_STORAGE_PATH: str = os.getenv("ASSET_STORAGE_PATH", os.path.join(BASE_DIR, "uploads", "website-assets"))

    # Email/SMTP settings
    SMTP_HOST: str = os.getenv("SMTP_HOST", "smtp.gmail.com")
    SMTP_PORT: int = int(os.getenv("SMTP_PORT", "587"))
    SMTP_USER: Optional[str] = os.getenv("SMTP_USER")
    SMTP_PASSWORD: Optional[str] = os.getenv("SMTP_PASSWORD")
    FROM_EMAIL: str = os.getenv("FROM_EMAIL", "noreply@clearpath.com")
    FROM_NAME: str = os.getenv("FROM_NAME", "ClarionLabs.AI")

    # AWS SES bounce/complaint pipeline
    # SMTP transport stays as-is; these settings drive the SNS-fed feedback loop.
    AWS_REGION: str = os.getenv("AWS_REGION", "us-east-2")
    AWS_SES_BOUNCE_TOPIC_ARN: Optional[str] = os.getenv("AWS_SES_BOUNCE_TOPIC_ARN")
    AWS_SES_CONFIGURATION_SET: Optional[str] = os.getenv("AWS_SES_CONFIGURATION_SET")
    # Set to "false" only in tests/CI so we can POST synthetic SNS payloads
    # without forging a real signing certificate.
    AWS_SES_SIGNATURE_VERIFY_ENABLED: bool = os.getenv(
        "AWS_SES_SIGNATURE_VERIFY_ENABLED", "true"
    ).lower() == "true"

    # Email rate limits (per hour). Two-tier defense against email storms —
    # see app/services/email_rate_limit.py. Tunable per environment; the
    # defaults are conservative (a single CRM rep should never hit them
    # under normal use, but a runaway loop will trip within a minute).
    EMAIL_RATE_LIMIT_PER_RECIPIENT_HOUR: int = int(os.getenv("EMAIL_RATE_LIMIT_PER_RECIPIENT_HOUR", "20"))
    EMAIL_RATE_LIMIT_PER_ORG_HOUR: int       = int(os.getenv("EMAIL_RATE_LIMIT_PER_ORG_HOUR", "1000"))

    # Frontend URL (for password reset and email links)
    FRONTEND_URL: str = os.getenv("FRONTEND_URL", "https://www.clarionlabs.ai")

    # API Base URL (for internal service-to-service calls, e.g. Celery tasks)
    API_BASE_URL: str = os.getenv("API_BASE_URL", "https://api.clarionlabs.ai")

    # SSO/SAML configuration
    SSO_SP_ENTITY_ID: str = os.getenv("SSO_SP_ENTITY_ID", "https://app.clarionlabs.ai")
    SSO_ACS_URL_BASE: str = os.getenv("SSO_ACS_URL_BASE", "https://api.clarionlabs.ai/sso/saml/acs")
    SSO_OIDC_CALLBACK_BASE: str = os.getenv("SSO_OIDC_CALLBACK_BASE", "https://api.clarionlabs.ai/sso/oidc/callback")

    # Inbound message notification - email domain to notify
    INBOUND_MESSAGE_NOTIFY_DOMAIN: str = os.getenv("INBOUND_MESSAGE_NOTIFY_DOMAIN", "clearpathtx.com")

    # GDPR/CCPA — grace period before permanent deletion (days)
    DELETION_GRACE_PERIOD_DAYS: int = int(os.getenv("DELETION_GRACE_PERIOD_DAYS", "30"))

    # Billing (Stripe) — disabled by default until the merchant account is set
    # up. While off: registration skips the payment step, billing UI shows a
    # placeholder, and mutating /saas/billing/* endpoints return 503. Flip to
    # "true" alongside the STRIPE_* secrets to reactivate the full flow.
    BILLING_ENABLED: bool = os.getenv("BILLING_ENABLED", "false").lower() == "true"

    # App settings
    APP_VERSION: str = os.getenv("APP_VERSION", "0.1.0")
    ENVIRONMENT: str = os.getenv("ENVIRONMENT", "development")

    # Sentry error tracking (no-ops when DSN is not set)
    SENTRY_DSN: Optional[str] = os.getenv("SENTRY_DSN")
    SENTRY_TRACES_SAMPLE_RATE: float = float(os.getenv("SENTRY_TRACES_SAMPLE_RATE", "0.1"))
    SENTRY_PROFILES_SAMPLE_RATE: float = float(os.getenv("SENTRY_PROFILES_SAMPLE_RATE", "0.1"))

    # CORS settings - include all common local dev ports
    ALLOWED_ORIGINS: str = os.getenv("ALLOWED_ORIGINS", "http://localhost:3000,http://localhost:3001,http://localhost:3002,http://localhost:5173,http://localhost:5174,http://localhost:5175,http://127.0.0.1:5173,http://127.0.0.1:5174,http://127.0.0.1:5175,http://127.0.0.1:8000")

    # CSRF protection (defense-in-depth for state-changing endpoints)
    CSRF_ENABLED: bool = os.getenv("CSRF_ENABLED", "true").lower() in ("true", "1", "yes")
    CSRF_EXEMPT_PATHS: str = os.getenv("CSRF_EXEMPT_PATHS", "")

    # ==========================================================================
    # META (FACEBOOK) ADS OAUTH - For SaaS Client Onboarding
    # ==========================================================================
    # Create app at: https://developers.facebook.com/apps
    # Required permissions: ads_read, ads_management, business_management,
    #   leads_retrieval, pages_read_engagement, pages_manage_metadata
    # leads_retrieval + pages_read_engagement + pages_manage_metadata require Advanced Access
    # ==========================================================================
    META_APP_ID: Optional[str] = os.getenv("META_APP_ID")
    META_APP_SECRET: Optional[str] = os.getenv("META_APP_SECRET")
    META_OAUTH_REDIRECT_URI: str = os.getenv(
        "META_OAUTH_REDIRECT_URI",
        "https://api.clarionlabs.ai/api/saas/oauth/meta-ads/callback"
    )
    # Scopes for Meta Ads API access + lead retrieval
    META_OAUTH_SCOPES: str = os.getenv(
        "META_OAUTH_SCOPES",
        "ads_read,ads_management,business_management,leads_retrieval,pages_read_engagement,pages_manage_metadata,pages_manage_ads,pages_show_list"
    )
    # Webhook verify token for Meta leadgen subscriptions
    META_WEBHOOK_VERIFY_TOKEN: Optional[str] = os.getenv("META_WEBHOOK_VERIFY_TOKEN")

    # ==========================================================================
    # SALESFORCE OAUTH - For SaaS Client Onboarding
    # ==========================================================================
    # Create Connected App at: Setup → App Manager → New Connected App
    # Required scopes: api, refresh_token, offline_access
    # Set "Refresh Token Policy" to "Refresh token is valid until revoked"
    # ==========================================================================
    SALESFORCE_CLIENT_ID: Optional[str] = os.getenv("SALESFORCE_CLIENT_ID")
    SALESFORCE_CLIENT_SECRET: Optional[str] = os.getenv("SALESFORCE_CLIENT_SECRET")
    SALESFORCE_OAUTH_REDIRECT_URI: str = os.getenv(
        "SALESFORCE_OAUTH_REDIRECT_URI",
        "https://api.clarionlabs.ai/saas/oauth/salesforce/callback"
    )

    # ==========================================================================
    # GOOGLE ADS / GA4 OAUTH - For SaaS Client Onboarding
    # ==========================================================================
    # Uses the same Google OAuth Client for both Google Ads and GA4
    # Authorized Redirect URIs must be added in Google Cloud Console
    # ==========================================================================
    GOOGLE_SAAS_CLIENT_ID: Optional[str] = os.getenv("GOOGLE_SAAS_CLIENT_ID")
    GOOGLE_SAAS_CLIENT_SECRET: Optional[str] = os.getenv("GOOGLE_SAAS_CLIENT_SECRET")
    GOOGLE_ADS_DEVELOPER_TOKEN: Optional[str] = os.getenv("GOOGLE_ADS_DEVELOPER_TOKEN")
    GOOGLE_ADS_LOGIN_CUSTOMER_ID: Optional[str] = os.getenv("GOOGLE_ADS_LOGIN_CUSTOMER_ID")
    GOOGLE_ADS_OAUTH_REDIRECT_URI: str = os.getenv(
        "GOOGLE_ADS_OAUTH_REDIRECT_URI",
        "https://api.clarionlabs.ai/saas/oauth/google-ads/callback"
    )
    GA4_OAUTH_REDIRECT_URI: str = os.getenv(
        "GA4_OAUTH_REDIRECT_URI",
        "https://api.clarionlabs.ai/saas/oauth/ga4/callback"
    )

    # Salesforce Integration Features
    SALESFORCE_ACTIVITY_LOGGING_ENABLED: bool = os.getenv(
        "SALESFORCE_ACTIVITY_LOGGING_ENABLED",
        "true"
    ).lower() in ("true", "1", "yes")

    # ── Epic 12 facility scoping — per-module kill switches ──────────────────
    # The facility restructure (Epic 12) is plumbed through the CRM and the
    # rep dialer, but those modules aren't ready to be facility-scoped yet
    # (the CRM is Flagler-specific/barebones; the dialer is internal-only).
    # When OFF (the default), the module's facility dependency resolves to a
    # NULL facility scope, so every apply_facility_filter / check / RLS path is
    # a no-op and the module behaves exactly as it did pre-Epic-12 (org-scoped
    # only). The facility_id columns, RLS policies, and all call sites stay in
    # place — flip these to "true" to re-enable scoping with zero code changes.
    # NOTE: this is the Epic 12 TENANT facility (Facility/facility_id), NOT the
    # dialer's own facility_name / FacilityRepAssignmentDB system, which is
    # independent and always active.
    CRM_FACILITY_SCOPING_ENABLED: bool = os.getenv(
        "CRM_FACILITY_SCOPING_ENABLED", "false"
    ).lower() in ("true", "1", "yes")
    DIALER_FACILITY_SCOPING_ENABLED: bool = os.getenv(
        "DIALER_FACILITY_SCOPING_ENABLED", "false"
    ).lower() in ("true", "1", "yes")

    # ==========================================================================
    # SALESFORCE JWT BEARER FLOW - For Power Dialer Integration
    # ==========================================================================
    # Uses a service account (Connected App with JWT) for all dialer users
    # Setup: Create Connected App with "Use digital signatures" enabled
    # ==========================================================================
    SALESFORCE_LOGIN_URL: str = os.getenv("SALESFORCE_LOGIN_URL", "https://login.salesforce.com")
    SALESFORCE_CONSUMER_KEY: Optional[str] = os.getenv("SALESFORCE_CONSUMER_KEY")
    SALESFORCE_USERNAME: Optional[str] = os.getenv("SALESFORCE_USERNAME")
    SALESFORCE_PRIVATE_KEY: Optional[str] = os.getenv("SALESFORCE_PRIVATE_KEY_CONTENT")
    SALESFORCE_INSTANCE_URL: Optional[str] = os.getenv("SALESFORCE_INSTANCE_URL")  # Optional override

    # ==========================================================================
    # AI OUTBOUND CALLING SYSTEM - Twilio + OpenAI (HIPAA Compliant)
    # ==========================================================================
    # HIPAA Note: Twilio offers HIPAA-eligible products when configured with BAA.
    # All PHI is stored locally in our database, not on third-party servers.
    # OpenAI Real-Time API processes audio but does not store it.
    # ==========================================================================

    # Twilio API credentials (HIPAA-eligible account required)
    TWILIO_ACCOUNT_SID: Optional[str] = os.getenv("TWILIO_ACCOUNT_SID")
    TWILIO_AUTH_TOKEN: Optional[str] = os.getenv("TWILIO_AUTH_TOKEN")
    TWILIO_SMS_FROM_NUMBER: Optional[str] = os.getenv("TWILIO_SMS_FROM_NUMBER")

    # Twilio webhook configuration
    # Base URL for Twilio webhooks (must be publicly accessible)
    TWILIO_WEBHOOK_BASE_URL: str = os.getenv(
        "TWILIO_WEBHOOK_BASE_URL",
        "https://api.clarionlabs.ai"
    )

    # WebSocket host for OpenAI Real-Time API bridge
    # Must support wss:// connections
    WEBSOCKET_HOST: str = os.getenv(
        "WEBSOCKET_HOST",
        "wss://api.clarionlabs.ai"
    )

    # OpenAI API for Real-Time Voice API
    OPENAI_API_KEY: Optional[str] = os.getenv("OPENAI_API_KEY")
    OPENAI_REALTIME_MODEL: str = os.getenv("OPENAI_REALTIME_MODEL", "gpt-4o-realtime-preview-2024-12-17")

    # Deepgram API for real-time call transcription (Call Coach)
    DEEPGRAM_API_KEY: Optional[str] = os.getenv("DEEPGRAM_API_KEY")

    # ElevenLabs API for high-quality voice synthesis
    ELEVENLABS_API_KEY: Optional[str] = os.getenv("ELEVENLABS_API_KEY")
    ELEVENLABS_VOICE_ID: str = os.getenv("ELEVENLABS_VOICE_ID", "21m00Tcm4TlvDq8ikWAM")  # Rachel - warm female

    # ==========================================================================
    # CTM (CallTrackingMetrics) API - Webhook handshake for lead info transfer
    # ==========================================================================
    CTM_BASIC_AUTH_TOKEN: Optional[str] = os.getenv("CALL_TRACKING_METRICS_BASIC_AUTH_TOKEN")
    CTM_ACCESS_KEY: Optional[str] = os.getenv("CTM_ACCESS_KEY")
    CTM_SECRET_KEY: Optional[str] = os.getenv("CTM_SECRET_KEY")
    CTM_ACCOUNT_ID: Optional[str] = os.getenv("CALL_TRACKING_METRICS_ACCOUNT_ID")
    CTM_API_BASE_URL: str = os.getenv("CTM_API_BASE_URL", "https://api.calltrackingmetrics.com")

    # ==========================================================================
    # STANDALONE DIALER MODE — Twilio Voice SDK (browser-based calling)
    # When DIALER_MODE="standalone", answered calls bridge directly to the rep's
    # browser via <Dial><Client> instead of transferring to CTM.
    # ==========================================================================
    TWILIO_API_KEY: Optional[str] = os.getenv("TWILIO_API_KEY")
    TWILIO_API_SECRET: Optional[str] = os.getenv("TWILIO_API_SECRET")
    TWILIO_TWIML_APP_SID: Optional[str] = os.getenv("TWILIO_TWIML_APP_SID")
    DIALER_MODE: str = os.getenv("DIALER_MODE", "ctm")  # "ctm" or "standalone"

    # ==========================================================================
    # MAC MINI IMESSAGE FLEET - iMessage/SMS Messaging for Lead Auto-Response
    # ==========================================================================
    MAC_MINI_ENABLED: bool = os.getenv("MAC_MINI_ENABLED", "false").lower() == "true"

    # Kill switch for all outbound SMS/iMessage via Mac Mini fleet. When true:
    # messenger send endpoints reject, welcome-message task no-ops, and the
    # device outbound-queue returns empty (queued rows remain and resume on unpause).
    SMS_SENDING_PAUSED: bool = os.getenv("SMS_SENDING_PAUSED", "false").lower() == "true"

    # Comma-separated list of facility_name values to exclude from the SMS inbox.
    # Leads from these facilities will not appear in the messenger leads list and
    # cannot be messaged. Case-insensitive matching.
    # Example: SMS_EXCLUDED_FACILITIES=White Light,White Light Recovery
    SMS_EXCLUDED_FACILITIES: list = [
        f.strip().lower() for f in os.getenv("SMS_EXCLUDED_FACILITIES", "White Light").split(",") if f.strip()
    ]

    # SSH Configuration for Mac mini fleet
    MAC_MINI_SSH_USER: str = os.getenv("MAC_MINI_SSH_USER", "bencastro")
    MAC_MINI_SSH_KEY_PATH: str = os.getenv("MAC_MINI_SSH_KEY_PATH", "/home/ubuntu/.ssh/mac_mini_fleet")
    MAC_MINI_SSH_TIMEOUT: int = int(os.getenv("MAC_MINI_SSH_TIMEOUT", "10"))

    # Fleet Configuration (comma-separated lists - legacy, or per-device below)
    MAC_MINI_HOSTS: str = os.getenv("MAC_MINI_HOSTS", "")
    MAC_MINI_PHONE_NUMBERS: str = os.getenv("MAC_MINI_PHONE_NUMBERS", "")

    # Geographic Routing Configuration (per-device with state/coordinates)
    # Device 1: Illinois (Chicago)
    MAC_MINI_DEVICE_1_HOST: str = os.getenv("MAC_MINI_DEVICE_1_HOST", "")
    MAC_MINI_DEVICE_1_PHONE: str = os.getenv("MAC_MINI_DEVICE_1_PHONE", "")
    MAC_MINI_DEVICE_1_STATE: str = os.getenv("MAC_MINI_DEVICE_1_STATE", "IL")
    MAC_MINI_DEVICE_1_AREA_CODE: str = os.getenv("MAC_MINI_DEVICE_1_AREA_CODE", "312")
    MAC_MINI_DEVICE_1_LAT: float = float(os.getenv("MAC_MINI_DEVICE_1_LAT", "41.8781"))
    MAC_MINI_DEVICE_1_LON: float = float(os.getenv("MAC_MINI_DEVICE_1_LON", "-87.6298"))
    MAC_MINI_DEVICE_1_SSH_USER: str = os.getenv("MAC_MINI_DEVICE_1_SSH_USER", "johnsmith")
    MAC_MINI_DEVICE_1_SSH_PORT: str = os.getenv("MAC_MINI_DEVICE_1_SSH_PORT", "22")
    MAC_MINI_DEVICE_1_SCRIPT_PATH: str = os.getenv("MAC_MINI_DEVICE_1_SCRIPT_PATH", "/Users/johnsmith/Phone farm/send_message.scpt")
    MAC_MINI_DEVICE_1_DB_PATH: str = os.getenv("MAC_MINI_DEVICE_1_DB_PATH", "/Users/johnsmith/Library/Messages/chat.db")

    # Device 2: California (Los Angeles)
    MAC_MINI_DEVICE_2_HOST: str = os.getenv("MAC_MINI_DEVICE_2_HOST", "")
    MAC_MINI_DEVICE_2_PHONE: str = os.getenv("MAC_MINI_DEVICE_2_PHONE", "")
    MAC_MINI_DEVICE_2_STATE: str = os.getenv("MAC_MINI_DEVICE_2_STATE", "CA")
    MAC_MINI_DEVICE_2_AREA_CODE: str = os.getenv("MAC_MINI_DEVICE_2_AREA_CODE", "424")
    MAC_MINI_DEVICE_2_LAT: float = float(os.getenv("MAC_MINI_DEVICE_2_LAT", "34.0522"))
    MAC_MINI_DEVICE_2_LON: float = float(os.getenv("MAC_MINI_DEVICE_2_LON", "-118.2437"))
    MAC_MINI_DEVICE_2_SSH_USER: str = os.getenv("MAC_MINI_DEVICE_2_SSH_USER", "jimsmith")
    MAC_MINI_DEVICE_2_SSH_PORT: str = os.getenv("MAC_MINI_DEVICE_2_SSH_PORT", "22")
    MAC_MINI_DEVICE_2_SCRIPT_PATH: str = os.getenv("MAC_MINI_DEVICE_2_SCRIPT_PATH", "/Users/jimsmith/Phone farm/send_message.scpt")
    MAC_MINI_DEVICE_2_DB_PATH: str = os.getenv("MAC_MINI_DEVICE_2_DB_PATH", "/Users/jimsmith/Library/Messages/chat.db")

    # Device 3: Florida (West Palm Beach)
    MAC_MINI_DEVICE_3_HOST: str = os.getenv("MAC_MINI_DEVICE_3_HOST", "")
    MAC_MINI_DEVICE_3_PHONE: str = os.getenv("MAC_MINI_DEVICE_3_PHONE", "")
    MAC_MINI_DEVICE_3_STATE: str = os.getenv("MAC_MINI_DEVICE_3_STATE", "FL")
    MAC_MINI_DEVICE_3_AREA_CODE: str = os.getenv("MAC_MINI_DEVICE_3_AREA_CODE", "561")
    MAC_MINI_DEVICE_3_LAT: float = float(os.getenv("MAC_MINI_DEVICE_3_LAT", "26.7153"))
    MAC_MINI_DEVICE_3_LON: float = float(os.getenv("MAC_MINI_DEVICE_3_LON", "-80.0534"))
    MAC_MINI_DEVICE_3_SSH_USER: str = os.getenv("MAC_MINI_DEVICE_3_SSH_USER", "johnsmith")
    MAC_MINI_DEVICE_3_SSH_PORT: str = os.getenv("MAC_MINI_DEVICE_3_SSH_PORT", "22")
    MAC_MINI_DEVICE_3_SCRIPT_PATH: str = os.getenv("MAC_MINI_DEVICE_3_SCRIPT_PATH", "/Users/johnsmith/Phone farm/send_message.scpt")
    MAC_MINI_DEVICE_3_DB_PATH: str = os.getenv("MAC_MINI_DEVICE_3_DB_PATH", "/Users/johnsmith/Library/Messages/chat.db")

    # Device 4: New York (Manhattan)
    MAC_MINI_DEVICE_4_HOST: str = os.getenv("MAC_MINI_DEVICE_4_HOST", "")
    MAC_MINI_DEVICE_4_PHONE: str = os.getenv("MAC_MINI_DEVICE_4_PHONE", "")
    MAC_MINI_DEVICE_4_STATE: str = os.getenv("MAC_MINI_DEVICE_4_STATE", "NY")
    MAC_MINI_DEVICE_4_AREA_CODE: str = os.getenv("MAC_MINI_DEVICE_4_AREA_CODE", "917")
    MAC_MINI_DEVICE_4_LAT: float = float(os.getenv("MAC_MINI_DEVICE_4_LAT", "40.7128"))
    MAC_MINI_DEVICE_4_LON: float = float(os.getenv("MAC_MINI_DEVICE_4_LON", "-74.0060"))
    MAC_MINI_DEVICE_4_SSH_USER: str = os.getenv("MAC_MINI_DEVICE_4_SSH_USER", "johnsmith")
    MAC_MINI_DEVICE_4_SSH_PORT: str = os.getenv("MAC_MINI_DEVICE_4_SSH_PORT", "22")
    MAC_MINI_DEVICE_4_SCRIPT_PATH: str = os.getenv("MAC_MINI_DEVICE_4_SCRIPT_PATH", "/Users/johnsmith/Phone farm/send_message.scpt")
    MAC_MINI_DEVICE_4_DB_PATH: str = os.getenv("MAC_MINI_DEVICE_4_DB_PATH", "/Users/johnsmith/Library/Messages/chat.db")

    # Device 5: Florida (West Palm Beach) - second FL device
    MAC_MINI_DEVICE_5_HOST: str = os.getenv("MAC_MINI_DEVICE_5_HOST", "")
    MAC_MINI_DEVICE_5_PHONE: str = os.getenv("MAC_MINI_DEVICE_5_PHONE", "")
    MAC_MINI_DEVICE_5_STATE: str = os.getenv("MAC_MINI_DEVICE_5_STATE", "FL")
    MAC_MINI_DEVICE_5_AREA_CODE: str = os.getenv("MAC_MINI_DEVICE_5_AREA_CODE", "561")
    MAC_MINI_DEVICE_5_LAT: float = float(os.getenv("MAC_MINI_DEVICE_5_LAT", "26.7153"))
    MAC_MINI_DEVICE_5_LON: float = float(os.getenv("MAC_MINI_DEVICE_5_LON", "-80.0534"))
    MAC_MINI_DEVICE_5_SSH_USER: str = os.getenv("MAC_MINI_DEVICE_5_SSH_USER", "smith")
    MAC_MINI_DEVICE_5_SSH_PORT: str = os.getenv("MAC_MINI_DEVICE_5_SSH_PORT", "22")
    MAC_MINI_DEVICE_5_SCRIPT_PATH: str = os.getenv("MAC_MINI_DEVICE_5_SCRIPT_PATH", "/Users/smith/Phone farm/send_message.scpt")
    MAC_MINI_DEVICE_5_DB_PATH: str = os.getenv("MAC_MINI_DEVICE_5_DB_PATH", "/Users/smith/Library/Messages/chat.db")

    # Geographic Routing Toggle
    MAC_MINI_USE_GEOGRAPHIC_ROUTING: bool = os.getenv("MAC_MINI_USE_GEOGRAPHIC_ROUTING", "true").lower() == "true"

    # Script and Database Paths (same on all devices)
    MAC_MINI_SCRIPT_PATH: str = os.getenv(
        "MAC_MINI_SCRIPT_PATH",
        "/Users/bencastro/Phone farm/send_message.scpt"
    )
    MAC_MINI_DB_PATH: str = os.getenv(
        "MAC_MINI_DB_PATH",
        "/Users/bencastro/Library/Messages/chat.db"
    )

    # Polling Configuration
    MAC_MINI_POLL_INTERVAL: int = int(os.getenv("MAC_MINI_POLL_INTERVAL", "30"))  # seconds
    MAC_MINI_POLL_LOOKBACK: int = int(os.getenv("MAC_MINI_POLL_LOOKBACK", "300"))  # seconds
    MAC_MINI_MAX_RETRY_ATTEMPTS: int = int(os.getenv("MAC_MINI_MAX_RETRY_ATTEMPTS", "2"))

    @property
    def get_mac_mini_hosts(self) -> list[str]:
        """Parse MAC_MINI_HOSTS into a list of hostnames"""
        return [host.strip() for host in self.MAC_MINI_HOSTS.split(",") if host.strip()]

    @property
    def get_mac_mini_phone_numbers(self) -> list[str]:
        """Parse MAC_MINI_PHONE_NUMBERS into a list of phone numbers"""
        return [phone.strip() for phone in self.MAC_MINI_PHONE_NUMBERS.split(",") if phone.strip()]

    @property
    def get_mac_mini_devices(self) -> dict:
        """Get all Mac mini devices with geographic metadata"""
        return {
            1: {
                "host": self.MAC_MINI_DEVICE_1_HOST,
                "phone": self.MAC_MINI_DEVICE_1_PHONE,
                "state": self.MAC_MINI_DEVICE_1_STATE,
                "area_code": self.MAC_MINI_DEVICE_1_AREA_CODE,
                "lat": self.MAC_MINI_DEVICE_1_LAT,
                "lon": self.MAC_MINI_DEVICE_1_LON,
                "ssh_user": self.MAC_MINI_DEVICE_1_SSH_USER,
                "ssh_port": int(self.MAC_MINI_DEVICE_1_SSH_PORT),
                "script_path": self.MAC_MINI_DEVICE_1_SCRIPT_PATH,
                "db_path": self.MAC_MINI_DEVICE_1_DB_PATH,
            },
            2: {
                "host": self.MAC_MINI_DEVICE_2_HOST,
                "phone": self.MAC_MINI_DEVICE_2_PHONE,
                "state": self.MAC_MINI_DEVICE_2_STATE,
                "area_code": self.MAC_MINI_DEVICE_2_AREA_CODE,
                "lat": self.MAC_MINI_DEVICE_2_LAT,
                "lon": self.MAC_MINI_DEVICE_2_LON,
                "ssh_user": self.MAC_MINI_DEVICE_2_SSH_USER,
                "ssh_port": int(self.MAC_MINI_DEVICE_2_SSH_PORT),
                "script_path": self.MAC_MINI_DEVICE_2_SCRIPT_PATH,
                "db_path": self.MAC_MINI_DEVICE_2_DB_PATH,
            },
            3: {
                "host": self.MAC_MINI_DEVICE_3_HOST,
                "phone": self.MAC_MINI_DEVICE_3_PHONE,
                "state": self.MAC_MINI_DEVICE_3_STATE,
                "area_code": self.MAC_MINI_DEVICE_3_AREA_CODE,
                "lat": self.MAC_MINI_DEVICE_3_LAT,
                "lon": self.MAC_MINI_DEVICE_3_LON,
                "ssh_user": self.MAC_MINI_DEVICE_3_SSH_USER,
                "ssh_port": int(self.MAC_MINI_DEVICE_3_SSH_PORT),
                "script_path": self.MAC_MINI_DEVICE_3_SCRIPT_PATH,
                "db_path": self.MAC_MINI_DEVICE_3_DB_PATH,
            },
            4: {
                "host": self.MAC_MINI_DEVICE_4_HOST,
                "phone": self.MAC_MINI_DEVICE_4_PHONE,
                "state": self.MAC_MINI_DEVICE_4_STATE,
                "area_code": self.MAC_MINI_DEVICE_4_AREA_CODE,
                "lat": self.MAC_MINI_DEVICE_4_LAT,
                "lon": self.MAC_MINI_DEVICE_4_LON,
                "ssh_user": self.MAC_MINI_DEVICE_4_SSH_USER,
                "ssh_port": int(self.MAC_MINI_DEVICE_4_SSH_PORT),
                "script_path": self.MAC_MINI_DEVICE_4_SCRIPT_PATH,
                "db_path": self.MAC_MINI_DEVICE_4_DB_PATH,
            },
            5: {
                "host": self.MAC_MINI_DEVICE_5_HOST,
                "phone": self.MAC_MINI_DEVICE_5_PHONE,
                "state": self.MAC_MINI_DEVICE_5_STATE,
                "area_code": self.MAC_MINI_DEVICE_5_AREA_CODE,
                "lat": self.MAC_MINI_DEVICE_5_LAT,
                "lon": self.MAC_MINI_DEVICE_5_LON,
                "ssh_user": self.MAC_MINI_DEVICE_5_SSH_USER,
                "ssh_port": int(self.MAC_MINI_DEVICE_5_SSH_PORT),
                "script_path": self.MAC_MINI_DEVICE_5_SCRIPT_PATH,
                "db_path": self.MAC_MINI_DEVICE_5_DB_PATH,
            },
        }

    # Google Sheets API (for lead polling)
    # Path to service account JSON credentials file
    GOOGLE_SHEETS_CREDENTIALS_PATH: Optional[str] = os.getenv("GOOGLE_SHEETS_CREDENTIALS_PATH")

    # Default transfer phone number for qualified leads
    ADMISSIONS_TRANSFER_PHONE: Optional[str] = os.getenv("ADMISSIONS_TRANSFER_PHONE")

    # Outbound calling operational settings
    OUTBOUND_CALLING_HOURS_START: int = int(os.getenv("OUTBOUND_CALLING_HOURS_START", "10"))  # 10 AM
    OUTBOUND_CALLING_HOURS_END: int = int(os.getenv("OUTBOUND_CALLING_HOURS_END", "20"))  # 8 PM
    OUTBOUND_CALLING_TIMEZONE: str = os.getenv("OUTBOUND_CALLING_TIMEZONE", "America/New_York")

    # Throttling settings for high-volume calling (500-2,000 leads/day)
    OUTBOUND_MAX_CONCURRENT_CALLS: int = int(os.getenv("OUTBOUND_MAX_CONCURRENT_CALLS", "10"))
    OUTBOUND_CALLS_PER_MINUTE: int = int(os.getenv("OUTBOUND_CALLS_PER_MINUTE", "15"))
    OUTBOUND_STAGGER_SECONDS: int = int(os.getenv("OUTBOUND_STAGGER_SECONDS", "20"))
    OUTBOUND_MAX_CALLS_PER_NUMBER_PER_DAY: int = int(os.getenv("OUTBOUND_MAX_CALLS_PER_NUMBER_PER_DAY", "200"))

    # Default retry intervals in minutes (7 attempts max)
    # [immediate, 15min, 45min, 1hr, 2hr, 4hr, 8hr]
    OUTBOUND_RETRY_INTERVALS: str = os.getenv("OUTBOUND_RETRY_INTERVALS", "0,15,45,60,120,240,480")

    @property
    def get_retry_intervals(self) -> list[int]:
        """Parse retry intervals into a list of integers (minutes)"""
        return [int(x.strip()) for x in self.OUTBOUND_RETRY_INTERVALS.split(",")]

    # Twilio recording settings (HIPAA compliant - stored in our S3, not Twilio)
    TWILIO_RECORDING_ENABLED: bool = os.getenv("TWILIO_RECORDING_ENABLED", "true").lower() == "true"

    # S3 bucket for call recordings (optional - for HIPAA-compliant storage)
    CALL_RECORDINGS_S3_BUCKET: Optional[str] = os.getenv("CALL_RECORDINGS_S3_BUCKET")

    @property
    def get_salesforce_dnc_statuses(self) -> list:
        """Parse SALESFORCE_DNC_STATUSES into a lowercase list for case-insensitive matching."""
        if not self.SALESFORCE_DNC_STATUSES:
            return []
        return [s.strip().lower() for s in self.SALESFORCE_DNC_STATUSES.split(",") if s.strip()]

    @property
    def get_salesforce_dialable_statuses(self) -> list:
        """Parse SALESFORCE_DIALABLE_STATUSES into a lowercase list for allowlist matching."""
        if not self.SALESFORCE_DIALABLE_STATUSES:
            return []
        return [s.strip().lower() for s in self.SALESFORCE_DIALABLE_STATUSES.split(",") if s.strip()]

    @property
    def get_allowed_origins(self) -> list[str]:
        """Parse ALLOWED_ORIGINS into a validated list of origins.

        Safeguards for every non-development environment (production AND
        staging — anything other than ``ENVIRONMENT=development``):
        - Rejects wildcard ``*``
        - Strips localhost / 127.0.0.1 origins
        - Rejects non-HTTPS origins
        - Logs a startup warning if ALLOWED_ORIGINS env var is not set

        This property is invoked at import time by main.py so that an
        invalid configuration fails startup rather than every request.
        """
        from loguru import logger
        env = (self.ENVIRONMENT or "").lower()
        is_hardened = env != "development"

        raw = self.ALLOWED_ORIGINS
        if not raw or raw == "":
            if is_hardened:
                logger.warning(
                    f"SECURITY: ALLOWED_ORIGINS is not set in {env or 'unknown'}. "
                    "CORS will reject all cross-origin requests."
                )
            return []

        if raw.strip() == "*":
            if is_hardened:
                raise ValueError(
                    f"CRITICAL: ALLOWED_ORIGINS=* is not allowed in {env}. "
                    "Wildcard CORS would let any website make authenticated requests. "
                    "Set explicit origins in ALLOWED_ORIGINS."
                )
            return ["*"]

        origins = [o.strip() for o in raw.split(",") if o.strip()]
        validated = []
        for origin in origins:
            if is_hardened and ("localhost" in origin or "127.0.0.1" in origin):
                logger.warning(f"CORS: Stripping localhost origin in {env}: {origin}")
                continue
            if is_hardened and not origin.startswith("https://") and not origin.startswith("chrome-extension://"):
                logger.warning(f"CORS: Rejecting non-HTTPS origin in {env}: {origin}")
                continue
            validated.append(origin)

        if is_hardened and not validated:
            logger.warning(
                f"SECURITY: No valid CORS origins after {env} filtering. "
                "All cross-origin requests will be rejected."
            )

        return validated


settings = Settings()

# Fail fast at import time if CORS is misconfigured. Running this here
# means an invalid ALLOWED_ORIGINS surfaces during container startup
# instead of as 500s on the first request that reads the property.
try:
    settings.get_allowed_origins
except ValueError:
    # Re-raise so uvicorn fails to start. Logging happens before the raise
    # in get_allowed_origins.
    raise
