import os
from datetime import datetime, timezone

import uvicorn
from fastapi import FastAPI, Depends, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from loguru import logger
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.sentry_config import init_sentry
from app.core.security import get_api_key
from app.db.session import Base, engine, get_db, SessionLocal

# Initialize Sentry before FastAPI app creation
init_sentry()
from app.routes import ml_api, data_api, llm_api, database_explorer, analytics_api, conversation_api, projects_api, auth_api, notification_api, user_preferences_api, data_validation, blogpost_api, googleads_api, call_analysis_api, crm_lead_response_metrics, recommendation_feedback_api, manual_actions_api, search_term_optimizer_api, messaging_api, change_history_api, tasks_api, media_api, job_status_api, meta_api, meta_analyst_api, meta_ml_api, ai_analytics_api, visual_patterns_api, power_dialer_leads_api, admin_ws_api, activity_api, saas_api, saas_billing_api, saas_meta_api, saas_sync_api, sync_monitor_api, meta_leads_api, meta_leads_webhook_api, meta_forms_api, meta_campaign_builder_api, message_templates_api, messenger_api, salesforce_webhook_api, salesforce_mapping_api, legal_api, token_usage_api, call_notes_analytics, fb_messenger_api, saas_invitation_api, saas_usage_api, saas_admin_api, saas_facilities_api, saas_support_api, audit_api, admin_meta_transfer_api, admin_ctm_transfer_api, admin_meta_pages_api, admin_orgs_api, sso_api, saas_user_groups_api, saas_baa_api, ses_webhook_api
from app.routes.website_builder import router as website_builder_router
from app.routes.ben import router as ben_router
from app.routes.prospector import router as prospector_router
from app.routes.device_api import router as device_router
from app.routes.crm import router as crm_router
from app.routes.auto_dialer import router as auto_dialer_router
from app.routes.schedule import router as schedule_router
from app.routes.analyst_api import router as analyst_router
# Phase 7 Track A1 — workflow-multiplier routers (templates + schedules + notes).
from app.routes import templates_api, notes_api, b_notes_api
# Phase 8 Track A1 — chart annotations + analysis share-link routers.
from app.routes import chart_annotations_api, analysis_share_api
from app.routes.command_center_api import router as command_center_router
from app.routes import ctm_webhook_settings
from app.routes import live_coach_api
from app.routes import synth_report_api
from app.routes import ctm_dashboard_api
from app.routes import google_ads_dashboard_api
from app.routes import meta_dashboard_extensions_api
from app.routes import meta_dashboard_v2_api
from app.routes import meta_change_events_api
from app.routes.website_intake import router as website_intake_router
from app.middleware.activity_tracking import ActivityTrackingMiddleware
from app.middleware.auth_state import AuthStateMiddleware
from app.middleware.csrf_protection import CSRFProtectionMiddleware
from app.middleware.sticky_session import StickySessionMiddleware
from app.middleware.https_redirect import HTTPSRedirectMiddleware
from app.middleware.security_headers import SecurityHeadersMiddleware
from app.middleware.rate_limiting import install_rate_limiting

# Create tables
# TEMPORARILY DISABLED - Enable when database connection is fixed
# Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="ClearPath ML Analytics",
    description="Machine Learning API for ClearPath Marketing Analytics",
    version="0.1.0",
    redirect_slashes=False  # Avoid redirect loops with nginx proxy
)

# Log validated CORS origins at startup
_cors_origins = settings.get_allowed_origins
logger.info(f"CORS allowed origins ({len(_cors_origins)}): {_cors_origins}")

# Middleware is applied LIFO: last added = outermost = first to handle requests.
# CORS must be outermost so it adds Access-Control-Allow-Origin to ALL responses,
# including early rejections from CSRF/HTTPS middleware and 500s from inner layers.

# Innermost user middleware — runs last on request, first on response
app.add_middleware(HTTPSRedirectMiddleware)

# Add CSRF Protection Middleware
# Validates Origin header and requires X-Requested-With on state-changing requests
app.add_middleware(CSRFProtectionMiddleware)

# Add Security Headers Middleware (defense-in-depth — covers direct-to-backend requests)
app.add_middleware(SecurityHeadersMiddleware)

# Add Activity Tracking Middleware
app.add_middleware(ActivityTrackingMiddleware)

# Add Auth State Middleware (extracts user_id from JWT token, sets in request.state)
app.add_middleware(AuthStateMiddleware)

# Add Sticky Session Middleware (sets CLEARPATH_STICKY cookie so ALB routes
# subsequent requests to the same ECS task)
app.add_middleware(StickySessionMiddleware)

# Rate limiting (Phase 1 scaling plan). Installed AFTER auth_state so the
# limiter can key off request.state.user, and BEFORE cors so 429 responses
# get CORS headers. Exempts Twilio webhooks + live coach WS paths.
install_rate_limiting(app)

# CORS must be outermost — added last so it wraps everything else.
# This ensures CORS headers are present even when inner middleware returns early (403, 301, etc.)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Authorization", "Content-Type", "X-Requested-With",
        "X-Webhook-Secret", "X-API-Key", "X-Request-ID",
        "X-Facility-Id", "X-Org-Id",
        "sentry-trace", "baggage",
    ],
    expose_headers=[
        "X-New-Access-Token", "X-Token-Expires-In",
    ],
)

# CORS rejection logging — registered last so it runs outermost and can observe
# whether CORSMiddleware added Access-Control-Allow-Origin to the response.
@app.middleware("http")
async def log_cors_rejections(request: Request, call_next):
    response = await call_next(request)
    origin = request.headers.get("origin")
    if origin and "access-control-allow-origin" not in response.headers:
        forwarded = request.headers.get("x-forwarded-for")
        client_ip = forwarded.split(",")[0].strip() if forwarded else (
            request.client.host if request.client else "unknown"
        )
        logger.warning(
            f"CORS rejected: origin={origin}, path={request.url.path}, ip={client_ip}"
        )
    return response

logger.info(f"CORS configured with allowed origins: {settings.get_allowed_origins}")
logger.info("Activity tracking middleware enabled with auth state extraction")


# Add validation error handler to log full details
@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    """Log full validation error details for debugging"""
    logger.error(f"=== VALIDATION ERROR ===")
    logger.error(f"URL: {request.url}")
    logger.error(f"Method: {request.method}")
    logger.error(f"Errors: {exc.errors()}")
    try:
        body = await request.body()
        logger.error(f"Request body: {body.decode('utf-8')[:2000]}")  # First 2000 chars
    except Exception as e:
        logger.error(f"Could not read request body: {e}")

    return JSONResponse(
        status_code=422,
        content={"detail": jsonable_encoder(exc.errors(), custom_encoder={bytes: lambda b: b.decode("utf-8", errors="replace")})},
    )


# Catch-all so unhandled exceptions return a JSONResponse INSIDE the user
# middleware stack (CORS wraps it on the way out). Without this, Starlette's
# ServerErrorMiddleware — which sits OUTSIDE the user stack — returns a bare
# 500 with no Access-Control-Allow-Origin, and the browser reports a CORS
# error that masks the real failure. CRM testers were seeing exactly this
# on the pre-screen endpoint (issue 3.2 in the remediation plan).
@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    # HTTPException flows through FastAPI's built-in handler and reaches CORS
    # correctly on its own — don't intercept it here.
    from fastapi import HTTPException
    if isinstance(exc, HTTPException):
        raise exc

    logger.exception(
        f"=== UNHANDLED EXCEPTION === {request.method} {request.url.path}"
    )
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error"},
    )


# Include routers
app.include_router(auth_api.router)  # Authentication (public routes)
app.include_router(ml_api.router)
app.include_router(data_api.router)
app.include_router(llm_api.router)
app.include_router(database_explorer.router)
app.include_router(analytics_api.router)
app.include_router(conversation_api.router)  # Protected routes (requires authentication)
app.include_router(projects_api.router)  # Analyst V3 projects (folders) + pinned artifacts
app.include_router(notification_api.router)  # Notification endpoints
# Phase 7 Track A1 — workflow multipliers.
app.include_router(templates_api.router)  # Saved analyses (templates) + schedules + runs
app.include_router(notes_api.router)      # Inline per-message notes + FTS search
app.include_router(b_notes_api.router)    # B Notes — floating user notepad
# Also mount under /api so the frontend's /api/b-notes path resolves when
# requests go directly to the backend (e.g. local dev with VITE_API_URL set
# to http://localhost:8000, bypassing the Vite proxy that strips /api). Prod
# nginx strips /api before forwarding, so the bare-path mount covers prod;
# the /api mount covers direct-backend dev.
app.include_router(b_notes_api.router, prefix="/api")
# Phase 8 / Phase 10 — annotations + share-this-analysis.
app.include_router(chart_annotations_api.router)  # Per-org chart annotations (operational events)
app.include_router(analysis_share_api.router)     # PDF + public-link share for assistant messages
app.include_router(user_preferences_api.router)  # Per-user sync-across-devices preferences
app.include_router(data_validation.router)  # Data validation and accuracy verification
app.include_router(blogpost_api.router)  # Blogpost generation endpoints
app.include_router(googleads_api.router)  # Google Ads generation endpoints
app.include_router(call_analysis_api.router)  # ML-powered call analysis and recommendations
app.include_router(crm_lead_response_metrics.router)  # CRM lead response time and admission metrics
app.include_router(crm_router)  # CRM lead and call management (modular)
app.include_router(recommendation_feedback_api.router)  # Recommendation feedback and outcome tracking
app.include_router(manual_actions_api.router)  # Manual action tracking and outcome measurement
app.include_router(search_term_optimizer_api.router)  # Search term optimization API (Phase 5)
app.include_router(messaging_api.router)  # Team messaging (DMs, shared conversations, chat rooms)
app.include_router(prospector_router)  # Lead Prospector - Find businesses without websites (modular)
app.include_router(change_history_api.router)  # Change history and outcome tracking
app.include_router(tasks_api.router)  # Task management system
app.include_router(website_builder_router)  # Website Builder - Create and deploy Next.js websites (modular)
app.include_router(media_api.router)  # Media Generator - AI-powered ad creatives with Sora
app.include_router(job_status_api.router)  # Job Status Tracking - Real-time media generation progress
app.include_router(meta_api.router)  # Meta (Facebook/Instagram) Ads Dashboard
app.include_router(meta_analyst_api.router)  # Meta Ads AI Analyst
app.include_router(analyst_router, prefix="/analyst", tags=["AI Analyst v2"])  # Agentic AI Analyst
app.include_router(command_center_router, prefix="/command-center", tags=["Command Center"])  # Hero ribbon + brief + since-last-login
app.include_router(meta_ml_api.router)  # Meta Ads ML - Lead prediction, fatigue detection, demographics, anomalies
app.include_router(ben_router)  # B.E.N. - Benefits Eligibility Navigator (modular)
app.include_router(ai_analytics_api.router)  # AI Analytics - Visual pattern analysis with Claude Vision
app.include_router(visual_patterns_api.router)  # Visual Patterns - Winning pattern discovery for Media Generator
app.include_router(auto_dialer_router)  # Auto-Dialer - Transfer dialer for live reps (modular)
app.include_router(schedule_router)  # Schedule - Org admin shift management + rep slot self-claim
app.include_router(device_router)  # Device API - Mac Mini agent communication (heartbeat, message queue)
app.include_router(power_dialer_leads_api.router)  # Power Dialer Leads - Lead management, stats, status updates
app.include_router(message_templates_api.router)  # Message Templates - Mac Mini iMessage auto-messaging for leads
app.include_router(messenger_api.router)  # Messenger Dialer - Two-way SMS/iMessage conversations with leads
app.include_router(fb_messenger_api.router)  # Facebook Messenger - Two-way Messenger conversations with leads
app.include_router(admin_ws_api.router)  # Admin WebSocket - Real-time dialer dashboard for rep admins
app.include_router(live_coach_api.router)  # Live Call Coach - Real-time AI coaching for intake reps
app.include_router(synth_report_api.router)  # SynthReport - Unified Performance Dashboard + Attribution
app.include_router(ctm_dashboard_api.router)  # CTM Dashboard - Call tracking analytics from call_level_data
app.include_router(google_ads_dashboard_api.router)  # Google Ads Performance Dashboard (Exec/Campaigns/Keywords/Conversions/GA4)
app.include_router(meta_dashboard_extensions_api.router)  # Meta Ads Dashboard Extensions (video retention, copy A/B, lead forms)
app.include_router(meta_dashboard_v2_api.router)  # Meta Ads Dashboard V2 (account health + insights rail)
app.include_router(meta_change_events_api.router)  # Meta Ads Activity Log / Change History (Changes tab + annotation overlays)
app.include_router(website_intake_router)  # Website Intake - Public form submission endpoints for external facility websites
app.include_router(activity_api.router)  # Activity Monitoring - Real-time presence, usage analytics, security events
app.include_router(token_usage_api.router)  # Token Usage Analytics - LLM token usage tracking and cost analytics
app.include_router(saas_api.router)  # SaaS Platform - Multi-tenant marketing platform onboarding
app.include_router(saas_billing_api.router)  # SaaS Billing - Stripe subscription management
app.include_router(saas_meta_api.router)  # SaaS Meta Ads - Live Meta API data for SaaS users
app.include_router(saas_sync_api.router)  # SaaS Sync Management - Sync status, job tracking, trigger syncs
app.include_router(sync_monitor_api.router)  # Admin Sync Monitor - Cross-org sync health monitoring
app.include_router(meta_leads_api.router)  # Meta Lead Ads - Direct webhook from Facebook (replaces Zapier)
app.include_router(meta_leads_webhook_api.router)  # Meta Leads Webhook - Org-scoped leadgen webhooks + lead management
app.include_router(meta_forms_api.router)  # Meta Forms Settings - Admin-only CTM FormReactor URL mapping
app.include_router(meta_campaign_builder_api.router)  # Meta Campaign Builder - Create campaigns, ad sets, forms, ads
app.include_router(salesforce_webhook_api.router)  # Salesforce DNC Webhook - Block leads from SF status changes
app.include_router(ses_webhook_api.router)  # SES Webhook - Bounce/complaint feedback from SNS for suppression list
app.include_router(salesforce_mapping_api.router)  # Salesforce Field & Stage Mapping - Map org SF fields to standard concepts
app.include_router(legal_api.router)  # Legal Documents - Terms of Service, Privacy Policy
app.include_router(call_notes_analytics.router)  # Call Notes Analytics - Barriers and patterns from Salesforce data
app.include_router(saas_invitation_api.router)  # SaaS Team - Invitations and member management
app.include_router(saas_usage_api.router)  # SaaS Usage - Usage metering dashboard
app.include_router(saas_admin_api.router)  # SaaS Admin - Org admin console endpoints
app.include_router(saas_facilities_api.router)  # SaaS Facilities - Tenant-tier facility CRUD + ad-account assignment (Epic 12 Phase 2b)
from app.routes import benchmark_api
app.include_router(benchmark_api.router, prefix="/benchmark")  # Cross-Facility Benchmarking (Epic 12 Phase 5.1)
from app.routes import facility_goals_api
app.include_router(facility_goals_api.router)  # Per-Facility Goals (Epic 12 Phase 5.5)
from app.routes import kpi_thresholds_api
app.include_router(kpi_thresholds_api.router)  # Custom Benchmarks (Epic 12 — KPI threshold overrides)
from app.routes import org_economics_api
app.include_router(org_economics_api.router)  # Org Economics anchors + back-calc (Epic 12 — benchmarks economics)
app.include_router(saas_user_groups_api.router)  # SaaS User Groups - Org-scoped named user groups
app.include_router(saas_baa_api.router)  # SaaS BAA - HIPAA compliance posture, document, signatories, sub-processors
app.include_router(sso_api.router)  # SSO/SAML - Enterprise Single Sign-On authentication
app.include_router(saas_support_api.router)  # SaaS Support - Contact form and feature requests
app.include_router(audit_api.router, prefix="/saas/admin")  # Audit Trail - HIPAA-compliant audit log access
app.include_router(ctm_webhook_settings.router)  # CTM Webhook Integration - Per-org webhook config, tracking numbers, routing rules
app.include_router(admin_meta_transfer_api.router)  # Admin SF Lead Transfer - Cross-org Meta lead transfer config
app.include_router(admin_ctm_transfer_api.router)  # Admin CTM Call Transfer - Cross-org CTM call transfer config
app.include_router(admin_meta_pages_api.router)  # Admin Meta Pages - leadgen webhook subscription management
app.include_router(admin_orgs_api.router)  # Admin Orgs - cross-org overrides (Epic 12 Phase 6: facility cap)


# Request body size limit — 10 MB for API endpoints (defense-in-depth alongside nginx)
MAX_BODY_SIZE = 10 * 1024 * 1024  # 10 MB
# Paths exempt from the body size limit (file upload endpoints).
# Currently empty — re-add a path here if a future endpoint needs to accept
# bodies larger than MAX_BODY_SIZE.
_LARGE_UPLOAD_PATHS: set[str] = set()


@app.middleware("http")
async def limit_request_body(request: Request, call_next):
    if request.url.path in _LARGE_UPLOAD_PATHS:
        return await call_next(request)
    content_length = request.headers.get("content-length")
    if content_length and int(content_length) > MAX_BODY_SIZE:
        return JSONResponse(status_code=413, content={"detail": "Request body too large"})
    return await call_next(request)


# Prometheus middleware — always active so histogram data is collected for
# CloudWatch latency metrics. Scrape endpoints remain gated behind the flag.
from app.middleware.prometheus_metrics import PrometheusMiddleware
app.add_middleware(PrometheusMiddleware)

if os.getenv("ENABLE_INTERNAL_METRICS", "false").lower() in ("true", "1"):
    from app.routes import internal_metrics_api
    app.include_router(internal_metrics_api.router)
    from app.routes import prometheus_metrics_api
    app.include_router(prometheus_metrics_api.router)


@app.on_event("startup")
async def startup_salesforce_writeback_listeners():
    """Attach SQLAlchemy event listeners that enqueue CRM→SF writeback
    tasks on CRMEnhancement updates. See app/models/sqlalchemy_models_events.py
    for the listener implementations and the conflict-loop guard."""
    try:
        from app.models.sqlalchemy_models_events import attach_listeners
        attach_listeners()
    except Exception as e:
        logger.warning(f"[STARTUP] SF writeback listener attach failed (non-fatal): {e}")


@app.on_event("startup")
async def startup_encryption_checks():
    """Validate encryption keys are configured in production."""
    try:
        from app.core.encryption import require_encryption_in_production
        require_encryption_in_production()
        logger.info("[STARTUP] OAuth encryption configuration validated")
    except RuntimeError as e:
        logger.critical(f"[STARTUP] OAuth encryption check FAILED: {e}")
        raise

    try:
        from app.core.pii_encryption import require_pii_encryption_in_production
        require_pii_encryption_in_production()
        logger.info("[STARTUP] PII encryption configuration validated")
    except RuntimeError as e:
        logger.critical(f"[STARTUP] PII encryption check FAILED: {e}")
        raise


@app.on_event("startup")
async def startup_meta_webhook_check():
    """Validate Meta webhook secrets are configured in production."""
    env = os.getenv("ENVIRONMENT", "development")
    if env != "production":
        return

    missing = []
    if not os.getenv("META_WEBHOOK_VERIFY_TOKEN"):
        missing.append("META_WEBHOOK_VERIFY_TOKEN")
    if not os.getenv("META_APP_SECRET"):
        missing.append("META_APP_SECRET")

    if missing:
        msg = (
            f"[STARTUP] Meta webhook security check FAILED: "
            f"missing required env vars: {', '.join(missing)}"
        )
        logger.critical(msg)
        raise RuntimeError(msg)

    logger.info("[STARTUP] Meta webhook security configuration validated")


@app.on_event("startup")
async def startup_dialer_recovery():
    """
    On startup, check for orphaned dialer sessions in Redis whose owner instance
    died (lease expired). This enables session recovery after rolling deploys.
    """
    import asyncio
    try:
        from app.services.auto_dialer_service import INSTANCE_ID
        from app.services.dialer_redis_store import get_dialer_store
        store = get_dialer_store()
        logger.info(f"[STARTUP] Backend instance {INSTANCE_ID[:8]} checking for orphaned dialer sessions...")

        active_reps = store.get_active_rep_ids()
        if not active_reps:
            logger.info("[STARTUP] No active dialer sessions found in Redis")
            return

        orphaned = []
        for rep_id in active_reps:
            owner = store.get_session_owner(rep_id)
            if owner is None:  # Lease expired — previous instance died
                state = store.get_state(rep_id)
                if state and state.status.value in ("running", "paused"):
                    orphaned.append(rep_id)

        if orphaned:
            logger.warning(f"[STARTUP] Found {len(orphaned)} orphaned dialer sessions: {orphaned}")
            for rep_id in orphaned:
                meta = store.get_meta(rep_id)
                rep_name = meta.get("rep_name", f"Rep {rep_id}")
                logger.info(f"[STARTUP] Claiming orphaned session for rep {rep_id} ({rep_name})")
                if store.try_claim_session(rep_id, INSTANCE_ID):
                    logger.info(f"[STARTUP] Claimed session for rep {rep_id} — will require rep to reconnect")
                    # NOTE: We don't auto-restart the dialing loop here.
                    # The rep's WebSocket reconnect or next API call will resume it.
                    # For now, we just claim ownership so webhooks are routed correctly.
                else:
                    logger.info(f"[STARTUP] Could not claim session for rep {rep_id} — another instance got it")
        else:
            logger.info(f"[STARTUP] All {len(active_reps)} active sessions have live owners")
    except Exception as e:
        logger.warning(f"[STARTUP] Dialer session recovery check failed (non-fatal): {e}")

    # Start Redis pub/sub listener for cross-instance WebSocket broadcasting
    try:
        from app.routes.admin_ws_api import schedule_pubsub_listener
        schedule_pubsub_listener()
    except Exception as e:
        logger.warning(f"[STARTUP] Redis pub/sub listener failed to start (non-fatal): {e}")


@app.on_event("shutdown")
async def shutdown_integrations():
    """Close shared HTTP clients gracefully on app shutdown."""
    try:
        from app.integrations.clickup_client import clickup_client
        await clickup_client.close()
        logger.info("[SHUTDOWN] ClickUp HTTP client closed")
    except Exception as e:
        logger.warning(f"[SHUTDOWN] ClickUp client close failed (non-fatal): {e}")


@app.on_event("shutdown")
async def shutdown_dialer_sessions():
    """
    Release dialer session leases owned by this instance on SIGTERM.

    Without this, when ECS rolls or scales in, the 60s Redis lease expires
    passively — leaving the session orphaned for up to 60s before a new
    task can claim it. By explicitly releasing on shutdown we hand off
    within seconds, so scale events don't drop calls.
    """
    try:
        from app.services.auto_dialer_service import (
            INSTANCE_ID,
            RepDialerSessionManager,
        )
        from app.services.dialer_redis_store import get_dialer_store

        manager = RepDialerSessionManager.get_instance_sync()
        local_sessions = manager.get_all_sessions()
        if not local_sessions:
            logger.info(f"[SHUTDOWN] Instance {INSTANCE_ID[:8]} had no local dialer sessions")
            return

        store = get_dialer_store()
        released = 0
        for rep_id in list(local_sessions.keys()):
            try:
                store.release_session(rep_id, INSTANCE_ID)
                released += 1
            except Exception as e:
                logger.warning(f"[SHUTDOWN] Failed to release lease for rep {rep_id}: {e}")

        logger.info(
            f"[SHUTDOWN] Instance {INSTANCE_ID[:8]} released {released}/{len(local_sessions)} "
            f"dialer session leases; new instances can claim within seconds"
        )
    except Exception as e:
        logger.warning(f"[SHUTDOWN] Dialer session release failed (non-fatal): {e}")


@app.get("/")
async def root():
    return {
        "message": "ClearPath ML Analytics API",
        "version": "0.1.0",
        "status": "running",
        "docs": "/docs",
        "health": "/health"
    }


_redis_health_client = None


def _health_redis_client():
    """Return a cached Redis client for health checks (avoids per-request connection churn)."""
    global _redis_health_client
    if _redis_health_client is None:
        import redis as _redis
        _redis_health_client = _redis.from_url(
            settings.REDIS_URL, socket_connect_timeout=2, socket_timeout=2
        )
    return _redis_health_client


@app.get("/health")
async def health_check():
    """
    Health check endpoint.

    IMPORTANT: Does NOT use Depends(get_db) — manages its own short-lived session.
    If the connection pool is exhausted, returns 200 with database="degraded"
    instead of failing. This prevents the ALB from killing the container during
    transient pool exhaustion, which would cause cascading failures.
    """
    health_status = {
        "status": "healthy",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "service": "ml-analytics-api",
        "version": settings.APP_VERSION,
        "checks": {"application": "ready"}
    }

    # Database check
    try:
        db = SessionLocal()
        try:
            result = db.execute(text("SELECT 1 as health_check"))
            row = result.fetchone()
            health_status["checks"]["database"] = "healthy" if (row and row[0] == 1) else "degraded"
        finally:
            db.close()
    except Exception:
        health_status["checks"]["database"] = "degraded"

    # Redis check (reuses cached client to avoid connection churn from ALB)
    try:
        _health_redis_client().ping()
        health_status["checks"]["redis"] = "healthy"
    except Exception:
        health_status["checks"]["redis"] = "degraded"

    # Encryption check
    try:
        from app.core.encryption import is_encryption_enabled
        health_status["checks"]["encryption"] = "healthy" if is_encryption_enabled() else "degraded"
    except Exception:
        health_status["checks"]["encryption"] = "degraded"

    # Overall status: degraded if any check is degraded
    if any(v == "degraded" for v in health_status["checks"].values()):
        health_status["status"] = "degraded"

    return health_status


if __name__ == "__main__":
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
