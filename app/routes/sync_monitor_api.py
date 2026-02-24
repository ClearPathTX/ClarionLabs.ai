"""
Admin Sync Monitor API Routes

Cross-organization sync monitoring for ClearPath super admins.
Provides overview of all orgs' sync health, drill-down into individual orgs,
and cross-org job feed.

Auth: get_current_admin_user (internal admin role only)
"""

from datetime import datetime, date, timedelta
from typing import Optional, List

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

        if meta_count == 0 and google_count == 0:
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

        # Failing accounts (3+ consecutive failures)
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

        failing = meta_failing + google_failing

        # Warning accounts (1-2 consecutive failures, not yet failing)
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

        warning = meta_warning + google_warning

        # Stale accounts (active + sync_enabled, no sync in 48h, not already failing)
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

        stale = meta_stale + google_stale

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
        orgs = db.query(Organization.id, Organization.name).filter(
            Organization.id.in_(org_ids)
        ).all()
        org_map = {o.id: o.name for o in orgs}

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
        created_at=j.created_at,
        updated_at=j.updated_at,
    )


def _build_admin_account_list(org_id: str, db: Session) -> List[AdminConnectedAccountStatus]:
    """Build unified list of connected accounts for an org (admin view)."""
    accounts: List[AdminConnectedAccountStatus] = []

    meta_accounts = db.query(OrganizationMetaAdsAccount).filter(
        OrganizationMetaAdsAccount.organization_id == org_id,
    ).all()
    for a in meta_accounts:
        accounts.append(AdminConnectedAccountStatus(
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

    google_accounts = db.query(OrganizationGoogleAdsAccount).filter(
        OrganizationGoogleAdsAccount.organization_id == org_id,
    ).all()
    for a in google_accounts:
        accounts.append(AdminConnectedAccountStatus(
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

    return accounts
