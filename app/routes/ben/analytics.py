"""
B.E.N. Analytics API - Dashboard and analytics endpoints

Contains endpoints for:
- GET /eligibility/filter-options - Get available filter options
- GET /analytics/dashboard - Get dashboard analytics data
"""
from datetime import date, datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, cast, Date, extract, Integer, distinct
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.sqlalchemy_models import (
    BenPatient,
    BenInsurancePolicy,
    BenEligibilityCheck,
    User,
)
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
from app.models.ben_schemas import (
    BENDashboardResponse,
    DashboardSummary,
    VOBsByDay,
    VOBsByState,
    PayerCount,
    PlanTypeCount,
    InsuranceTypeCount,
    WorkflowStatusCount,
    PriorityCount,
    PayerDenialRate,
)

router = APIRouter(tags=["B.E.N. - Analytics"])


# State code to full name mapping
STATE_NAMES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas",
    "CA": "California", "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho",
    "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi",
    "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina",
    "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah",
    "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming", "DC": "District of Columbia",
}


# =============================================================================
# FILTER OPTIONS ENDPOINT
# =============================================================================

@router.get("/eligibility/filter-options")
async def get_eligibility_filter_options(
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get available filter options for the eligibility checks list.
    Returns unique values for payers, facilities, plan types, and users.
    """
    # Get unique payer names
    payers = db.query(distinct(BenInsurancePolicy.payer_name)).filter(
        BenInsurancePolicy.payer_name.isnot(None),
        BenInsurancePolicy.organization_id == ctx.org_id,
    ).order_by(BenInsurancePolicy.payer_name).all()
    payer_names = [p[0] for p in payers if p[0]]

    # Get unique facilities (provider_name_used)
    facilities = db.query(distinct(BenEligibilityCheck.provider_name_used)).filter(
        BenEligibilityCheck.provider_name_used.isnot(None),
        BenEligibilityCheck.organization_id == ctx.org_id,
    ).order_by(BenEligibilityCheck.provider_name_used).all()
    facility_names = [f[0] for f in facilities if f[0]]

    # Get unique plan types
    plan_types_query = db.query(distinct(BenEligibilityCheck.plan_type)).filter(
        BenEligibilityCheck.plan_type.isnot(None),
        BenEligibilityCheck.organization_id == ctx.org_id,
    ).order_by(BenEligibilityCheck.plan_type).all()
    plan_types = [p[0] for p in plan_types_query if p[0]]

    # Get users who have run checks
    user_ids = db.query(distinct(BenEligibilityCheck.requested_by)).filter(
        BenEligibilityCheck.requested_by.isnot(None),
        BenEligibilityCheck.organization_id == ctx.org_id,
    ).all()
    user_id_list = [u[0] for u in user_ids if u[0] and u[0].isdigit()]

    users = []
    if user_id_list:
        user_records = db.query(User).filter(User.id.in_([int(uid) for uid in user_id_list])).all()
        users = [{"id": str(u.id), "name": u.full_name or u.email} for u in user_records]

    return {
        "payers": payer_names,
        "facilities": facility_names,
        "plan_types": plan_types,
        "users": users,
        "coverage_statuses": ["active", "inactive"],
    }


# =============================================================================
# DASHBOARD ANALYTICS ENDPOINT
# =============================================================================

@router.get("/analytics/dashboard", response_model=BENDashboardResponse)
async def get_dashboard_analytics(
    start_date: Optional[date] = Query(None, description="Start date for filtering (default: 7 days ago)"),
    end_date: Optional[date] = Query(None, description="End date for filtering (default: today)"),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get B.E.N. dashboard analytics data.

    Returns aggregated statistics including:
    - Summary KPIs (total patients, VOBs, facilities, active coverage rate)
    - VOBs by day (time series)
    - VOBs by state (geographic distribution)
    - Top payers
    - Plan type distribution
    - Insurance type distribution
    - Workflow status distribution
    - Priority distribution
    """
    # Set default date range (last 7 days)
    if not end_date:
        end_date = date.today()
    if not start_date:
        start_date = end_date - timedelta(days=7)

    # Convert dates to datetime for comparison
    start_datetime = datetime.combine(start_date, datetime.min.time())
    end_datetime = datetime.combine(end_date, datetime.max.time())

    # Calculate period length and previous period dates
    period_days = (end_date - start_date).days + 1
    prev_end_date = start_date - timedelta(days=1)
    prev_start_date = prev_end_date - timedelta(days=period_days - 1)
    prev_start_datetime = datetime.combine(prev_start_date, datetime.min.time())
    prev_end_datetime = datetime.combine(prev_end_date, datetime.max.time())

    # ==========================================================================
    # SUMMARY KPIs
    # ==========================================================================

    # Total patients (all time)
    total_patients = db.query(func.count(BenPatient.id)).filter(
        BenPatient.organization_id == ctx.org_id
    ).scalar() or 0

    # Total VOBs (all time)
    total_vobs = db.query(func.count(BenEligibilityCheck.id)).filter(
        BenEligibilityCheck.organization_id == ctx.org_id
    ).scalar() or 0

    # Total VOBs in period
    total_vobs_period = db.query(func.count(BenEligibilityCheck.id)).filter(
        BenEligibilityCheck.organization_id == ctx.org_id,
        BenEligibilityCheck.created_at >= start_datetime,
        BenEligibilityCheck.created_at <= end_datetime
    ).scalar() or 0

    # VOBs in previous period (for comparison)
    vobs_previous_period = db.query(func.count(BenEligibilityCheck.id)).filter(
        BenEligibilityCheck.organization_id == ctx.org_id,
        BenEligibilityCheck.created_at >= prev_start_datetime,
        BenEligibilityCheck.created_at <= prev_end_datetime
    ).scalar() or 0

    # Calculate VOB change percentage
    vobs_change_percent = None
    if vobs_previous_period > 0:
        vobs_change_percent = round(((total_vobs_period - vobs_previous_period) / vobs_previous_period) * 100, 1)
    elif total_vobs_period > 0:
        vobs_change_percent = 100.0  # 100% increase from 0

    # New patients in current period
    patients_current_period = db.query(func.count(BenPatient.id)).filter(
        BenPatient.organization_id == ctx.org_id,
        BenPatient.created_at >= start_datetime,
        BenPatient.created_at <= end_datetime
    ).scalar() or 0

    # New patients in previous period
    patients_previous_period = db.query(func.count(BenPatient.id)).filter(
        BenPatient.organization_id == ctx.org_id,
        BenPatient.created_at >= prev_start_datetime,
        BenPatient.created_at <= prev_end_datetime
    ).scalar() or 0

    # Calculate patient change percentage
    patients_change_percent = None
    if patients_previous_period > 0:
        patients_change_percent = round(((patients_current_period - patients_previous_period) / patients_previous_period) * 100, 1)
    elif patients_current_period > 0:
        patients_change_percent = 100.0

    # Total unique facilities (from provider_name_used)
    total_facilities = db.query(func.count(func.distinct(BenEligibilityCheck.provider_name_used))).filter(
        BenEligibilityCheck.organization_id == ctx.org_id,
        BenEligibilityCheck.provider_name_used.isnot(None)
    ).scalar() or 0
    if total_facilities == 0:
        total_facilities = 1  # Default to 1 facility if none tracked

    # Active coverage rate
    active_count = db.query(func.count(BenEligibilityCheck.id)).filter(
        BenEligibilityCheck.organization_id == ctx.org_id,
        BenEligibilityCheck.is_active == True
    ).scalar() or 0
    active_coverage_rate = (active_count / total_vobs * 100) if total_vobs > 0 else 0.0

    # ==========================================================================
    # SUCCESS/ERROR METRICS
    # ==========================================================================

    success_count = db.query(func.count(BenEligibilityCheck.id)).filter(
        BenEligibilityCheck.organization_id == ctx.org_id,
        BenEligibilityCheck.created_at >= start_datetime,
        BenEligibilityCheck.created_at <= end_datetime,
        BenEligibilityCheck.status == 'success'
    ).scalar() or 0

    error_count = db.query(func.count(BenEligibilityCheck.id)).filter(
        BenEligibilityCheck.organization_id == ctx.org_id,
        BenEligibilityCheck.created_at >= start_datetime,
        BenEligibilityCheck.created_at <= end_datetime,
        BenEligibilityCheck.status.in_(['error', 'timeout', 'failed'])
    ).scalar() or 0

    success_rate = (success_count / total_vobs_period * 100) if total_vobs_period > 0 else 0.0

    # ==========================================================================
    # AVERAGE PROCESSING TIME
    # ==========================================================================

    # Calculate average time between created_at and response_received_at
    avg_processing_time = db.query(
        func.avg(
            extract('epoch', BenEligibilityCheck.response_received_at) -
            extract('epoch', BenEligibilityCheck.created_at)
        )
    ).filter(
        BenEligibilityCheck.organization_id == ctx.org_id,
        BenEligibilityCheck.created_at >= start_datetime,
        BenEligibilityCheck.created_at <= end_datetime,
        BenEligibilityCheck.response_received_at.isnot(None),
        BenEligibilityCheck.status == 'success'
    ).scalar()

    avg_processing_time_seconds = round(avg_processing_time, 2) if avg_processing_time else None

    summary = DashboardSummary(
        total_patients=total_patients,
        total_vobs=total_vobs,
        total_facilities=total_facilities,
        active_coverage_rate=round(active_coverage_rate, 1),
        total_vobs_period=total_vobs_period,
        vobs_previous_period=vobs_previous_period,
        vobs_change_percent=vobs_change_percent,
        patients_previous_period=patients_previous_period,
        patients_change_percent=patients_change_percent,
        success_count=success_count,
        error_count=error_count,
        success_rate=round(success_rate, 1),
        avg_processing_time_seconds=avg_processing_time_seconds,
    )

    # ==========================================================================
    # VOBs BY DAY (time series)
    # ==========================================================================

    vobs_by_day_query = db.query(
        cast(BenEligibilityCheck.created_at, Date).label('date'),
        func.count(BenEligibilityCheck.id).label('count')
    ).filter(
        BenEligibilityCheck.organization_id == ctx.org_id,
        BenEligibilityCheck.created_at >= start_datetime,
        BenEligibilityCheck.created_at <= end_datetime
    ).group_by(
        cast(BenEligibilityCheck.created_at, Date)
    ).order_by('date').all()

    # Fill in missing days with 0
    vobs_by_day = []
    current_date = start_date
    day_counts = {str(row.date): row.count for row in vobs_by_day_query}
    while current_date <= end_date:
        date_str = str(current_date)
        vobs_by_day.append(VOBsByDay(
            date=date_str,
            count=day_counts.get(date_str, 0)
        ))
        current_date += timedelta(days=1)

    # ==========================================================================
    # VOBs BY STATE
    # Use COALESCE to check patient.state first, then fallback to subscriber_address->>'state' from eligibility check
    # ==========================================================================

    # Use COALESCE to get state from patient OR from subscriber_address JSONB
    state_expr = func.coalesce(
        BenPatient.state,
        BenEligibilityCheck.subscriber_address.op('->>')('state')
    )

    vobs_by_state_query = db.query(
        state_expr.label('state'),
        func.count(BenEligibilityCheck.id).label('count')
    ).join(
        BenPatient, BenEligibilityCheck.patient_id == BenPatient.id
    ).filter(
        BenEligibilityCheck.organization_id == ctx.org_id,
        BenEligibilityCheck.created_at >= start_datetime,
        BenEligibilityCheck.created_at <= end_datetime,
        state_expr.isnot(None),
        state_expr != ''
    ).group_by(state_expr).order_by(func.count(BenEligibilityCheck.id).desc()).all()

    vobs_by_state = [
        VOBsByState(
            state=row.state.upper() if row.state else row.state,
            state_name=STATE_NAMES.get(row.state.upper(), row.state) if row.state else "Unknown",
            count=row.count
        )
        for row in vobs_by_state_query if row.state
    ]

    # ==========================================================================
    # TOP PAYERS
    # ==========================================================================

    top_payers_query = db.query(
        BenInsurancePolicy.payer_name,
        func.count(BenEligibilityCheck.id).label('count')
    ).join(
        BenInsurancePolicy, BenEligibilityCheck.policy_id == BenInsurancePolicy.id
    ).filter(
        BenEligibilityCheck.organization_id == ctx.org_id,
        BenEligibilityCheck.created_at >= start_datetime,
        BenEligibilityCheck.created_at <= end_datetime
    ).group_by(BenInsurancePolicy.payer_name).order_by(
        func.count(BenEligibilityCheck.id).desc()
    ).limit(10).all()

    top_payers = [
        PayerCount(payer_name=row.payer_name or "Unknown", count=row.count)
        for row in top_payers_query
    ]

    # ==========================================================================
    # PLAN TYPES
    # ==========================================================================
    # Try from eligibility check first, then fall back to insurance policy

    plan_types_query = db.query(
        BenEligibilityCheck.plan_type,
        func.count(BenEligibilityCheck.id).label('count')
    ).filter(
        BenEligibilityCheck.organization_id == ctx.org_id,
        BenEligibilityCheck.created_at >= start_datetime,
        BenEligibilityCheck.created_at <= end_datetime,
        BenEligibilityCheck.plan_type.isnot(None)
    ).group_by(BenEligibilityCheck.plan_type).order_by(
        func.count(BenEligibilityCheck.id).desc()
    ).all()

    # If no plan types from eligibility checks, try from insurance policies
    if not plan_types_query:
        plan_types_query = db.query(
            BenInsurancePolicy.plan_type,
            func.count(BenEligibilityCheck.id).label('count')
        ).join(
            BenInsurancePolicy, BenEligibilityCheck.policy_id == BenInsurancePolicy.id
        ).filter(
            BenEligibilityCheck.organization_id == ctx.org_id,
            BenEligibilityCheck.created_at >= start_datetime,
            BenEligibilityCheck.created_at <= end_datetime,
            BenInsurancePolicy.plan_type.isnot(None)
        ).group_by(BenInsurancePolicy.plan_type).order_by(
            func.count(BenEligibilityCheck.id).desc()
        ).all()

    plan_types = [
        PlanTypeCount(plan_type=row.plan_type or "Unknown", count=row.count)
        for row in plan_types_query
    ]

    # ==========================================================================
    # INSURANCE TYPES (Commercial, Medicare, Medicaid)
    # ==========================================================================

    # Determine insurance type based on is_medicare, is_medicaid flags
    insurance_types_data = []

    medicare_count = db.query(func.count(BenEligibilityCheck.id)).filter(
        BenEligibilityCheck.organization_id == ctx.org_id,
        BenEligibilityCheck.created_at >= start_datetime,
        BenEligibilityCheck.created_at <= end_datetime,
        BenEligibilityCheck.is_medicare == True
    ).scalar() or 0

    medicaid_count = db.query(func.count(BenEligibilityCheck.id)).filter(
        BenEligibilityCheck.organization_id == ctx.org_id,
        BenEligibilityCheck.created_at >= start_datetime,
        BenEligibilityCheck.created_at <= end_datetime,
        BenEligibilityCheck.is_medicaid == True
    ).scalar() or 0

    commercial_count = total_vobs_period - medicare_count - medicaid_count
    if commercial_count < 0:
        commercial_count = 0

    if commercial_count > 0:
        insurance_types_data.append(InsuranceTypeCount(insurance_type="Commercial", count=commercial_count))
    if medicare_count > 0:
        insurance_types_data.append(InsuranceTypeCount(insurance_type="Medicare", count=medicare_count))
    if medicaid_count > 0:
        insurance_types_data.append(InsuranceTypeCount(insurance_type="Medicaid", count=medicaid_count))

    # Sort by count descending
    insurance_types = sorted(insurance_types_data, key=lambda x: x.count, reverse=True)

    # ==========================================================================
    # WORKFLOW STATUS
    # ==========================================================================

    workflow_status_query = db.query(
        BenEligibilityCheck.workflow_status,
        func.count(BenEligibilityCheck.id).label('count')
    ).filter(
        BenEligibilityCheck.organization_id == ctx.org_id,
        BenEligibilityCheck.created_at >= start_datetime,
        BenEligibilityCheck.created_at <= end_datetime
    ).group_by(BenEligibilityCheck.workflow_status).order_by(
        func.count(BenEligibilityCheck.id).desc()
    ).all()

    workflow_status = [
        WorkflowStatusCount(status=row.workflow_status or "new", count=row.count)
        for row in workflow_status_query
    ]

    # ==========================================================================
    # PRIORITY DISTRIBUTION
    # ==========================================================================

    priority_query = db.query(
        BenEligibilityCheck.priority,
        func.count(BenEligibilityCheck.id).label('count')
    ).filter(
        BenEligibilityCheck.organization_id == ctx.org_id,
        BenEligibilityCheck.created_at >= start_datetime,
        BenEligibilityCheck.created_at <= end_datetime
    ).group_by(BenEligibilityCheck.priority).order_by(
        func.count(BenEligibilityCheck.id).desc()
    ).all()

    priority_distribution = [
        PriorityCount(priority=row.priority or "normal", count=row.count)
        for row in priority_query
    ]

    # ==========================================================================
    # PAYER DENIAL RATES
    # ==========================================================================

    # Get denial rates by payer (inactive coverage = denial)
    payer_denial_query = db.query(
        BenInsurancePolicy.payer_name,
        func.count(BenEligibilityCheck.id).label('total_vobs'),
        func.sum(func.cast(BenEligibilityCheck.is_active == True, Integer)).label('active_count'),
        func.sum(func.cast(BenEligibilityCheck.is_active == False, Integer)).label('inactive_count'),
    ).join(
        BenInsurancePolicy, BenEligibilityCheck.policy_id == BenInsurancePolicy.id
    ).filter(
        BenEligibilityCheck.organization_id == ctx.org_id,
        BenEligibilityCheck.created_at >= start_datetime,
        BenEligibilityCheck.created_at <= end_datetime,
        BenEligibilityCheck.is_active.isnot(None)  # Only count where we have coverage status
    ).group_by(BenInsurancePolicy.payer_name).having(
        func.count(BenEligibilityCheck.id) >= 2  # Only show payers with at least 2 VOBs
    ).order_by(
        (func.sum(func.cast(BenEligibilityCheck.is_active == False, Integer)) * 100.0 /
         func.count(BenEligibilityCheck.id)).desc()
    ).limit(10).all()

    payer_denial_rates = []
    for row in payer_denial_query:
        total = row.total_vobs or 0
        active = row.active_count or 0
        inactive = row.inactive_count or 0
        denial_rate = (inactive / total * 100) if total > 0 else 0.0
        payer_denial_rates.append(PayerDenialRate(
            payer_name=row.payer_name or "Unknown",
            total_vobs=total,
            active_count=active,
            inactive_count=inactive,
            denial_rate=round(denial_rate, 1)
        ))

    return BENDashboardResponse(
        summary=summary,
        vobs_by_day=vobs_by_day,
        vobs_by_state=vobs_by_state,
        top_payers=top_payers,
        plan_types=plan_types,
        insurance_types=insurance_types,
        workflow_status=workflow_status,
        priority_distribution=priority_distribution,
        payer_denial_rates=payer_denial_rates,
    )
