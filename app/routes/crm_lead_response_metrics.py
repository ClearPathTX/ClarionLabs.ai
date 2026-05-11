"""
CRM Lead Response Time & Admission Analytics
Shows when leads came in, how long until first call, and admission status.
"""

from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.session import get_db
from app.models.sqlalchemy_models import User
from app.services.ctm_call_fetcher import CTMCallFetcher
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

router = APIRouter(prefix="/crm/response-metrics", tags=["CRM - Response Metrics"])
security = HTTPBearer(auto_error=False)


# ==================== Pydantic Schemas ====================

class ResponseTimeStats(BaseModel):
    """Overall response time statistics"""
    total_leads: int
    leads_called: int
    leads_not_called: int
    pct_called: float
    avg_hours_to_call: Optional[float] = None
    median_hours_to_call: Optional[float] = None
    min_minutes_to_call: Optional[float] = None
    max_minutes_to_call: Optional[float] = None


class AdmissionStats(BaseModel):
    """Admission statistics"""
    total_leads: int
    admitted_count: int
    not_admitted_count: int
    unknown_status: int
    admission_rate: float


class ResponseTimeByAdmission(BaseModel):
    """Response time grouped by admission status"""
    admission_status: str  # "✅ Admitted", "❌ Not Admitted", "❓ Unknown"
    lead_count: int
    called_count: int
    pct_called: float
    avg_hours: Optional[float] = None
    median_hours: Optional[float] = None


class FacilityMetrics(BaseModel):
    """Metrics for a single facility"""
    facility_name: Optional[str]
    lead_count: int
    called_count: int
    pct_called: float
    avg_hours: Optional[float] = None
    admitted_count: int
    admission_rate: float


class ResponseTimeBucket(BaseModel):
    """Response time distribution bucket"""
    response_bucket: str  # "0-1 hours", "1-4 hours", etc.
    count: int
    percentage: float


class LeadSnapshot(BaseModel):
    """Single lead quick snapshot"""
    id: int
    full_name: Optional[str]
    phone_number: Optional[str]
    facility_name: Optional[str]
    created_time: Optional[datetime]
    last_call_at: Optional[datetime]
    hours_to_call: Optional[float]
    admitted: Optional[bool]
    status: Optional[str]
    dialer_status: Optional[str]


class DataQualityMetadata(BaseModel):
    """Metadata about data accuracy and limitations"""
    time_period: str
    accuracy_note: str
    known_limitations: List[str]
    recommendations: List[str]


class LeadResponseMetricsResponse(BaseModel):
    """Complete response metrics dashboard response"""
    overall_stats: ResponseTimeStats
    admission_stats: AdmissionStats
    by_admission: List[ResponseTimeByAdmission]
    top_facilities: List[FacilityMetrics]
    response_distribution: List[ResponseTimeBucket]
    recent_leads: List[LeadSnapshot]
    data_quality: DataQualityMetadata
    generated_at: datetime


# ==================== CTM First-Call Metrics ====================

class CTMCallMatchResult(BaseModel):
    """Result of a CTM call matched to a lead"""
    lead_id: int
    lead_name: Optional[str]
    phone_number: Optional[str]
    facility_name: Optional[str]
    created_time: Optional[datetime]
    first_call_time: Optional[datetime]
    response_hours: float
    call_outcome: Optional[str]
    is_new_caller: bool


class CTMFirstCallMetrics(BaseModel):
    """CTM-based accurate first-call response metrics"""
    total_leads_analyzed: int
    matched_to_ctm: int
    match_percentage: float
    avg_response_hours: Optional[float]
    median_response_hours: Optional[float]
    min_response_hours: Optional[float]
    max_response_hours: Optional[float]
    matched_leads: List[CTMCallMatchResult]
    comparison_with_database: dict  # Comparison with last_call_at metrics
    data_quality: DataQualityMetadata
    generated_at: datetime


# ==================== Endpoints ====================

async def get_current_user_or_fail(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(security),
    app_db: Session = Depends(get_db),
) -> User:
    """Get current user from JWT token"""
    if not credentials:
        raise HTTPException(status_code=401, detail="Missing authentication")
    user = await get_current_user(request=request, credentials=credentials, db=app_db)
    return user


@router.get("/overview", response_model=LeadResponseMetricsResponse)
async def get_lead_response_metrics(
    facility_name: Optional[str] = Query(None, description="Filter by facility name"),
    days: int = Query(30, ge=7, le=90, description="Number of days to analyze (default: 30 for data accuracy)"),
    user: User = Depends(get_current_user_or_fail),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get comprehensive lead response time and admission metrics.

    Shows:
    - When leads came in vs when they were called
    - Average, median response times
    - Admission rates by response time
    - Facility-level performance
    - Distribution of response times

    Note: Defaults to last 30 days for data accuracy.
    Historical data (>30 days) may show inflated response times due to:
    - Multiple calls per lead (last_call_at represents final call, not first)
    - Early dialer performance issues (October-December 2025)
    """
    try:
        facility_filter = ""
        if facility_name:
            facility_filter = f"AND facility_name = '{facility_name}'"

        # Use recent data for accuracy (last N days)
        date_filter = f"AND created_time >= NOW() - INTERVAL '{days} days'"

        # Tenant org filter
        org_filter = f"AND organization_id = '{ctx.org_id}'" if ctx.org_id else ""

        # 1. Overall Response Time Statistics
        overall_query = f"""
            SELECT
                COUNT(*) as total_leads,
                COUNT(CASE WHEN last_call_at IS NOT NULL THEN 1 END) as leads_called,
                COUNT(CASE WHEN last_call_at IS NULL THEN 1 END) as leads_not_called,
                ROUND(100.0 * COUNT(CASE WHEN last_call_at IS NOT NULL THEN 1 END) /
                    NULLIF(COUNT(*), 0), 2) as pct_called,
                ROUND(AVG(EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600)::numeric, 2) as avg_hours_to_call,
                ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600)::numeric, 2) as median_hours_to_call,
                ROUND(MIN(EXTRACT(EPOCH FROM (last_call_at - created_time)) / 60)::numeric, 1) as min_minutes_to_call,
                ROUND(MAX(EXTRACT(EPOCH FROM (last_call_at - created_time)) / 60)::numeric, 1) as max_minutes_to_call
            FROM power_dialer_leads
            WHERE created_time IS NOT NULL {date_filter} {facility_filter} {org_filter}
        """
        overall_result = db.execute(text(overall_query)).fetchone()
        overall_stats = ResponseTimeStats(
            total_leads=overall_result[0] or 0,
            leads_called=overall_result[1] or 0,
            leads_not_called=overall_result[2] or 0,
            pct_called=overall_result[3] or 0,
            avg_hours_to_call=float(overall_result[4]) if overall_result[4] else None,
            median_hours_to_call=float(overall_result[5]) if overall_result[5] else None,
            min_minutes_to_call=float(overall_result[6]) if overall_result[6] else None,
            max_minutes_to_call=float(overall_result[7]) if overall_result[7] else None,
        )

        # 2. Admission Statistics
        admission_query = f"""
            SELECT
                COUNT(*) as total_leads,
                COUNT(CASE WHEN admitted = TRUE THEN 1 END) as admitted_count,
                COUNT(CASE WHEN admitted = FALSE THEN 1 END) as not_admitted_count,
                COUNT(CASE WHEN admitted IS NULL THEN 1 END) as unknown_status,
                ROUND(100.0 * COUNT(CASE WHEN admitted = TRUE THEN 1 END) /
                    NULLIF(COUNT(*), 0), 2) as admission_rate
            FROM power_dialer_leads
            WHERE created_time IS NOT NULL {date_filter} {facility_filter} {org_filter}
        """
        admission_result = db.execute(text(admission_query)).fetchone()
        admission_stats = AdmissionStats(
            total_leads=admission_result[0] or 0,
            admitted_count=admission_result[1] or 0,
            not_admitted_count=admission_result[2] or 0,
            unknown_status=admission_result[3] or 0,
            admission_rate=admission_result[4] or 0,
        )

        # 3. Response Time by Admission Status
        admission_breakdown_query = f"""
            SELECT
                CASE
                    WHEN admitted = TRUE THEN '✅ Admitted'
                    WHEN admitted = FALSE THEN '❌ Not Admitted'
                    ELSE '❓ Unknown'
                END as admission_status,
                COUNT(*) as lead_count,
                COUNT(CASE WHEN last_call_at IS NOT NULL THEN 1 END) as called_count,
                ROUND(100.0 * COUNT(CASE WHEN last_call_at IS NOT NULL THEN 1 END) /
                    NULLIF(COUNT(*), 0), 2) as pct_called,
                ROUND(AVG(EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600)::numeric, 2) as avg_hours,
                ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600)::numeric, 2) as median_hours
            FROM power_dialer_leads
            WHERE created_time IS NOT NULL {date_filter} {facility_filter} {org_filter}
            GROUP BY admitted
            ORDER BY admitted DESC NULLS LAST
        """
        admission_breakdown_results = db.execute(text(admission_breakdown_query)).fetchall()
        by_admission = [
            ResponseTimeByAdmission(
                admission_status=row[0],
                lead_count=row[1],
                called_count=row[2],
                pct_called=row[3],
                avg_hours=float(row[4]) if row[4] else None,
                median_hours=float(row[5]) if row[5] else None,
            )
            for row in admission_breakdown_results
        ]

        # 4. Top Facilities
        facilities_query = f"""
            SELECT
                facility_name,
                COUNT(*) as lead_count,
                COUNT(CASE WHEN last_call_at IS NOT NULL THEN 1 END) as called_count,
                ROUND(100.0 * COUNT(CASE WHEN last_call_at IS NOT NULL THEN 1 END) /
                    NULLIF(COUNT(*), 0), 2) as pct_called,
                ROUND(AVG(EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600)::numeric, 2) as avg_hours,
                COUNT(CASE WHEN admitted = TRUE THEN 1 END) as admitted_count,
                ROUND(100.0 * COUNT(CASE WHEN admitted = TRUE THEN 1 END) /
                    NULLIF(COUNT(*), 0), 2) as admission_rate
            FROM power_dialer_leads
            WHERE created_time IS NOT NULL AND facility_name IS NOT NULL {date_filter} {facility_filter} {org_filter}
            GROUP BY facility_name
            ORDER BY lead_count DESC
            LIMIT 10
        """
        facilities_results = db.execute(text(facilities_query)).fetchall()
        top_facilities = [
            FacilityMetrics(
                facility_name=row[0],
                lead_count=row[1],
                called_count=row[2],
                pct_called=row[3],
                avg_hours=float(row[4]) if row[4] else None,
                admitted_count=row[5],
                admission_rate=row[6],
            )
            for row in facilities_results
        ]

        # 5. Response Time Distribution
        distribution_query = f"""
            WITH bucketed AS (
                SELECT
                    CASE
                        WHEN EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600 <= 1 THEN '0-1 hours'
                        WHEN EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600 <= 4 THEN '1-4 hours'
                        WHEN EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600 <= 24 THEN '4-24 hours'
                        WHEN EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600 <= 72 THEN '1-3 days'
                        ELSE '>3 days'
                    END as response_bucket
                FROM power_dialer_leads
                WHERE last_call_at IS NOT NULL AND created_time IS NOT NULL {date_filter} {facility_filter} {org_filter}
            )
            SELECT
                response_bucket,
                COUNT(*) as count,
                ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) as percentage
            FROM bucketed
            GROUP BY response_bucket
            ORDER BY
                CASE response_bucket
                    WHEN '0-1 hours' THEN 1
                    WHEN '1-4 hours' THEN 2
                    WHEN '4-24 hours' THEN 3
                    WHEN '1-3 days' THEN 4
                    ELSE 5
                END
        """
        distribution_results = db.execute(text(distribution_query)).fetchall()
        response_distribution = [
            ResponseTimeBucket(
                response_bucket=row[0],
                count=row[1],
                percentage=float(row[2]),
            )
            for row in distribution_results
        ]

        # 6. Recent Leads
        recent_query = f"""
            SELECT
                id,
                full_name,
                phone_number,
                facility_name,
                created_time,
                last_call_at,
                ROUND(EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600, 1) as hours_to_call,
                admitted,
                status,
                dialer_status
            FROM power_dialer_leads
            WHERE created_time IS NOT NULL {date_filter} {facility_filter} {org_filter}
            ORDER BY created_time DESC
            LIMIT 20
        """
        recent_results = db.execute(text(recent_query)).fetchall()
        recent_leads = [
            LeadSnapshot(
                id=row[0],
                full_name=row[1],
                phone_number=row[2],
                facility_name=row[3],
                created_time=row[4],
                last_call_at=row[5],
                hours_to_call=float(row[6]) if row[6] else None,
                admitted=row[7],
                status=row[8],
                dialer_status=row[9],
            )
            for row in recent_results
        ]

        # Data quality metadata
        data_quality = DataQualityMetadata(
            time_period=f"Last {days} days (most accurate)",
            accuracy_note="Data reflects response times for recent leads when dialer performance was optimal",
            known_limitations=[
                "Metrics show time to LAST call, not first call",
                "For recent data (~14-30 days), these are approximately equal",
                "Historical data (>30 days) may show inflated times due to multiple calls per lead",
                "Admission data is not yet populated in the system"
            ],
            recommendations=[
                "Use 14-30 day window for most accurate assessment",
                "Monitor trends week-over-week for performance changes",
                "Consider facility-specific patterns and staffing levels",
                "Track first-call-time separately once system is updated"
            ]
        )

        return LeadResponseMetricsResponse(
            overall_stats=overall_stats,
            admission_stats=admission_stats,
            by_admission=by_admission,
            top_facilities=top_facilities,
            response_distribution=response_distribution,
            recent_leads=recent_leads,
            data_quality=data_quality,
            generated_at=datetime.utcnow(),
        )

    except Exception as e:
        logger.error(f"Error fetching response metrics: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/facility/{facility_name}", response_model=LeadResponseMetricsResponse)
async def get_facility_response_metrics(
    facility_name: str,
    days: int = Query(30, ge=7, le=90, description="Number of days to analyze"),
    user: User = Depends(get_current_user_or_fail),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get response time metrics for a specific facility.
    """
    return await get_lead_response_metrics(facility_name=facility_name, days=days, user=user, db=db, ctx=ctx)


@router.get("/ctm-first-calls", response_model=CTMFirstCallMetrics)
async def get_ctm_first_call_metrics(
    days: int = Query(7, ge=1, le=30, description="Number of days to fetch from CTM (default: 7)"),
    user: User = Depends(get_current_user_or_fail),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get ACCURATE first-call response times by matching CTM call records to leads.

    This endpoint provides real first-call response times by:
    1. Fetching call records from CTM API for the last N days
    2. Matching calls to power_dialer_leads by phone number
    3. Calculating response time: time from lead creation to first call

    Returns comparison with database last_call_at metric.

    Why CTM data is more accurate:
    - CTM has actual call timestamp with timezone
    - Tracks first call vs last call distinction
    - Not affected by multiple calls per lead
    """
    try:
        from datetime import timezone as dt_timezone

        # Fetch calls from CTM API (short-circuits for demo orgs)
        fetcher = CTMCallFetcher(organization_id=ctx.org_id)
        first_calls = fetcher.get_first_calls_by_phone(days=days)

        if not first_calls:
            # Return empty results if no CTM data
            return CTMFirstCallMetrics(
                total_leads_analyzed=0,
                matched_to_ctm=0,
                match_percentage=0.0,
                avg_response_hours=None,
                median_response_hours=None,
                min_response_hours=None,
                max_response_hours=None,
                matched_leads=[],
                comparison_with_database={},
                data_quality=DataQualityMetadata(
                    time_period=f"Last {days} days from CTM",
                    accuracy_note="No CTM data available for this period",
                    known_limitations=["No calls found in CTM"],
                    recommendations=["Verify CTM API credentials and data availability"]
                ),
                generated_at=datetime.utcnow(),
            )

        # Tenant org filter
        org_filter = f"AND organization_id = '{ctx.org_id}'" if ctx.org_id else ""

        # Fetch recent leads from database
        leads_query = f"""
            SELECT
                id,
                full_name,
                phone_number,
                facility_name,
                created_time
            FROM power_dialer_leads
            WHERE created_time IS NOT NULL
                AND created_time >= NOW() - INTERVAL '{days} days'
                {org_filter}
            ORDER BY created_time DESC
        """
        leads_result = db.execute(text(leads_query)).fetchall()

        # Helper function to normalize phone
        def normalize_phone(phone: str) -> str:
            if not phone:
                return ""
            digits = "".join(c for c in phone if c.isdigit())
            if len(digits) == 10:
                digits = "1" + digits
            return digits

        # Match CTM calls to leads
        matched_leads = []
        response_times = []

        for lead in leads_result:
            lead_phone = normalize_phone(lead[2])  # phone_number

            if lead_phone in first_calls:
                ctm_call = first_calls[lead_phone]

                if lead[4] and ctm_call.call_datetime:  # created_time and call_datetime
                    # Convert to UTC for proper comparison
                    if ctm_call.call_datetime.tzinfo:
                        call_datetime_utc = ctm_call.call_datetime.astimezone(dt_timezone.utc).replace(tzinfo=None)
                    else:
                        call_datetime_utc = ctm_call.call_datetime

                    # Filter: Only business hours (10am-5pm) and weekdays (Mon-Fri)
                    call_hour = call_datetime_utc.hour
                    call_weekday = call_datetime_utc.weekday()  # 0=Mon, 6=Sun

                    # Skip if outside business hours (10am-5pm) or on weekend (Sat=5, Sun=6)
                    if call_hour < 10 or call_hour >= 17 or call_weekday >= 5:
                        continue

                    lead_created_utc = lead[4].replace(tzinfo=None)
                    time_diff = call_datetime_utc - lead_created_utc
                    hours = time_diff.total_seconds() / 3600

                    response_times.append(hours)
                    matched_leads.append(CTMCallMatchResult(
                        lead_id=lead[0],
                        lead_name=lead[1],
                        phone_number=lead_phone[-10:] if len(lead_phone) >= 10 else lead_phone,
                        facility_name=lead[3],
                        created_time=lead[4],
                        first_call_time=call_datetime_utc,
                        response_hours=round(hours, 2),
                        call_outcome=ctm_call.call_outcome,
                        is_new_caller=ctm_call.is_first_call
                    ))

        # Calculate statistics
        total_leads = len(leads_result)
        matched_count = len(matched_leads)
        match_pct = (matched_count / total_leads * 100) if total_leads > 0 else 0

        avg_response = sum(response_times) / len(response_times) if response_times else None
        if response_times:
            response_times_sorted = sorted(response_times)
            median_response = response_times_sorted[len(response_times_sorted) // 2]
            min_response = min(response_times)
            max_response = max(response_times)
        else:
            median_response = None
            min_response = None
            max_response = None

        # Get database comparison (last_call_at metrics)
        db_comparison_query = f"""
            SELECT
                ROUND(AVG(EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600)::numeric, 2) as avg_hours,
                ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600)::numeric, 2) as median_hours
            FROM power_dialer_leads
            WHERE created_time IS NOT NULL
                AND last_call_at IS NOT NULL
                AND created_time >= NOW() - INTERVAL '{days} days'
                {org_filter}
        """
        db_comparison = db.execute(text(db_comparison_query)).fetchone()

        comparison = {
            "database_avg_hours": float(db_comparison[0]) if db_comparison[0] else None,
            "database_median_hours": float(db_comparison[1]) if db_comparison[1] else None,
            "ctm_avg_hours": avg_response,
            "ctm_median_hours": median_response,
            "note": "Database shows time to LAST call, CTM shows time to FIRST call",
            "improvement_pct": ((float(db_comparison[0]) - avg_response) / float(db_comparison[0]) * 100) if db_comparison[0] and avg_response else None
        }

        return CTMFirstCallMetrics(
            total_leads_analyzed=total_leads,
            matched_to_ctm=matched_count,
            match_percentage=round(match_pct, 2),
            avg_response_hours=avg_response,
            median_response_hours=median_response,
            min_response_hours=min_response,
            max_response_hours=max_response,
            matched_leads=matched_leads,
            comparison_with_database=comparison,
            data_quality=DataQualityMetadata(
                time_period=f"Last {days} days (CTM API) - Business Hours Only",
                accuracy_note="Data represents actual first-call times during business hours (10am-5pm, weekdays only)",
                known_limitations=[
                    "Filtered to weekdays only (Monday-Friday)",
                    "Filtered to business hours only (10am-5pm)",
                    "Match rate depends on phone number data quality in both systems",
                    "CTM data may include test calls or system numbers",
                    "Time differences based on CTM timezone (Pacific)"
                ],
                recommendations=[
                    "Use CTM data for accurate first-call response assessment during business hours",
                    "Compare with database last_call_at to understand multi-call patterns",
                    "Monitor match rate to identify data quality issues",
                    "Note: Weekend and after-hours calls are excluded from this analysis"
                ]
            ),
            generated_at=datetime.utcnow(),
        )

    except Exception as e:
        logger.error(f"Error fetching CTM first-call metrics: {e}")
        raise HTTPException(status_code=500, detail=str(e))
