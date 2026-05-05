"""
SaaS Sync Management API Routes

Endpoints for managing data sync operations across connected ad platforms:
- Sync status overview (connected accounts + recent jobs)
- Job listing and detail
- Trigger manual syncs / historical backfills
- Connected account health
"""

from datetime import datetime, date, timedelta
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from loguru import logger
from sqlalchemy.orm import Session
from sqlalchemy import and_, func, case, extract

from app.db.session import get_db, activate_rls
from app.models.sqlalchemy_models import (
    User,
    OrganizationMember,
    OrganizationMetaAdsAccount,
    OrganizationGoogleAdsAccount,
    OrganizationGA4Account,
    OrganizationOAuthConnection,
    DataSyncJob,
)
from app.core.saas_security import get_current_saas_user
from app.core.tenant import require_access


def _get_user_org_id(user_id: int, db: Session) -> str:
    """Get the primary organization_id for a user via OrganizationMember.

    Also activates RLS on the db session so subsequent queries on
    tenant-isolated tables return the correct rows.
    """
    member = db.query(OrganizationMember).filter(
        OrganizationMember.user_id == user_id,
        OrganizationMember.status == 'active'
    ).first()
    if not member:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No organization membership found"
        )
    activate_rls(db, member.organization_id)
    return member.organization_id


router = APIRouter(prefix="/saas/sync", tags=["SaaS Sync Management"])


# =============================================================================
# Pydantic Schemas
# =============================================================================

class SyncJobSummary(BaseModel):
    id: str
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
    created_at: datetime
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class ConnectedAccountStatus(BaseModel):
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


class SyncStatusResponse(BaseModel):
    connected_accounts: List[ConnectedAccountStatus]
    recent_jobs: List[SyncJobSummary]
    active_jobs_count: int


class PlatformMetrics(BaseModel):
    success_rate: Optional[float] = None
    avg_duration_seconds: Optional[int] = None
    items_synced_24h: int = 0


class SyncMetricsResponse(BaseModel):
    sync_success_rate_7d: Optional[float] = None
    avg_sync_duration_seconds: Optional[int] = None
    total_items_synced_24h: int = 0
    total_items_synced_7d: int = 0
    jobs_completed_24h: int = 0
    jobs_failed_24h: int = 0
    oldest_pending_job_minutes: Optional[int] = None
    platform_breakdown: dict = {}


class TriggerSyncRequest(BaseModel):
    platform: str  # "meta_ads", "google_ads", "ga4", "salesforce", "ctm"
    account_id: str
    job_type: str = "manual"  # "manual" or "historical_backfill"
    date_start: Optional[str] = None  # YYYY-MM-DD
    date_end: Optional[str] = None


class AccountHealthSummary(BaseModel):
    account_id: str
    account_name: Optional[str] = None
    platform: str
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
    accounts: List[AccountHealthSummary]


# =============================================================================
# Endpoints
# =============================================================================

@router.get("/status", response_model=SyncStatusResponse)
async def get_sync_status(
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """Get full sync overview: connected accounts with health + recent jobs."""
    org_id = _get_user_org_id(current_user.id, db)

    # Connected accounts
    accounts = _build_account_list(org_id, db)

    # Recent jobs
    jobs = (
        db.query(DataSyncJob)
        .filter(DataSyncJob.organization_id == org_id)
        .order_by(DataSyncJob.created_at.desc())
        .limit(20)
        .all()
    )

    active_count = sum(1 for j in jobs if j.status in ("pending", "running"))

    return SyncStatusResponse(
        connected_accounts=accounts,
        recent_jobs=[SyncJobSummary.model_validate(j) for j in jobs],
        active_jobs_count=active_count,
    )


@router.get("/jobs", response_model=List[SyncJobSummary])
async def list_sync_jobs(
    platform: Optional[str] = None,
    status_filter: Optional[str] = None,
    limit: int = 20,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """List sync jobs with optional platform/status filters."""
    org_id = _get_user_org_id(current_user.id, db)

    query = db.query(DataSyncJob).filter(DataSyncJob.organization_id == org_id)

    if platform:
        query = query.filter(DataSyncJob.platform == platform)
    if status_filter:
        query = query.filter(DataSyncJob.status == status_filter)

    jobs = query.order_by(DataSyncJob.created_at.desc()).limit(min(limit, 100)).all()
    return [SyncJobSummary.model_validate(j) for j in jobs]


@router.get("/jobs/{job_id}", response_model=SyncJobSummary)
async def get_sync_job(
    job_id: str,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """Get detailed status of a single sync job."""
    org_id = _get_user_org_id(current_user.id, db)

    job = db.query(DataSyncJob).filter(
        DataSyncJob.id == job_id,
        DataSyncJob.organization_id == org_id,
    ).first()

    if not job:
        raise HTTPException(status_code=404, detail="Sync job not found")

    return SyncJobSummary.model_validate(job)


@router.post(
    "/trigger",
    response_model=SyncJobSummary,
    status_code=201,
    dependencies=[Depends(require_access("banner_only"))],
)
async def trigger_sync(
    request: TriggerSyncRequest,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """
    Create a new sync job. The Meta Pipeline's process_pending_backfills
    will pick it up within 5 minutes.
    """
    org_id = _get_user_org_id(current_user.id, db)

    # Validate platform
    valid_platforms = ("meta_ads", "google_ads", "ga4", "salesforce", "ctm")
    if request.platform not in valid_platforms:
        raise HTTPException(status_code=400, detail=f"Platform must be one of: {', '.join(valid_platforms)}")

    # Validate job_type
    if request.job_type not in ("manual", "historical_backfill"):
        raise HTTPException(status_code=400, detail="job_type must be 'manual' or 'historical_backfill'")

    # Verify org owns this account
    account = None
    if request.platform == "meta_ads":
        account = db.query(OrganizationMetaAdsAccount).filter(
            OrganizationMetaAdsAccount.organization_id == org_id,
            OrganizationMetaAdsAccount.account_id == request.account_id,
            OrganizationMetaAdsAccount.is_active == True,
        ).first()
    elif request.platform == "google_ads":
        account = db.query(OrganizationGoogleAdsAccount).filter(
            OrganizationGoogleAdsAccount.organization_id == org_id,
            OrganizationGoogleAdsAccount.customer_id == int(request.account_id),
            OrganizationGoogleAdsAccount.is_active == True,
        ).first()
    elif request.platform == "ga4":
        account = db.query(OrganizationGA4Account).filter(
            OrganizationGA4Account.organization_id == org_id,
            OrganizationGA4Account.property_id == request.account_id,
            OrganizationGA4Account.is_active == True,
        ).first()
    elif request.platform in ("salesforce", "ctm"):
        # Salesforce/CTM don't have separate account tables — validate via OAuth connection
        account = db.query(OrganizationOAuthConnection).filter(
            OrganizationOAuthConnection.organization_id == org_id,
            OrganizationOAuthConnection.service == request.platform,
            OrganizationOAuthConnection.is_connected == True,
        ).first()

    if not account:
        raise HTTPException(status_code=404, detail="No active account found for this platform and account_id")

    # Check for duplicate pending/running job
    existing = db.query(DataSyncJob).filter(
        DataSyncJob.organization_id == org_id,
        DataSyncJob.platform == request.platform,
        DataSyncJob.account_id == request.account_id,
        DataSyncJob.status.in_(["pending", "running"]),
    ).first()

    if existing:
        raise HTTPException(
            status_code=409,
            detail=f"A sync job is already {existing.status} for this account"
        )

    # Parse date range
    date_start = None
    date_end = None
    if request.date_start:
        date_start = date.fromisoformat(request.date_start)
    if request.date_end:
        date_end = date.fromisoformat(request.date_end)

    # Defaults: manual = yesterday, historical_backfill = 37 months back
    if not date_start:
        if request.job_type == "historical_backfill":
            date_start = date.today() - timedelta(days=37 * 30)
        else:
            date_start = date.today() - timedelta(days=1)
    if not date_end:
        date_end = date.today()

    job = DataSyncJob(
        organization_id=org_id,
        platform=request.platform,
        job_type=request.job_type,
        account_id=request.account_id,
        status="pending",
        date_start=date_start,
        date_end=date_end,
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    logger.info(f"Sync job created: {job.id} ({request.platform}/{request.job_type}) for org {org_id}")

    # Clear this process's AI Analyst cache so the next query fetches fresh
    # data once the sync pipeline completes. The Redis notify_data_written
    # signal will handle other FastAPI workers when the pipeline finishes.
    try:
        from app.llm.fetch_cache import clear_cache
        clear_cache()
    except Exception as exc:
        logger.debug(f"[FetchCache] clear_cache on trigger_sync failed (non-fatal): {exc}")

    return SyncJobSummary.model_validate(job)


@router.get("/accounts", response_model=List[ConnectedAccountStatus])
async def list_connected_accounts(
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """List connected ad accounts across all platforms with sync health."""
    org_id = _get_user_org_id(current_user.id, db)
    return _build_account_list(org_id, db)


@router.get("/metrics", response_model=SyncMetricsResponse)
async def get_sync_metrics(
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """Get aggregated sync metrics for the organization."""
    org_id = _get_user_org_id(current_user.id, db)
    return _compute_sync_metrics(org_id, db)


@router.get("/health", response_model=ConnectionHealthResponse)
async def get_connection_health(
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """Get connection health summary for the tenant's organization."""
    org_id = _get_user_org_id(current_user.id, db)
    now = datetime.utcnow()
    stale_cutoff = now - timedelta(hours=48)

    accounts: List[AccountHealthSummary] = []
    counts = {"healthy": 0, "warning": 0, "stale": 0, "failing": 0}

    # Meta accounts
    meta_accounts = db.query(OrganizationMetaAdsAccount).filter(
        OrganizationMetaAdsAccount.organization_id == org_id,
    ).all()
    for a in meta_accounts:
        summary = _evaluate_account_health_tenant(
            account_id=a.account_id,
            account_name=a.account_name,
            platform="meta_ads",
            is_active=a.is_active,
            sync_enabled=a.sync_enabled,
            consecutive_failures=a.consecutive_failures or 0,
            last_sync_at=a.last_sync_at,
            last_sync_error=a.last_sync_error,
            now=now,
            stale_cutoff=stale_cutoff,
        )
        accounts.append(summary)
        if summary.status in counts:
            counts[summary.status] += 1

    # Google accounts
    google_accounts = db.query(OrganizationGoogleAdsAccount).filter(
        OrganizationGoogleAdsAccount.organization_id == org_id,
    ).all()
    for a in google_accounts:
        summary = _evaluate_account_health_tenant(
            account_id=str(a.customer_id),
            account_name=a.customer_name,
            platform="google_ads",
            is_active=a.is_active,
            sync_enabled=a.sync_enabled,
            consecutive_failures=a.consecutive_failures or 0,
            last_sync_at=a.last_sync_at,
            last_sync_error=a.last_sync_error,
            now=now,
            stale_cutoff=stale_cutoff,
        )
        accounts.append(summary)
        if summary.status in counts:
            counts[summary.status] += 1

    # GA4 accounts
    ga4_accounts = db.query(OrganizationGA4Account).filter(
        OrganizationGA4Account.organization_id == org_id,
    ).all()
    for a in ga4_accounts:
        summary = _evaluate_account_health_tenant(
            account_id=a.property_id,
            account_name=a.property_name,
            platform="ga4",
            is_active=a.is_active,
            sync_enabled=a.sync_enabled,
            consecutive_failures=a.consecutive_failures or 0,
            last_sync_at=a.last_sync_at,
            last_sync_error=a.last_sync_error,
            now=now,
            stale_cutoff=stale_cutoff,
        )
        accounts.append(summary)
        if summary.status in counts:
            counts[summary.status] += 1

    # Sort: failing first, then stale, warning, healthy
    status_order = {"failing": 0, "stale": 1, "warning": 2, "inactive": 3, "disabled": 4, "healthy": 5}
    accounts.sort(key=lambda x: status_order.get(x.status, 99))

    return ConnectionHealthResponse(
        total_accounts=len(accounts),
        healthy=counts["healthy"],
        warning=counts["warning"],
        stale=counts["stale"],
        failing=counts["failing"],
        accounts=accounts,
    )


@router.get("/accounts/{account_id}/history", response_model=List[SyncJobSummary])
async def get_account_sync_history(
    account_id: str,
    limit: int = 20,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """Get sync job history for a specific account."""
    org_id = _get_user_org_id(current_user.id, db)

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
    return [SyncJobSummary.model_validate(j) for j in jobs]


# =============================================================================
# Helpers
# =============================================================================

def _build_account_list(org_id: str, db: Session) -> List[ConnectedAccountStatus]:
    """Build unified list of connected accounts across platforms."""
    accounts: List[ConnectedAccountStatus] = []

    # Meta Ads accounts
    meta_accounts = db.query(OrganizationMetaAdsAccount).filter(
        OrganizationMetaAdsAccount.organization_id == org_id,
    ).all()
    for a in meta_accounts:
        accounts.append(ConnectedAccountStatus(
            id=a.id,
            platform="meta_ads",
            account_id=a.account_id,
            account_name=a.account_name,
            is_active=a.is_active,
            sync_enabled=a.sync_enabled,
            last_sync_at=a.last_sync_at,
            last_sync_status=a.last_sync_status,
            last_sync_error=a.last_sync_error,
            historical_sync_status=a.historical_sync_status,
            historical_sync_completed_at=a.historical_sync_completed_at,
            consecutive_failures=a.consecutive_failures,
            connected_at=a.connected_at,
        ))

    # Google Ads accounts
    google_accounts = db.query(OrganizationGoogleAdsAccount).filter(
        OrganizationGoogleAdsAccount.organization_id == org_id,
    ).all()
    for a in google_accounts:
        accounts.append(ConnectedAccountStatus(
            id=a.id,
            platform="google_ads",
            account_id=str(a.customer_id),
            account_name=a.customer_name,
            is_active=a.is_active,
            sync_enabled=a.sync_enabled,
            last_sync_at=a.last_sync_at,
            last_sync_status=a.last_sync_status,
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
        accounts.append(ConnectedAccountStatus(
            id=a.id,
            platform="ga4",
            account_id=a.property_id,
            account_name=a.property_name,
            is_active=a.is_active,
            sync_enabled=a.sync_enabled,
            last_sync_at=a.last_sync_at,
            last_sync_status=a.last_sync_status,
            last_sync_error=a.last_sync_error,
            historical_sync_status=a.historical_sync_status,
            historical_sync_completed_at=a.historical_sync_completed_at,
            consecutive_failures=a.consecutive_failures or 0,
            connected_at=a.connected_at,
        ))

    return accounts


def _compute_sync_metrics(org_id: str, db: Session, is_admin_global: bool = False) -> SyncMetricsResponse:
    """Compute aggregated sync metrics. If is_admin_global, ignore org_id filter."""
    now = datetime.utcnow()
    day_ago = now - timedelta(hours=24)
    week_ago = now - timedelta(days=7)

    base_filter = [] if is_admin_global else [DataSyncJob.organization_id == org_id]

    # 7-day completed + failed counts for success rate
    completed_7d = db.query(func.count(DataSyncJob.id)).filter(
        *base_filter,
        DataSyncJob.status == 'completed',
        DataSyncJob.completed_at >= week_ago,
    ).scalar() or 0

    failed_7d = db.query(func.count(DataSyncJob.id)).filter(
        *base_filter,
        DataSyncJob.status == 'failed',
        DataSyncJob.completed_at >= week_ago,
    ).scalar() or 0

    total_finished_7d = completed_7d + failed_7d
    success_rate = round(completed_7d / total_finished_7d, 3) if total_finished_7d > 0 else None

    # Avg duration of completed jobs (7d)
    avg_dur = db.query(
        func.avg(
            extract('epoch', DataSyncJob.completed_at) - extract('epoch', DataSyncJob.started_at)
        )
    ).filter(
        *base_filter,
        DataSyncJob.status == 'completed',
        DataSyncJob.started_at.isnot(None),
        DataSyncJob.completed_at.isnot(None),
        DataSyncJob.completed_at >= week_ago,
    ).scalar()
    avg_duration_seconds = int(avg_dur) if avg_dur else None

    # Items synced
    items_24h = db.query(func.coalesce(func.sum(DataSyncJob.processed_items), 0)).filter(
        *base_filter,
        DataSyncJob.status == 'completed',
        DataSyncJob.completed_at >= day_ago,
    ).scalar() or 0

    items_7d = db.query(func.coalesce(func.sum(DataSyncJob.processed_items), 0)).filter(
        *base_filter,
        DataSyncJob.status == 'completed',
        DataSyncJob.completed_at >= week_ago,
    ).scalar() or 0

    # Jobs in last 24h
    completed_24h = db.query(func.count(DataSyncJob.id)).filter(
        *base_filter,
        DataSyncJob.status == 'completed',
        DataSyncJob.completed_at >= day_ago,
    ).scalar() or 0

    failed_24h = db.query(func.count(DataSyncJob.id)).filter(
        *base_filter,
        DataSyncJob.status == 'failed',
        DataSyncJob.completed_at >= day_ago,
    ).scalar() or 0

    # Oldest pending job
    oldest_pending = db.query(DataSyncJob.created_at).filter(
        *base_filter,
        DataSyncJob.status == 'pending',
    ).order_by(DataSyncJob.created_at.asc()).first()
    oldest_minutes = None
    if oldest_pending:
        oldest_minutes = int((now - oldest_pending[0]).total_seconds() / 60)

    # Platform breakdown
    platforms = ['meta_ads', 'google_ads', 'ga4', 'salesforce', 'ctm']
    breakdown = {}
    for plat in platforms:
        plat_completed = db.query(func.count(DataSyncJob.id)).filter(
            *base_filter,
            DataSyncJob.platform == plat,
            DataSyncJob.status == 'completed',
            DataSyncJob.completed_at >= week_ago,
        ).scalar() or 0
        plat_failed = db.query(func.count(DataSyncJob.id)).filter(
            *base_filter,
            DataSyncJob.platform == plat,
            DataSyncJob.status == 'failed',
            DataSyncJob.completed_at >= week_ago,
        ).scalar() or 0
        plat_total = plat_completed + plat_failed

        plat_avg = db.query(
            func.avg(extract('epoch', DataSyncJob.completed_at) - extract('epoch', DataSyncJob.started_at))
        ).filter(
            *base_filter,
            DataSyncJob.platform == plat,
            DataSyncJob.status == 'completed',
            DataSyncJob.started_at.isnot(None),
            DataSyncJob.completed_at.isnot(None),
            DataSyncJob.completed_at >= week_ago,
        ).scalar()

        plat_items_24h = db.query(func.coalesce(func.sum(DataSyncJob.processed_items), 0)).filter(
            *base_filter,
            DataSyncJob.platform == plat,
            DataSyncJob.status == 'completed',
            DataSyncJob.completed_at >= day_ago,
        ).scalar() or 0

        breakdown[plat] = {
            "success_rate": round(plat_completed / plat_total, 3) if plat_total > 0 else None,
            "avg_duration_seconds": int(plat_avg) if plat_avg else None,
            "items_synced_24h": plat_items_24h,
        }

    return SyncMetricsResponse(
        sync_success_rate_7d=success_rate,
        avg_sync_duration_seconds=avg_duration_seconds,
        total_items_synced_24h=items_24h,
        total_items_synced_7d=items_7d,
        jobs_completed_24h=completed_24h,
        jobs_failed_24h=failed_24h,
        oldest_pending_job_minutes=oldest_minutes,
        platform_breakdown=breakdown,
    )


def _evaluate_account_health_tenant(
    account_id: str,
    account_name: Optional[str],
    platform: str,
    is_active: bool,
    sync_enabled: bool,
    consecutive_failures: int,
    last_sync_at: Optional[datetime],
    last_sync_error: Optional[str],
    now: datetime,
    stale_cutoff: datetime,
) -> AccountHealthSummary:
    """Evaluate a single account's health for tenant view."""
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

    return AccountHealthSummary(
        account_id=account_id,
        account_name=account_name,
        platform=platform,
        status=status,
        consecutive_failures=consecutive_failures,
        last_sync_at=last_sync_at,
        last_sync_error=last_sync_error,
        hours_since_sync=hours_since,
    )


# =============================================================================
# Discovery Status Polling
# =============================================================================

@router.get("/discovery-status")
async def get_discovery_status(
    platform: Optional[str] = None,
    current_user: User = Depends(get_current_saas_user),
    db: Session = Depends(get_db),
):
    """
    Poll discovery status for background account discovery tasks.

    After OAuth callback, Google Ads and GA4 run background discovery.
    Frontend polls this endpoint to show progress.

    Args:
        platform: Optional filter — "google_ads", "ga4", or omit for all.

    Returns:
        Dict with per-platform discovery status (discovering/completed/failed).
    """
    org_id = _get_user_org_id(current_user.id, db)

    from app.routes.saas_api import _get_discovery_status

    platforms = [platform] if platform else ["google_ads", "ga4"]
    result = {}
    for p in platforms:
        status_data = _get_discovery_status(org_id, p)
        if status_data:
            result[p] = status_data
        else:
            result[p] = {"status": "idle", "platform": p}

    return {"discovery": result}
