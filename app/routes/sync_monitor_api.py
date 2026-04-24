"""
Admin Sync Monitor API Routes

Cross-organization sync monitoring for ClearPath super admins.
Provides overview of all orgs' sync health, drill-down into individual orgs,
cross-org job feed, and Celery worker/Beat task status.

Auth: get_current_admin_user (internal admin role only)
"""

import asyncio
import os
import threading
import time
from datetime import datetime, date, timedelta
from typing import Optional, List, Any

import redis
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from loguru import logger
from sqlalchemy.orm import Session
from sqlalchemy import func, case, and_

from app.routes.saas_sync_api import SyncMetricsResponse, _compute_sync_metrics

from app.db.session import get_db
from app.core.security import get_current_admin_user
from app.models.sqlalchemy_models import (
    User,
    Organization,
    OrganizationMetaAdsAccount,
    OrganizationGoogleAdsAccount,
    OrganizationGA4Account,
    OrganizationOAuthConnection,
    DataSyncJob,
)

router = APIRouter(prefix="/admin/sync-monitor", tags=["Admin Sync Monitor"])


# =============================================================================
# Pydantic Schemas
# =============================================================================

class OrgSyncOverview(BaseModel):
    organization_id: str
    organization_name: str
    meta_accounts_count: int = 0
    google_accounts_count: int = 0
    ga4_accounts_count: int = 0
    salesforce_connected: bool = False
    salesforce_healthy: bool = False
    ctm_connected: bool = False
    ctm_healthy: bool = False
    active_jobs: int = 0
    failing_accounts: int = 0
    stale_accounts: int = 0
    warning_accounts: int = 0
    last_activity: Optional[datetime] = None
    status: str  # healthy, syncing, failing, stale, warning, no_accounts


class SyncMonitorOverviewResponse(BaseModel):
    organizations: List[OrgSyncOverview]
    total_active_jobs: int
    total_failing_accounts: int
    total_stale_accounts: int = 0
    total_warning_accounts: int = 0


class AccountHealthDetail(BaseModel):
    account_id: str
    account_name: Optional[str] = None
    platform: str
    organization_id: str
    organization_name: Optional[str] = None
    status: str  # healthy, warning, stale, failing, inactive, disabled
    consecutive_failures: int = 0
    last_sync_at: Optional[datetime] = None
    last_sync_error: Optional[str] = None
    hours_since_sync: Optional[int] = None


class ConnectionHealthResponse(BaseModel):
    total_accounts: int
    healthy: int
    warning: int
    stale: int
    failing: int
    inactive: int
    accounts: List[AccountHealthDetail]
    checked_at: datetime


class AdminSyncJobSummary(BaseModel):
    id: str
    organization_id: str
    organization_name: Optional[str] = None
    platform: str
    job_type: str
    account_id: Optional[str] = None
    status: str
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    processed_items: int = 0
    total_items: Optional[int] = None
    failed_items: int = 0
    error_message: Optional[str] = None
    error_details: Optional[dict] = None
    progress_details: Optional[dict] = None
    date_start: Optional[date] = None
    date_end: Optional[date] = None
    retry_count: int = 0
    max_retries: int = 3
    worker_codebase: Optional[str] = None
    created_at: datetime
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class AdminConnectedAccountStatus(BaseModel):
    id: str
    platform: str
    account_id: str
    account_name: Optional[str] = None
    is_active: bool
    sync_enabled: bool
    last_sync_at: Optional[datetime] = None
    last_sync_status: Optional[str] = None
    last_sync_error: Optional[str] = None
    historical_sync_status: Optional[str] = None
    historical_sync_completed_at: Optional[datetime] = None
    consecutive_failures: int = 0
    connected_at: Optional[datetime] = None


class AdminOrgStatusResponse(BaseModel):
    organization_id: str
    organization_name: str
    connected_accounts: List[AdminConnectedAccountStatus]
    recent_jobs: List[AdminSyncJobSummary]
    active_jobs_count: int


# --- Worker status schemas ---

class BeatTaskStatus(BaseModel):
    task_name: str
    schedule_display: str
    category: str  # sync, health, ml, monitoring, messaging, activity
    last_run_at: Optional[datetime] = None
    status: str  # healthy, stale, unknown


class WorkerStatusResponse(BaseModel):
    celery_workers: dict  # worker_name -> {active, reserved}
    worker_count: int
    total_active_tasks: int
    beat_tasks: List[BeatTaskStatus]
    meta_sync_health: dict
    checked_at: datetime


# =============================================================================
# Endpoints
# =============================================================================

@router.get("/overview", response_model=SyncMonitorOverviewResponse)
async def get_sync_overview(
    current_user: User = Depends(get_current_admin_user),
    db: Session = Depends(get_db),
):
    """Get sync health overview for ALL organizations."""
    orgs = db.query(Organization).filter(
        Organization.subscription_status == 'active'
    ).order_by(Organization.name).limit(500).all()

    now = datetime.utcnow()
    stale_cutoff = now - timedelta(hours=48)

    result: List[OrgSyncOverview] = []
    total_active = 0
    total_failing = 0
    total_stale = 0
    total_warning = 0

    for org in orgs:
        # Count accounts per platform
        meta_count = db.query(func.count(OrganizationMetaAdsAccount.id)).filter(
            OrganizationMetaAdsAccount.organization_id == org.id,
        ).scalar() or 0

        google_count = db.query(func.count(OrganizationGoogleAdsAccount.id)).filter(
            OrganizationGoogleAdsAccount.organization_id == org.id,
        ).scalar() or 0

        ga4_count = db.query(func.count(OrganizationGA4Account.id)).filter(
            OrganizationGA4Account.organization_id == org.id,
        ).scalar() or 0

        # OAuth connections for SF/CTM
        sf_conn = db.query(OrganizationOAuthConnection).filter(
            OrganizationOAuthConnection.organization_id == org.id,
            OrganizationOAuthConnection.service == "salesforce",
            OrganizationOAuthConnection.is_connected == True,
        ).first()

        ctm_conn = db.query(OrganizationOAuthConnection).filter(
            OrganizationOAuthConnection.organization_id == org.id,
            OrganizationOAuthConnection.service == "ctm",
            OrganizationOAuthConnection.is_connected == True,
        ).first()

        has_any = meta_count > 0 or google_count > 0 or ga4_count > 0 or sf_conn or ctm_conn

        if not has_any:
            result.append(OrgSyncOverview(
                organization_id=org.id,
                organization_name=org.name,
                status="no_accounts",
            ))
            continue

        # Active jobs
        active_jobs = db.query(func.count(DataSyncJob.id)).filter(
            DataSyncJob.organization_id == org.id,
            DataSyncJob.status.in_(["pending", "running"]),
        ).scalar() or 0

        # --- Failing accounts (3+ consecutive failures) ---
        meta_failing = db.query(func.count(OrganizationMetaAdsAccount.id)).filter(
            OrganizationMetaAdsAccount.organization_id == org.id,
            OrganizationMetaAdsAccount.is_active == True,
            OrganizationMetaAdsAccount.consecutive_failures >= 3,
        ).scalar() or 0

        google_failing = db.query(func.count(OrganizationGoogleAdsAccount.id)).filter(
            OrganizationGoogleAdsAccount.organization_id == org.id,
            OrganizationGoogleAdsAccount.is_active == True,
            OrganizationGoogleAdsAccount.consecutive_failures >= 3,
        ).scalar() or 0

        ga4_failing = db.query(func.count(OrganizationGA4Account.id)).filter(
            OrganizationGA4Account.organization_id == org.id,
            OrganizationGA4Account.is_active == True,
            OrganizationGA4Account.consecutive_failures >= 3,
        ).scalar() or 0

        failing = meta_failing + google_failing + ga4_failing

        # --- Warning accounts (1-2 consecutive failures) ---
        meta_warning = db.query(func.count(OrganizationMetaAdsAccount.id)).filter(
            OrganizationMetaAdsAccount.organization_id == org.id,
            OrganizationMetaAdsAccount.is_active == True,
            OrganizationMetaAdsAccount.consecutive_failures >= 1,
            OrganizationMetaAdsAccount.consecutive_failures < 3,
        ).scalar() or 0

        google_warning = db.query(func.count(OrganizationGoogleAdsAccount.id)).filter(
            OrganizationGoogleAdsAccount.organization_id == org.id,
            OrganizationGoogleAdsAccount.is_active == True,
            OrganizationGoogleAdsAccount.consecutive_failures >= 1,
            OrganizationGoogleAdsAccount.consecutive_failures < 3,
        ).scalar() or 0

        ga4_warning = db.query(func.count(OrganizationGA4Account.id)).filter(
            OrganizationGA4Account.organization_id == org.id,
            OrganizationGA4Account.is_active == True,
            OrganizationGA4Account.consecutive_failures >= 1,
            OrganizationGA4Account.consecutive_failures < 3,
        ).scalar() or 0

        warning = meta_warning + google_warning + ga4_warning

        # --- Stale accounts (active + sync_enabled, no sync in 48h, not failing) ---
        meta_stale = db.query(func.count(OrganizationMetaAdsAccount.id)).filter(
            OrganizationMetaAdsAccount.organization_id == org.id,
            OrganizationMetaAdsAccount.is_active == True,
            OrganizationMetaAdsAccount.sync_enabled == True,
            OrganizationMetaAdsAccount.consecutive_failures < 3,
            (OrganizationMetaAdsAccount.last_sync_at < stale_cutoff) | (OrganizationMetaAdsAccount.last_sync_at == None),
        ).scalar() or 0

        google_stale = db.query(func.count(OrganizationGoogleAdsAccount.id)).filter(
            OrganizationGoogleAdsAccount.organization_id == org.id,
            OrganizationGoogleAdsAccount.is_active == True,
            OrganizationGoogleAdsAccount.sync_enabled == True,
            OrganizationGoogleAdsAccount.consecutive_failures < 3,
            (OrganizationGoogleAdsAccount.last_sync_at < stale_cutoff) | (OrganizationGoogleAdsAccount.last_sync_at == None),
        ).scalar() or 0

        ga4_stale = db.query(func.count(OrganizationGA4Account.id)).filter(
            OrganizationGA4Account.organization_id == org.id,
            OrganizationGA4Account.is_active == True,
            OrganizationGA4Account.sync_enabled == True,
            OrganizationGA4Account.consecutive_failures < 3,
            (OrganizationGA4Account.last_sync_at < stale_cutoff) | (OrganizationGA4Account.last_sync_at == None),
        ).scalar() or 0

        stale = meta_stale + google_stale + ga4_stale

        # SF/CTM health: derive from actual DataSyncJob records (more reliable than stale is_healthy flag)
        sf_healthy = False
        ctm_healthy = False
        if sf_conn:
            recent_sf_sync = db.query(DataSyncJob.id).filter(
                DataSyncJob.organization_id == org.id,
                DataSyncJob.platform == "salesforce",
                DataSyncJob.status == "completed",
                DataSyncJob.completed_at >= stale_cutoff,
            ).first()
            sf_healthy = recent_sf_sync is not None
            if not sf_healthy:
                failing += 1
        if ctm_conn:
            recent_ctm_sync = db.query(DataSyncJob.id).filter(
                DataSyncJob.organization_id == org.id,
                DataSyncJob.platform == "ctm",
                DataSyncJob.status == "completed",
                DataSyncJob.completed_at >= stale_cutoff,
            ).first()
            ctm_healthy = recent_ctm_sync is not None
            if not ctm_healthy:
                failing += 1

        # Last activity
        last_job = db.query(DataSyncJob.created_at).filter(
            DataSyncJob.organization_id == org.id,
        ).order_by(DataSyncJob.created_at.desc()).first()
        last_activity = last_job[0] if last_job else None

        # Determine status (priority: failing > stale > warning > syncing > healthy)
        if failing > 0:
            status = "failing"
        elif stale > 0:
            status = "stale"
        elif warning > 0:
            status = "warning"
        elif active_jobs > 0:
            status = "syncing"
        else:
            status = "healthy"

        total_active += active_jobs
        total_failing += failing
        total_stale += stale
        total_warning += warning

        result.append(OrgSyncOverview(
            organization_id=org.id,
            organization_name=org.name,
            meta_accounts_count=meta_count,
            google_accounts_count=google_count,
            ga4_accounts_count=ga4_count,
            salesforce_connected=bool(sf_conn),
            salesforce_healthy=sf_healthy,
            ctm_connected=bool(ctm_conn),
            ctm_healthy=ctm_healthy,
            active_jobs=active_jobs,
            failing_accounts=failing,
            stale_accounts=stale,
            warning_accounts=warning,
            last_activity=last_activity,
            status=status,
        ))

    return SyncMonitorOverviewResponse(
        organizations=result,
        total_active_jobs=total_active,
        total_failing_accounts=total_failing,
        total_stale_accounts=total_stale,
        total_warning_accounts=total_warning,
    )


@router.get("/orgs/{org_id}/status", response_model=AdminOrgStatusResponse)
async def get_org_sync_status(
    org_id: str,
    current_user: User = Depends(get_current_admin_user),
    db: Session = Depends(get_db),
):
    """Get detailed sync status for a specific organization (admin bypass)."""
    org = db.query(Organization).filter(Organization.id == org_id).first()
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")

    accounts = _build_admin_account_list(org_id, db)

    jobs = (
        db.query(DataSyncJob)
        .filter(DataSyncJob.organization_id == org_id)
        .order_by(DataSyncJob.created_at.desc())
        .limit(50)
        .all()
    )

    active_count = sum(1 for j in jobs if j.status in ("pending", "running"))

    return AdminOrgStatusResponse(
        organization_id=org.id,
        organization_name=org.name,
        connected_accounts=accounts,
        recent_jobs=[_serialize_admin_job(j, org.name) for j in jobs],
        active_jobs_count=active_count,
    )


@router.get("/jobs", response_model=List[AdminSyncJobSummary])
async def list_all_sync_jobs(
    org_id: Optional[str] = None,
    platform: Optional[str] = None,
    status_filter: Optional[str] = None,
    limit: int = 50,
    current_user: User = Depends(get_current_admin_user),
    db: Session = Depends(get_db),
):
    """List sync jobs across all organizations with filters."""
    query = db.query(DataSyncJob)

    if org_id:
        query = query.filter(DataSyncJob.organization_id == org_id)
    if platform:
        query = query.filter(DataSyncJob.platform == platform)
    if status_filter:
        query = query.filter(DataSyncJob.status == status_filter)

    jobs = query.order_by(DataSyncJob.created_at.desc()).limit(min(limit, 200)).all()

    # Batch-fetch org names
    org_ids = list({j.organization_id for j in jobs if j.organization_id})
    org_map = {}
    if org_ids:
        orgs_q = db.query(Organization.id, Organization.name).filter(
            Organization.id.in_(org_ids)
        ).all()
        org_map = {o.id: o.name for o in orgs_q}

    return [_serialize_admin_job(j, org_map.get(j.organization_id)) for j in jobs]


@router.get("/metrics", response_model=SyncMetricsResponse)
async def get_admin_sync_metrics(
    org_id: Optional[str] = None,
    current_user: User = Depends(get_current_admin_user),
    db: Session = Depends(get_db),
):
    """Get aggregated sync metrics. If org_id is provided, scoped to that org. Otherwise global."""
    if org_id:
        return _compute_sync_metrics(org_id, db, is_admin_global=False)
    return _compute_sync_metrics("", db, is_admin_global=True)


@router.get("/orgs/{org_id}/accounts/{account_id}/history", response_model=List[AdminSyncJobSummary])
async def get_admin_account_history(
    org_id: str,
    account_id: str,
    limit: int = 20,
    current_user: User = Depends(get_current_admin_user),
    db: Session = Depends(get_db),
):
    """Get sync job history for a specific account (admin view)."""
    org = db.query(Organization).filter(Organization.id == org_id).first()
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")

    jobs = (
        db.query(DataSyncJob)
        .filter(
            DataSyncJob.organization_id == org_id,
            DataSyncJob.account_id == account_id,
        )
        .order_by(DataSyncJob.created_at.desc())
        .limit(min(limit, 100))
        .all()
    )
    return [_serialize_admin_job(j, org.name) for j in jobs]


@router.get("/health", response_model=ConnectionHealthResponse)
async def get_connection_health(
    current_user: User = Depends(get_current_admin_user),
    db: Session = Depends(get_db),
):
    """Get detailed connection health across all organizations."""
    now = datetime.utcnow()
    stale_cutoff = now - timedelta(hours=48)

    orgs = db.query(Organization.id, Organization.name).filter(
        Organization.subscription_status == 'active'
    ).all()
    org_map = {o.id: o.name for o in orgs}
    org_ids = list(org_map.keys())

    accounts: List[AccountHealthDetail] = []
    counts = {"healthy": 0, "warning": 0, "stale": 0, "failing": 0, "inactive": 0}

    # Meta accounts
    meta_accounts = db.query(OrganizationMetaAdsAccount).filter(
        OrganizationMetaAdsAccount.organization_id.in_(org_ids),
    ).all()
    for a in meta_accounts:
        detail = _evaluate_account_health(
            account_id=a.account_id,
            account_name=a.account_name,
            platform="meta_ads",
            organization_id=a.organization_id,
            organization_name=org_map.get(a.organization_id),
            is_active=a.is_active,
            sync_enabled=a.sync_enabled,
            consecutive_failures=a.consecutive_failures or 0,
            last_sync_at=a.last_sync_at,
            last_sync_error=a.last_sync_error,
            now=now,
            stale_cutoff=stale_cutoff,
        )
        accounts.append(detail)
        counts[detail.status] = counts.get(detail.status, 0) + 1

    # Google accounts
    google_accounts = db.query(OrganizationGoogleAdsAccount).filter(
        OrganizationGoogleAdsAccount.organization_id.in_(org_ids),
    ).all()
    for a in google_accounts:
        detail = _evaluate_account_health(
            account_id=str(a.customer_id),
            account_name=a.customer_name,
            platform="google_ads",
            organization_id=a.organization_id,
            organization_name=org_map.get(a.organization_id),
            is_active=a.is_active,
            sync_enabled=a.sync_enabled,
            consecutive_failures=a.consecutive_failures or 0,
            last_sync_at=a.last_sync_at,
            last_sync_error=a.last_sync_error,
            now=now,
            stale_cutoff=stale_cutoff,
        )
        accounts.append(detail)
        counts[detail.status] = counts.get(detail.status, 0) + 1

    # GA4 accounts
    ga4_accounts = db.query(OrganizationGA4Account).filter(
        OrganizationGA4Account.organization_id.in_(org_ids),
    ).all()
    for a in ga4_accounts:
        detail = _evaluate_account_health(
            account_id=a.property_id,
            account_name=a.property_name,
            platform="ga4",
            organization_id=a.organization_id,
            organization_name=org_map.get(a.organization_id),
            is_active=a.is_active,
            sync_enabled=a.sync_enabled,
            consecutive_failures=a.consecutive_failures or 0,
            last_sync_at=a.last_sync_at,
            last_sync_error=a.last_sync_error,
            now=now,
            stale_cutoff=stale_cutoff,
        )
        accounts.append(detail)
        counts[detail.status] = counts.get(detail.status, 0) + 1

    # Salesforce + CTM via OAuth connections
    oauth_conns = db.query(OrganizationOAuthConnection).filter(
        OrganizationOAuthConnection.organization_id.in_(org_ids),
        OrganizationOAuthConnection.service.in_(["salesforce", "ctm"]),
        OrganizationOAuthConnection.is_connected == True,
    ).all()
    for conn in oauth_conns:
        # Derive health from actual DataSyncJob records (not stale is_healthy flag)
        last_completed = db.query(DataSyncJob.completed_at).filter(
            DataSyncJob.organization_id == conn.organization_id,
            DataSyncJob.platform == conn.service,
            DataSyncJob.status == "completed",
        ).order_by(DataSyncJob.completed_at.desc()).first()

        actual_last_sync = last_completed[0] if last_completed else None

        if actual_last_sync and actual_last_sync >= stale_cutoff:
            status = "healthy"
        elif actual_last_sync and actual_last_sync < stale_cutoff:
            status = "stale"
        else:
            status = "failing"

        hours_since = None
        if actual_last_sync:
            hours_since = int((now - actual_last_sync).total_seconds() / 3600)

        recent_failures = db.query(func.count(DataSyncJob.id)).filter(
            DataSyncJob.organization_id == conn.organization_id,
            DataSyncJob.platform == conn.service,
            DataSyncJob.status == "failed",
            DataSyncJob.created_at >= stale_cutoff,
        ).scalar() or 0

        detail = AccountHealthDetail(
            account_id=conn.account_id or conn.id,
            account_name=conn.label or conn.account_name or conn.service.upper(),
            platform=conn.service,
            organization_id=conn.organization_id,
            organization_name=org_map.get(conn.organization_id),
            status=status,
            consecutive_failures=recent_failures,
            last_sync_at=actual_last_sync,
            last_sync_error=conn.error_message if status != "healthy" else None,
            hours_since_sync=hours_since,
        )
        accounts.append(detail)
        counts[detail.status] = counts.get(detail.status, 0) + 1

    # Sort: failing first, then stale, warning, inactive, healthy
    status_order = {"failing": 0, "stale": 1, "warning": 2, "inactive": 3, "disabled": 4, "healthy": 5}
    accounts.sort(key=lambda x: status_order.get(x.status, 99))

    return ConnectionHealthResponse(
        total_accounts=len(accounts),
        healthy=counts.get("healthy", 0),
        warning=counts.get("warning", 0),
        stale=counts.get("stale", 0),
        failing=counts.get("failing", 0),
        inactive=counts.get("inactive", 0) + counts.get("disabled", 0),
        accounts=accounts,
        checked_at=now,
    )


# =============================================================================
# Worker Status Endpoint
# =============================================================================

# Celery inspect cache (same pattern as internal_metrics_api.py)
# worker-safe: 10s cache for slow RPC; per-worker fragmentation is fine.
_celery_cache: dict[str, Any] = {"data": None, "ts": 0.0}
_celery_lock = threading.Lock()
_CELERY_CACHE_TTL = 10.0


def _fetch_celery_stats() -> dict[str, Any]:
    """Synchronous Celery inspect — runs in a thread via asyncio.to_thread."""
    try:
        from app.workers.celery_app import celery_app as _celery

        now = time.monotonic()
        with _celery_lock:
            if _celery_cache["data"] is not None and (now - _celery_cache["ts"]) < _CELERY_CACHE_TTL:
                return _celery_cache["data"]

        inspector = _celery.control.inspect(timeout=3)
        active = inspector.active() or {}
        reserved = inspector.reserved() or {}

        workers = {}
        for worker_name in set(list(active.keys()) + list(reserved.keys())):
            workers[worker_name] = {
                "active": len(active.get(worker_name, [])),
                "reserved": len(reserved.get(worker_name, [])),
            }

        result = {
            "worker_count": len(workers),
            "total_active": sum(w["active"] for w in workers.values()),
            "total_reserved": sum(w["reserved"] for w in workers.values()),
            "workers": workers,
        }

        with _celery_lock:
            _celery_cache["data"] = result
            _celery_cache["ts"] = now
        return result
    except Exception as e:
        logger.debug(f"Celery inspect failed: {e}")
        return {
            "worker_count": 0,
            "total_active": 0,
            "total_reserved": 0,
            "workers": {},
            "error": str(e),
        }


# Beat task metadata: task_name -> (display schedule, category, expected_interval_seconds)
_BEAT_TASK_META = {
    "meta-leads-sync": ("Every 3 min", "sync", 180),
    "check-connection-health": ("Every 6h at :15", "health", 6 * 3600),
    "notify-failing-connections": ("Daily 9 AM UTC", "health", 24 * 3600),
    "check-meta-sync-health": ("Every 15 min", "health", 15 * 60),
    "publish-queue-depth": ("Every 60s", "monitoring", 60),
    "activity-batch-insert": ("Every 30s", "activity", 30),
    "mac-mini-poll-messages": ("Every 30s", "messaging", 30),
    "mac-mini-health-check": ("Every 60s", "monitoring", 60),
    "measure-recommendation-outcomes": ("Daily 3 AM", "ml", 24 * 3600),
    "measure-group-outcomes": ("Daily 3:05 AM", "ml", 24 * 3600),
    "retrain-ml-models": ("Weekly Sun 2 AM", "ml", 7 * 24 * 3600),
    "learn-from-feedback": ("Daily 5 AM", "ml", 24 * 3600),
    "optimize-search-terms-weekly": ("Weekly Sat 2:30 AM", "ml", 7 * 24 * 3600),
    "measure-search-term-recommendations": ("Daily 6 AM", "ml", 24 * 3600),
    "extract-search-term-learnings": ("Daily 6:30 AM", "ml", 24 * 3600),
    "analyze-search-term-success": ("Daily 7 AM", "ml", 24 * 3600),
    "analyze-search-term-trends": ("Weekly Mon 3 AM", "ml", 7 * 24 * 3600),
    "sync-fireflies-daily": ("Daily 6 PM", "sync", 24 * 3600),
    "link-recommendations-to-changes": ("Daily 3:15 AM", "ml", 24 * 3600),
    "extract-change-learnings": ("Daily 4 AM", "ml", 24 * 3600),
    "analyze-recommendation-success": ("Daily 4:30 AM", "ml", 24 * 3600),
    "retrain-with-feedback": ("Weekly Sun 5 AM", "ml", 7 * 24 * 3600),
    "measure-manual-actions": ("Daily 4 AM", "ml", 24 * 3600),
    "ben-auto-reverify-census": ("Daily 8 AM", "sync", 24 * 3600),
    "ben-check-expiring-coverage": ("Weekly Mon 9 AM", "sync", 7 * 24 * 3600),
    "daily-visual-analysis-and-grading": ("Daily 1 AM", "ml", 24 * 3600),
    "collect-copy-performance-daily": ("Daily 7:30 AM", "ml", 24 * 3600),
    "retrain-copy-weights-weekly": ("Weekly Sun 6 AM", "ml", 7 * 24 * 3600),
    "activity-daily-report": ("Daily 1 AM", "activity", 24 * 3600),
    "activity-cleanup-old": ("Weekly Sun 3 AM", "activity", 7 * 24 * 3600),
    "activity-cleanup-security-events": ("Monthly 1st 4 AM", "activity", 30 * 24 * 3600),
    "retrain-meta-ml-models-weekly": ("Weekly Sun 1:30 AM", "ml", 7 * 24 * 3600),
    "meta-daily-anomaly-check": ("Daily 10 AM", "ml", 24 * 3600),
    "backfill-ml-prediction-actuals": ("Daily 5:30 AM", "ml", 24 * 3600),
    "embed-new-call-notes-daily": ("Daily 7 AM", "ml", 24 * 3600),
    "mac-mini-cleanup-health-logs": ("Daily 2 AM", "monitoring", 24 * 3600),
    "weekly-insight-digest": ("Weekly Mon 7 AM", "ml", 7 * 24 * 3600),
    "evaluate-learning-quality": ("Weekly Sun 6:15 AM", "ml", 7 * 24 * 3600),
}


def _get_redis_client():
    """Get Redis client for reading heartbeats."""
    redis_url = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    try:
        client = redis.from_url(redis_url, decode_responses=True)
        client.ping()
        return client
    except Exception:
        return None


def _get_beat_task_statuses(r) -> List[BeatTaskStatus]:
    """Build Beat task status list from static config + Redis heartbeats."""
    now = datetime.utcnow()
    tasks = []

    for task_key, (schedule_display, category, expected_interval) in _BEAT_TASK_META.items():
        last_run_at = None
        status = "unknown"

        if r:
            heartbeat_val = r.get(f"worker_heartbeat:{task_key}")
            if heartbeat_val:
                try:
                    last_run_at = datetime.utcfromtimestamp(int(heartbeat_val))
                    elapsed = (now - last_run_at).total_seconds()
                    # Stale if heartbeat > 3x expected interval
                    if elapsed > expected_interval * 3:
                        status = "stale"
                    else:
                        status = "healthy"
                except (ValueError, TypeError):
                    pass

        tasks.append(BeatTaskStatus(
            task_name=task_key,
            schedule_display=schedule_display,
            category=category,
            last_run_at=last_run_at,
            status=status,
        ))

    return tasks


def _get_meta_sync_health(r) -> dict:
    """Read meta leads sync health from Redis keys."""
    if not r:
        return {"status": "unknown", "reason": "redis_unavailable"}

    last_run = r.get("meta_sync:last_run_at")
    last_synced = r.get("meta_sync:last_run_synced")
    last_status = r.get("meta_sync:last_run_status")

    if not last_run:
        return {"status": "unknown", "reason": "no_heartbeat"}

    try:
        last_run_dt = datetime.utcfromtimestamp(int(last_run))
        stale_minutes = (datetime.utcnow() - last_run_dt).total_seconds() / 60
        return {
            "status": "healthy" if stale_minutes < 10 else "stale",
            "last_run_at": last_run_dt.isoformat(),
            "stale_minutes": round(stale_minutes, 1),
            "last_synced": last_synced or "unknown",
            "last_status": last_status or "unknown",
        }
    except (ValueError, TypeError):
        return {"status": "unknown", "reason": "invalid_heartbeat"}


@router.get("/workers", response_model=WorkerStatusResponse)
async def get_worker_status(
    current_user: User = Depends(get_current_admin_user),
):
    """Get Celery worker status, Beat task schedule, and meta sync health."""
    # Celery inspect (run in thread to avoid blocking)
    celery_stats = await asyncio.to_thread(_fetch_celery_stats)

    # Redis-based heartbeats
    r = _get_redis_client()
    beat_tasks = _get_beat_task_statuses(r)
    meta_health = _get_meta_sync_health(r)

    return WorkerStatusResponse(
        celery_workers=celery_stats.get("workers", {}),
        worker_count=celery_stats.get("worker_count", 0),
        total_active_tasks=celery_stats.get("total_active", 0),
        beat_tasks=beat_tasks,
        meta_sync_health=meta_health,
        checked_at=datetime.utcnow(),
    )


# =============================================================================
# Helpers
# =============================================================================

def _evaluate_account_health(
    account_id: str,
    account_name: Optional[str],
    platform: str,
    organization_id: str,
    organization_name: Optional[str],
    is_active: bool,
    sync_enabled: bool,
    consecutive_failures: int,
    last_sync_at: Optional[datetime],
    last_sync_error: Optional[str],
    now: datetime,
    stale_cutoff: datetime,
) -> AccountHealthDetail:
    """Evaluate a single account's health status."""
    hours_since = None
    if last_sync_at:
        hours_since = int((now - last_sync_at).total_seconds() / 3600)

    if not is_active:
        status = "inactive"
    elif not sync_enabled:
        status = "disabled"
    elif consecutive_failures >= 3:
        status = "failing"
    elif last_sync_at and last_sync_at < stale_cutoff:
        status = "stale"
    elif last_sync_at is None and sync_enabled:
        status = "stale"
    elif consecutive_failures > 0:
        status = "warning"
    else:
        status = "healthy"

    return AccountHealthDetail(
        account_id=account_id,
        account_name=account_name,
        platform=platform,
        organization_id=organization_id,
        organization_name=organization_name,
        status=status,
        consecutive_failures=consecutive_failures,
        last_sync_at=last_sync_at,
        last_sync_error=last_sync_error,
        hours_since_sync=hours_since,
    )


def _serialize_admin_job(j: DataSyncJob, org_name: Optional[str] = None) -> AdminSyncJobSummary:
    """Convert a DataSyncJob ORM model to the admin response schema."""
    return AdminSyncJobSummary(
        id=j.id,
        organization_id=j.organization_id,
        organization_name=org_name,
        platform=j.platform,
        job_type=j.job_type,
        account_id=j.account_id,
        status=j.status,
        started_at=j.started_at,
        completed_at=j.completed_at,
        processed_items=j.processed_items or 0,
        total_items=j.total_items,
        failed_items=j.failed_items or 0,
        error_message=j.error_message,
        error_details=j.error_details,
        progress_details=j.progress_details,
        date_start=j.date_start,
        date_end=j.date_end,
        retry_count=j.retry_count or 0,
        max_retries=j.max_retries or 3,
        worker_codebase=j.worker_codebase,
        created_at=j.created_at,
        updated_at=j.updated_at,
    )


def _last_sync_from_jobs(db: Session, org_id: str, platform: str, account_id: str = None) -> Optional[datetime]:
    """Get the most recent completed sync time from DataSyncJob records.
    Useful when the account model's last_sync_at is not updated by external pipelines."""
    q = db.query(DataSyncJob.completed_at).filter(
        DataSyncJob.organization_id == org_id,
        DataSyncJob.platform == platform,
        DataSyncJob.status == "completed",
    )
    if account_id:
        q = q.filter(DataSyncJob.account_id == account_id)
    row = q.order_by(DataSyncJob.completed_at.desc()).first()
    return row[0] if row else None


def _build_admin_account_list(org_id: str, db: Session) -> List[AdminConnectedAccountStatus]:
    """Build unified list of connected accounts for an org (admin view)."""
    accounts: List[AdminConnectedAccountStatus] = []

    meta_accounts = db.query(OrganizationMetaAdsAccount).filter(
        OrganizationMetaAdsAccount.organization_id == org_id,
    ).all()
    for a in meta_accounts:
        # Meta Pipeline doesn't update last_sync_at on the account model — derive from DataSyncJob
        last_sync = a.last_sync_at or _last_sync_from_jobs(db, org_id, "meta_ads", a.account_id)
        sync_status = a.last_sync_status
        if not sync_status and last_sync:
            sync_status = "completed"
        accounts.append(AdminConnectedAccountStatus(
            id=a.id,
            platform="meta_ads",
            account_id=a.account_id,
            account_name=a.account_name,
            is_active=a.is_active,
            sync_enabled=a.sync_enabled,
            last_sync_at=last_sync,
            last_sync_status=sync_status,
            last_sync_error=a.last_sync_error,
            historical_sync_status=a.historical_sync_status,
            historical_sync_completed_at=a.historical_sync_completed_at,
            consecutive_failures=a.consecutive_failures,
            connected_at=a.connected_at,
        ))

    google_accounts = db.query(OrganizationGoogleAdsAccount).filter(
        OrganizationGoogleAdsAccount.organization_id == org_id,
    ).all()
    for a in google_accounts:
        # CPTS may not update last_sync_at — fall back to DataSyncJob
        last_sync = a.last_sync_at or _last_sync_from_jobs(db, org_id, "google_ads", str(a.customer_id))
        sync_status = a.last_sync_status
        if not sync_status and last_sync:
            sync_status = "completed"
        accounts.append(AdminConnectedAccountStatus(
            id=a.id,
            platform="google_ads",
            account_id=str(a.customer_id),
            account_name=a.customer_name,
            is_active=a.is_active,
            sync_enabled=a.sync_enabled,
            last_sync_at=last_sync,
            last_sync_status=sync_status,
            last_sync_error=a.last_sync_error,
            historical_sync_status=a.historical_sync_status,
            historical_sync_completed_at=a.historical_sync_completed_at,
            consecutive_failures=a.consecutive_failures,
            connected_at=a.connected_at,
        ))

    # GA4 accounts
    ga4_accounts = db.query(OrganizationGA4Account).filter(
        OrganizationGA4Account.organization_id == org_id,
    ).all()
    for a in ga4_accounts:
        last_sync = a.last_sync_at or _last_sync_from_jobs(db, org_id, "ga4", a.property_id)
        sync_status = a.last_sync_status
        if not sync_status and last_sync:
            sync_status = "completed"
        accounts.append(AdminConnectedAccountStatus(
            id=a.id,
            platform="ga4",
            account_id=a.property_id,
            account_name=a.property_name,
            is_active=a.is_active,
            sync_enabled=a.sync_enabled,
            last_sync_at=last_sync,
            last_sync_status=sync_status,
            last_sync_error=a.last_sync_error,
            historical_sync_status=a.historical_sync_status,
            historical_sync_completed_at=a.historical_sync_completed_at,
            consecutive_failures=a.consecutive_failures or 0,
            connected_at=a.connected_at,
        ))

    # Salesforce + CTM OAuth connections — derive health from actual DataSyncJob records
    oauth_conns = db.query(OrganizationOAuthConnection).filter(
        OrganizationOAuthConnection.organization_id == org_id,
        OrganizationOAuthConnection.service.in_(["salesforce", "ctm"]),
        OrganizationOAuthConnection.is_connected == True,
    ).all()
    stale_cutoff = datetime.utcnow() - timedelta(hours=48)
    for conn in oauth_conns:
        # Get the most recent completed sync job for this service
        last_completed = db.query(DataSyncJob.completed_at).filter(
            DataSyncJob.organization_id == org_id,
            DataSyncJob.platform == conn.service,
            DataSyncJob.status == "completed",
        ).order_by(DataSyncJob.completed_at.desc()).first()

        # Count recent failures
        recent_failures = db.query(func.count(DataSyncJob.id)).filter(
            DataSyncJob.organization_id == org_id,
            DataSyncJob.platform == conn.service,
            DataSyncJob.status == "failed",
            DataSyncJob.created_at >= stale_cutoff,
        ).scalar() or 0

        actual_last_sync = last_completed[0] if last_completed else None
        is_healthy = actual_last_sync is not None and actual_last_sync >= stale_cutoff
        sync_status = "completed" if is_healthy else ("failing" if recent_failures > 0 else None)
        error_msg = conn.error_message if not is_healthy else None

        accounts.append(AdminConnectedAccountStatus(
            id=conn.id,
            platform=conn.service,
            account_id=conn.account_id or conn.id,
            account_name=conn.label or conn.account_name or conn.service.upper(),
            is_active=conn.is_connected,
            sync_enabled=conn.is_connected,
            last_sync_at=actual_last_sync,
            last_sync_status=sync_status,
            last_sync_error=error_msg,
            historical_sync_status=None,
            historical_sync_completed_at=None,
            consecutive_failures=recent_failures,
            connected_at=None,
        ))

    return accounts
