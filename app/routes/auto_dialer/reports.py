"""
Auto-Dialer Admin Reports — comprehensive analytics endpoints.

Thin HTTP layer over app.services.dialer_analytics_service. All KPI logic
lives in the service so it can be shared with the AI Analyst
fetch_dialer_analytics tool.
"""

from datetime import date, datetime
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.tenant import TenantContext, get_tenant_context
from app.db.session import get_db
from app.models.sqlalchemy_models import User
from app.services import dialer_analytics_service as das

from .admin import require_rep_admin

router = APIRouter(tags=["Auto-Dialer - Reports"])


# =============================================================================
# Pydantic Response Schemas
# =============================================================================

class ReportSummaryResponse(BaseModel):
    total_calls: int = 0
    calls_answered: int = 0
    calls_transferred: int = 0
    calls_completed: int = 0
    truly_connected_calls: int = 0
    no_answers: int = 0
    busy_signals: int = 0
    voicemails: int = 0
    screening_detected: int = 0
    failed_calls: int = 0
    outcome_null: int = 0
    answer_rate: float = 0.0
    true_connection_rate: float = 0.0
    transfer_rate: float = 0.0
    completion_rate: float = 0.0
    avg_talk_time: float = 0.0
    avg_ring_time: float = 0.0
    avg_wait_time: float = 0.0
    total_talk_time: int = 0
    total_session_time: int = 0
    total_available_time: int = 0
    total_paused_time: int = 0
    utilization_rate: float = 0.0
    calls_per_rep_per_day: float = 0.0
    unique_leads_called: int = 0
    leads_claimed: int = 0
    leads_claimed_rate: float = 0.0
    active_reps: int = 0
    total_logins: int = 0
    days_in_range: int = 0
    start_date: str = ""
    end_date: str = ""


class DailyTrendEntry(BaseModel):
    date: str
    total_calls: int = 0
    connected: int = 0
    no_answers: int = 0
    voicemails: int = 0
    screening: int = 0
    busy: int = 0
    transfers: int = 0
    avg_talk_time: float = 0.0
    active_reps: int = 0


class RepLeaderboardEntry(BaseModel):
    rep_id: int
    rep_name: str
    total_calls: int = 0
    connected_calls: int = 0
    transfers: int = 0
    no_answers: int = 0
    voicemails: int = 0
    screening: int = 0
    busy: int = 0
    failed: int = 0
    answer_rate: float = 0.0
    true_connection_rate: float = 0.0
    transfer_rate: float = 0.0
    avg_talk_time: float = 0.0
    avg_ring_time: float = 0.0
    total_session_time: int = 0
    utilization_rate: float = 0.0
    unique_leads: int = 0
    leads_claimed: int = 0
    claim_rate: float = 0.0
    calls_per_day: float = 0.0
    days_active: int = 0


class FacilityBreakdownEntry(BaseModel):
    facility_name: str
    total_calls: int = 0
    connected_calls: int = 0
    connection_rate: float = 0.0
    transfers: int = 0
    transfer_rate: float = 0.0
    # total_leads = unique leads dialed in range (COUNT DISTINCT lead_id).
    # Pairs with claimed_leads to express "what fraction of leads worked
    # today did we close today."
    total_leads: int = 0
    claimed_leads: int = 0
    claim_rate: float = 0.0


class HourlyHeatmapEntry(BaseModel):
    hour: int
    total_calls: int = 0
    connected_calls: int = 0
    connection_rate: float = 0.0


class LeadFunnelResponse(BaseModel):
    total_leads: int = 0
    contacted: int = 0
    connected: int = 0
    claimed: int = 0
    claimed_in_range: int = 0
    exhausted: int = 0
    avg_attempts_to_claim: float = 0.0
    status_breakdown: Dict[str, int] = {}


class OutcomeDistributionEntry(BaseModel):
    outcome: str
    count: int = 0
    percentage: float = 0.0


class OutcomeDistributionResponse(BaseModel):
    total_calls: int = 0
    truly_connected: int = 0
    outcomes: List[OutcomeDistributionEntry] = []


class StateBreakdownEntry(BaseModel):
    state: str
    total_calls: int = 0
    connected: int = 0
    connection_rate: float = 0.0


# =============================================================================
# Helpers
# =============================================================================

def _parse_dates(start_date: Optional[str], end_date: Optional[str]) -> tuple[date, date]:
    today = date.today()
    if end_date:
        d_end = datetime.strptime(end_date, "%Y-%m-%d").date()
    else:
        d_end = today
    if start_date:
        d_start = datetime.strptime(start_date, "%Y-%m-%d").date()
    else:
        d_start = d_end
    return d_start, d_end


# =============================================================================
# Endpoints
# =============================================================================

@router.get("/admin/reports/summary", response_model=ReportSummaryResponse)
async def get_report_summary(
    start_date: Optional[str] = Query(None, description="Start date YYYY-MM-DD"),
    end_date: Optional[str] = Query(None, description="End date YYYY-MM-DD"),
    current_user: User = Depends(require_rep_admin),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Top-level KPI summary for the date range."""
    d_start, d_end = _parse_dates(start_date, end_date)
    return das.get_summary(db, tenant.org_id, d_start, d_end)


@router.get("/admin/reports/daily-trends", response_model=List[DailyTrendEntry])
async def get_daily_trends(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    current_user: User = Depends(require_rep_admin),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Daily trend data for area charts."""
    d_start, d_end = _parse_dates(start_date, end_date)
    return das.get_daily_trends(db, tenant.org_id, d_start, d_end)


@router.get("/admin/reports/rep-leaderboard", response_model=List[RepLeaderboardEntry])
async def get_rep_leaderboard(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    current_user: User = Depends(require_rep_admin),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Per-rep performance leaderboard."""
    d_start, d_end = _parse_dates(start_date, end_date)
    return das.get_rep_leaderboard(db, tenant.org_id, d_start, d_end)


@router.get("/admin/reports/facility-breakdown", response_model=List[FacilityBreakdownEntry])
async def get_facility_breakdown(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    current_user: User = Depends(require_rep_admin),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Per-facility call and lead breakdown."""
    d_start, d_end = _parse_dates(start_date, end_date)
    return das.get_facility_breakdown(db, tenant.org_id, d_start, d_end)


@router.get("/admin/reports/hourly-heatmap", response_model=List[HourlyHeatmapEntry])
async def get_hourly_heatmap(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    current_user: User = Depends(require_rep_admin),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Hourly call volume and connection rate heatmap."""
    d_start, d_end = _parse_dates(start_date, end_date)
    return das.get_hourly_heatmap(db, tenant.org_id, d_start, d_end)


@router.get("/admin/reports/lead-funnel", response_model=LeadFunnelResponse)
async def get_lead_funnel(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    current_user: User = Depends(require_rep_admin),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Lead funnel showing progression from new to claimed."""
    d_start, d_end = _parse_dates(start_date, end_date)
    return das.get_lead_funnel(db, tenant.org_id, d_start, d_end)


@router.get("/admin/reports/outcome-distribution", response_model=OutcomeDistributionResponse)
async def get_outcome_distribution(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    current_user: User = Depends(require_rep_admin),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Call outcome distribution for donut chart."""
    d_start, d_end = _parse_dates(start_date, end_date)
    return das.get_outcome_distribution(db, tenant.org_id, d_start, d_end)


@router.get("/admin/reports/state-breakdown", response_model=List[StateBreakdownEntry])
async def get_state_breakdown(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    current_user: User = Depends(require_rep_admin),
    tenant: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    """Geographic breakdown by lead state."""
    d_start, d_end = _parse_dates(start_date, end_date)
    return das.get_state_breakdown(db, tenant.org_id, d_start, d_end)
