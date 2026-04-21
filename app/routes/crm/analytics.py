"""
CRM Analytics API endpoints.

Provides endpoints for CRM analytics, conversion funnels, campaign performance,
call analytics, geographic analytics, and filter options.
"""

import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import and_, case, distinct, func
from sqlalchemy.orm import Session

from app.middleware.rate_limiting import limiter as _limiter

from .helpers import get_user_or_api_key, get_org_id_for_user
from .schemas import (
    CRMAnalytics,
    ConversionFunnel,
    CampaignPerformanceSummary,
    CallAnalytics,
    CallDurationByCampaign,
    CallAnswerRateByHour,
    CallDurationAdmissionCorrelation,
    GeographicAnalytics,
    StateAnalytics,
    CityAnalytics,
)
from app.db.session import get_db
from app.models.sqlalchemy_models import User, CRMEnhancement, CallLevelData, CampaignPerformance
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter


logger = logging.getLogger(__name__)

router = APIRouter(tags=["CRM - Analytics"])


@router.get("/analytics/overview", response_model=CRMAnalytics)
@_limiter.limit("10/minute")
async def get_crm_analytics(
    request: Request,
    date_from: Optional[datetime] = Query(None, description="Filter from date"),
    date_to: Optional[datetime] = Query(None, description="Filter to date"),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get CRM overview analytics.

    Performance note: this endpoint previously ran 6 separate COUNT / GROUP BY
    queries against crm_enhancement. For large orgs (1.8M+ rows) that hammered
    the DB — the 2026-04-20 load test measured p50 8.6s and RDS CPU 88%.
    Collapsed to 3 round trips (1 aggregate + 2 GROUP BYs). The aggregate uses
    FILTER clauses so each metric is a single scan-with-predicate instead of
    a separate scan per metric. Expected 5-10× speedup at the same row volume.
    """
    try:
        org_id = get_org_id_for_user(user, db)

        # Build the org + date filter once; reused across all three queries so
        # each one is a single predicate-pushdown pass over ix_crm_org_lead_created.
        seven_days_ago = datetime.now() - timedelta(days=7)
        base_filters = []
        if org_id:
            base_filters.append(CRMEnhancement.organization_id == org_id)
        if date_from:
            base_filters.append(CRMEnhancement.lead_created_at >= date_from)
        if date_to:
            base_filters.append(CRMEnhancement.lead_created_at <= date_to)

        # Query 1 — aggregate all scalar counts in a single row.
        # Each COUNT(CASE WHEN ...) shares the same scan of crm_enhancement.
        agg = db.query(
            func.count(CRMEnhancement.id).label("total"),
            func.count(
                case((CRMEnhancement.vob_verified == True, 1))
            ).label("vob_verified"),
            func.count(
                case((CRMEnhancement.admitted == True, 1))
            ).label("admitted"),
            func.count(
                case((CRMEnhancement.lead_created_at >= seven_days_ago, 1))
            ).label("recent"),
        )
        if base_filters:
            agg = agg.filter(and_(*base_filters))
        row = agg.one()
        total_leads = row.total or 0
        vob_verified_count = row.vob_verified or 0
        admitted_count = row.admitted or 0
        recent_activity_count = row.recent or 0

        # Query 2 — status histogram (can't collapse; GROUP BY produces N rows)
        status_query = db.query(
            CRMEnhancement.status,
            func.count(CRMEnhancement.id)
        )
        if base_filters:
            status_query = status_query.filter(and_(*base_filters))
        leads_by_status = {
            status: count
            for status, count in status_query.group_by(CRMEnhancement.status).all()
            if status
        }

        # Query 3 — source histogram
        source_query = db.query(
            CRMEnhancement.lead_source,
            func.count(CRMEnhancement.id)
        )
        if base_filters:
            source_query = source_query.filter(and_(*base_filters))
        leads_by_source = {
            source: count
            for source, count in source_query.group_by(CRMEnhancement.lead_source).all()
            if source
        }

        # Calculate rates (as decimals 0.0-1.0, not percentages)
        vob_rate = (vob_verified_count / total_leads) if total_leads > 0 else 0
        admission_rate = (admitted_count / total_leads) if total_leads > 0 else 0
        conversion_rate = admission_rate  # Same as admission rate for now

        return CRMAnalytics(
            total_leads=total_leads,
            vob_verified_count=vob_verified_count,
            admitted_count=admitted_count,
            vob_rate=round(vob_rate, 2),
            admission_rate=round(admission_rate, 2),
            conversion_rate=round(conversion_rate, 2),
            leads_by_status=leads_by_status,
            leads_by_source=leads_by_source,
            recent_activity_count=recent_activity_count
        )

    except Exception as e:
        logger.error(f"Error fetching CRM analytics: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error fetching analytics: {str(e)}")


@router.get("/analytics/funnel", response_model=ConversionFunnel)
async def get_conversion_funnel(
    date_from: Optional[datetime] = Query(None, description="Filter from date"),
    date_to: Optional[datetime] = Query(None, description="Filter to date"),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get conversion funnel data
    """
    try:
        org_id = get_org_id_for_user(user, db)

        query = db.query(CRMEnhancement)

        if org_id:
            query = query.filter(CRMEnhancement.organization_id == org_id)

        if date_from:
            query = query.filter(CRMEnhancement.lead_created_at >= date_from)
        if date_to:
            query = query.filter(CRMEnhancement.lead_created_at <= date_to)

        total_leads = query.count()

        # For now, use status to determine contacted
        contacted = query.filter(CRMEnhancement.status != "New Lead").count()
        vob_verified = query.filter(CRMEnhancement.vob_verified == True).count()
        admitted = query.filter(CRMEnhancement.admitted == True).count()

        # Calculate conversion rates
        conversion_rates = {
            "lead_to_contact": (contacted / total_leads * 100) if total_leads > 0 else 0,
            "contact_to_vob": (vob_verified / contacted * 100) if contacted > 0 else 0,
            "vob_to_admit": (admitted / vob_verified * 100) if vob_verified > 0 else 0,
            "lead_to_admit": (admitted / total_leads * 100) if total_leads > 0 else 0,
        }

        return ConversionFunnel(
            total_leads=total_leads,
            contacted=contacted,
            vob_verified=vob_verified,
            admitted=admitted,
            conversion_rates={k: round(v, 2) for k, v in conversion_rates.items()}
        )

    except Exception as e:
        logger.error(f"Error fetching conversion funnel: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error fetching funnel: {str(e)}")


@router.get("/analytics/campaigns", response_model=List[CampaignPerformanceSummary])
async def get_campaign_performance(
    days: Optional[int] = Query(None, description="Number of days to look back"),
    date_from: Optional[datetime] = Query(None, description="Filter from date"),
    date_to: Optional[datetime] = Query(None, description="Filter to date"),
    campaign_ids: Optional[str] = Query(None, description="Comma-separated campaign IDs"),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get all campaign performance metrics from campaign_performance table
    """
    try:
        org_id = get_org_id_for_user(user, db)

        # Calculate date range
        if days:
            date_to = datetime.now()
            date_from = date_to - timedelta(days=days)

        # Base query aggregating campaign performance
        query = db.query(
            CampaignPerformance.campaign_id,
            CampaignPerformance.campaign_name,
            CampaignPerformance.campaign_status,
            func.sum(CampaignPerformance.impressions).label('total_impressions'),
            func.sum(CampaignPerformance.clicks).label('total_clicks'),
            func.sum(CampaignPerformance.cost_micros).label('total_cost_micros'),
            func.sum(CampaignPerformance.conversions).label('total_conversions'),
            func.avg(CampaignPerformance.click_through_rate).label('avg_ctr'),
            func.avg(CampaignPerformance.conversion_rate).label('avg_conversion_rate'),
            func.avg(CampaignPerformance.roas).label('avg_roas')
        )

        # Apply date filters
        if date_from:
            query = query.filter(CampaignPerformance.date >= date_from)
        if date_to:
            query = query.filter(CampaignPerformance.date <= date_to)

        # Apply campaign ID filter if provided
        if campaign_ids:
            campaign_id_list = [int(cid.strip()) for cid in campaign_ids.split(',')]
            query = query.filter(CampaignPerformance.campaign_id.in_(campaign_id_list))

        if org_id:
            query = query.filter(CampaignPerformance.organization_id == org_id)

        # Group by campaign
        results = query.filter(
            CampaignPerformance.campaign_id.isnot(None)
        ).group_by(
            CampaignPerformance.campaign_id,
            CampaignPerformance.campaign_name,
            CampaignPerformance.campaign_status
        ).all()

        campaign_list = []
        for row in results:
            impressions = int(row.total_impressions or 0)
            clicks = int(row.total_clicks or 0)
            cost_micros = float(row.total_cost_micros or 0)
            conversions = float(row.total_conversions or 0)

            # Convert cost from micros to dollars
            cost = cost_micros / 1_000_000.0

            # Calculate metrics
            ctr = (clicks / impressions * 100) if impressions > 0 else 0
            conversion_rate = (conversions / clicks * 100) if clicks > 0 else 0
            cost_per_conversion = (cost / conversions) if conversions > 0 else None

            campaign_list.append(CampaignPerformanceSummary(
                campaign_id=row.campaign_id,
                campaign_name=row.campaign_name or f"Campaign {row.campaign_id}",
                status=row.campaign_status or "UNKNOWN",
                impressions=impressions,
                clicks=clicks,
                ctr=round(ctr, 2),
                cost=round(cost, 2),
                conversions=round(conversions, 2),
                cost_per_conversion=round(cost_per_conversion, 2) if cost_per_conversion else None,
                conversion_rate=round(conversion_rate, 2),
                roas=round(float(row.avg_roas), 2) if row.avg_roas else None
            ))

        # Sort by cost descending
        campaign_list.sort(key=lambda x: x.cost, reverse=True)

        return campaign_list

    except Exception as e:
        logger.error(f"Error fetching campaign performance: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error fetching campaign performance: {str(e)}")


@router.get("/filters/statuses", response_model=List[str])
async def get_lead_statuses(
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get list of unique lead statuses for filtering
    """
    try:
        org_id = get_org_id_for_user(user, db)

        query = db.query(distinct(CRMEnhancement.status)).filter(
            CRMEnhancement.status.isnot(None)
        )
        if org_id:
            query = query.filter(CRMEnhancement.organization_id == org_id)
        statuses = query.all()

        return [status[0] for status in statuses if status[0]]

    except Exception as e:
        logger.error(f"Error fetching statuses: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error fetching statuses: {str(e)}")


@router.get("/filters/sources", response_model=List[str])
async def get_lead_sources(
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get list of unique lead sources for filtering
    """
    try:
        org_id = get_org_id_for_user(user, db)

        query = db.query(distinct(CRMEnhancement.lead_source)).filter(
            CRMEnhancement.lead_source.isnot(None)
        )
        if org_id:
            query = query.filter(CRMEnhancement.organization_id == org_id)
        sources = query.all()

        return [source[0] for source in sources if source[0]]

    except Exception as e:
        logger.error(f"Error fetching sources: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error fetching sources: {str(e)}")


@router.get("/filters/call-outcomes", response_model=List[str])
async def get_call_outcomes(
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get list of unique call outcomes for filtering
    """
    try:
        org_id = get_org_id_for_user(user, db)

        query = db.query(distinct(CallLevelData.call_outcome)).filter(
            CallLevelData.call_outcome.isnot(None)
        )
        if org_id:
            query = query.filter(CallLevelData.organization_id == org_id)
        outcomes = query.all()

        return [outcome[0] for outcome in outcomes if outcome[0]]

    except Exception as e:
        logger.error(f"Error fetching call outcomes: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error fetching call outcomes: {str(e)}")


@router.get("/analytics/call-analytics", response_model=CallAnalytics)
async def get_call_analytics(
    date_from: Optional[datetime] = Query(None, description="Filter from date"),
    date_to: Optional[datetime] = Query(None, description="Filter to date"),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get comprehensive call analytics including:
    - Average call duration by campaign
    - Call answer rate by hour of day
    - Correlation between call duration and admission rate
    """
    try:
        org_id = get_org_id_for_user(user, db)

        # Base query with date filters
        base_query = db.query(CallLevelData)
        if org_id:
            base_query = base_query.filter(CallLevelData.organization_id == org_id)
        if date_from:
            base_query = base_query.filter(CallLevelData.call_datetime >= date_from)
        if date_to:
            base_query = base_query.filter(CallLevelData.call_datetime <= date_to)

        # 1. Average call duration by campaign
        duration_by_campaign_data = (
            base_query
            .join(CampaignPerformance, CallLevelData.campaign_id == CampaignPerformance.campaign_id)
            .filter(CallLevelData.call_duration_seconds.isnot(None))
            .filter(CallLevelData.call_duration_seconds > 0)
            .with_entities(
                CallLevelData.campaign_id,
                CampaignPerformance.campaign_name,
                func.avg(CallLevelData.call_duration_seconds).label('avg_duration'),
                func.count(CallLevelData.call_id).label('total_calls')
            )
            .group_by(CallLevelData.campaign_id, CampaignPerformance.campaign_name)
            .all()
        )

        duration_by_campaign = [
            CallDurationByCampaign(
                campaign_id=row.campaign_id,
                campaign_name=row.campaign_name,
                avg_duration_seconds=float(row.avg_duration),
                total_calls=row.total_calls
            )
            for row in duration_by_campaign_data
        ]

        # 2. Call answer rate by hour of day
        # Consider calls "answered" if they have a duration > 0
        answer_rate_by_hour_data = (
            base_query
            .filter(CallLevelData.call_datetime.isnot(None))
            .with_entities(
                func.extract('hour', CallLevelData.call_datetime).label('hour'),
                func.count(CallLevelData.call_id).label('total_calls'),
                func.sum(
                    case(
                        (CallLevelData.call_duration_seconds > 0, 1),
                        else_=0
                    )
                ).label('answered_calls')
            )
            .group_by(func.extract('hour', CallLevelData.call_datetime))
            .order_by('hour')
            .all()
        )

        answer_rate_by_hour = [
            CallAnswerRateByHour(
                hour=int(row.hour),
                total_calls=row.total_calls,
                answered_calls=row.answered_calls,
                answer_rate=float(row.answered_calls / row.total_calls if row.total_calls > 0 else 0)
            )
            for row in answer_rate_by_hour_data
        ]

        # 3. Correlation between call duration and admission rate
        # Need to join with CRMEnhancement to get admission data
        # Create duration buckets
        correlation_query = db.query(
            case(
                (CallLevelData.call_duration_seconds <= 60, '0-60s'),
                (CallLevelData.call_duration_seconds <= 180, '60-180s'),
                (CallLevelData.call_duration_seconds <= 300, '180-300s'),
                else_='300+'
            ).label('duration_bucket'),
            func.count(CallLevelData.call_id).label('total_calls'),
            func.avg(CallLevelData.call_duration_seconds).label('avg_duration'),
            func.sum(
                case(
                    (CRMEnhancement.admitted == True, 1),
                    else_=0
                )
            ).label('admitted_count')
        ).join(
            CRMEnhancement, CallLevelData.gclid == CRMEnhancement.gclid, isouter=True
        ).filter(
            CallLevelData.call_duration_seconds.isnot(None),
            CallLevelData.call_duration_seconds > 0
        )

        if org_id:
            correlation_query = correlation_query.filter(CallLevelData.organization_id == org_id)
        if date_from:
            correlation_query = correlation_query.filter(CallLevelData.call_datetime >= date_from)
        if date_to:
            correlation_query = correlation_query.filter(CallLevelData.call_datetime <= date_to)

        correlation_data = correlation_query.group_by('duration_bucket').all()

        duration_admission_correlation = [
            CallDurationAdmissionCorrelation(
                duration_bucket=row.duration_bucket,
                total_calls=row.total_calls,
                admitted_count=row.admitted_count or 0,
                admission_rate=float((row.admitted_count or 0) / row.total_calls if row.total_calls > 0 else 0),
                avg_duration_seconds=float(row.avg_duration)
            )
            for row in correlation_data
        ]

        return CallAnalytics(
            duration_by_campaign=duration_by_campaign,
            answer_rate_by_hour=answer_rate_by_hour,
            duration_admission_correlation=duration_admission_correlation
        )

    except Exception as e:
        logger.error(f"Error fetching call analytics: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error fetching call analytics: {str(e)}")


@router.get("/analytics/geographic", response_model=GeographicAnalytics)
async def get_geographic_analytics(
    date_from: Optional[datetime] = Query(None, description="Filter from date"),
    date_to: Optional[datetime] = Query(None, description="Filter to date"),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get geographic analytics showing call and lead metrics by state and city.
    Includes call volume, answer rates, and admission rates by geographic location.
    """
    try:
        # US state abbreviation to full name mapping
        state_names = {
            'AL': 'Alabama', 'AK': 'Alaska', 'AZ': 'Arizona', 'AR': 'Arkansas', 'CA': 'California',
            'CO': 'Colorado', 'CT': 'Connecticut', 'DE': 'Delaware', 'FL': 'Florida', 'GA': 'Georgia',
            'HI': 'Hawaii', 'ID': 'Idaho', 'IL': 'Illinois', 'IN': 'Indiana', 'IA': 'Iowa',
            'KS': 'Kansas', 'KY': 'Kentucky', 'LA': 'Louisiana', 'ME': 'Maine', 'MD': 'Maryland',
            'MA': 'Massachusetts', 'MI': 'Michigan', 'MN': 'Minnesota', 'MS': 'Mississippi', 'MO': 'Missouri',
            'MT': 'Montana', 'NE': 'Nebraska', 'NV': 'Nevada', 'NH': 'New Hampshire', 'NJ': 'New Jersey',
            'NM': 'New Mexico', 'NY': 'New York', 'NC': 'North Carolina', 'ND': 'North Dakota', 'OH': 'Ohio',
            'OK': 'Oklahoma', 'OR': 'Oregon', 'PA': 'Pennsylvania', 'RI': 'Rhode Island', 'SC': 'South Carolina',
            'SD': 'South Dakota', 'TN': 'Tennessee', 'TX': 'Texas', 'UT': 'Utah', 'VT': 'Vermont',
            'VA': 'Virginia', 'WA': 'Washington', 'WV': 'West Virginia', 'WI': 'Wisconsin', 'WY': 'Wyoming',
            'DC': 'District of Columbia', 'PR': 'Puerto Rico'
        }

        org_id = get_org_id_for_user(user, db)

        # Base query with date filters
        base_query = db.query(CallLevelData)
        if org_id:
            base_query = base_query.filter(CallLevelData.organization_id == org_id)
        if date_from:
            base_query = base_query.filter(CallLevelData.call_datetime >= date_from)
        if date_to:
            base_query = base_query.filter(CallLevelData.call_datetime <= date_to)

        # 1. Aggregate call data by state
        state_call_data = (
            base_query
            .filter(CallLevelData.state.isnot(None))
            .with_entities(
                CallLevelData.state,
                func.count(CallLevelData.call_id).label('total_calls'),
                func.sum(
                    case(
                        (CallLevelData.call_duration_seconds > 0, 1),
                        else_=0
                    )
                ).label('answered_calls'),
                func.avg(
                    case(
                        (CallLevelData.call_duration_seconds > 0, CallLevelData.call_duration_seconds),
                        else_=None
                    )
                ).label('avg_duration')
            )
            .group_by(CallLevelData.state)
            .all()
        )

        # 2. Get lead and admission data by state (via GCLID join)
        state_lead_data_query = (
            db.query(
                CallLevelData.state,
                func.count(distinct(CRMEnhancement.id)).label('total_leads'),
                func.sum(
                    case(
                        (CRMEnhancement.admitted == True, 1),
                        else_=0
                    )
                ).label('admitted_count')
            )
            .join(CRMEnhancement, CallLevelData.gclid == CRMEnhancement.gclid)
            .filter(CallLevelData.state.isnot(None))
        )

        if org_id:
            state_lead_data_query = state_lead_data_query.filter(CallLevelData.organization_id == org_id)
        if date_from:
            state_lead_data_query = state_lead_data_query.filter(CallLevelData.call_datetime >= date_from)
        if date_to:
            state_lead_data_query = state_lead_data_query.filter(CallLevelData.call_datetime <= date_to)

        state_lead_data = state_lead_data_query.group_by(CallLevelData.state).all()

        # Create a dict for easy lookup
        lead_data_by_state = {row.state: (row.total_leads, row.admitted_count or 0) for row in state_lead_data}

        # Combine call and lead data
        states = []
        for row in state_call_data:
            total_leads, admitted_count = lead_data_by_state.get(row.state, (0, 0))
            states.append(
                StateAnalytics(
                    state=row.state,
                    state_name=state_names.get(row.state, row.state),
                    total_calls=row.total_calls,
                    answered_calls=row.answered_calls or 0,
                    answer_rate=float((row.answered_calls or 0) / row.total_calls if row.total_calls > 0 else 0),
                    avg_duration_seconds=float(row.avg_duration or 0),
                    total_leads=total_leads,
                    admitted_count=admitted_count,
                    admission_rate=float(admitted_count / total_leads if total_leads > 0 else 0)
                )
            )

        # Sort by total calls descending
        states.sort(key=lambda x: x.total_calls, reverse=True)

        # 3. Get top cities by call volume
        city_data = (
            base_query
            .filter(CallLevelData.city.isnot(None))
            .filter(CallLevelData.state.isnot(None))
            .with_entities(
                CallLevelData.state,
                CallLevelData.city,
                func.count(CallLevelData.call_id).label('total_calls'),
                func.sum(
                    case(
                        (CallLevelData.call_duration_seconds > 0, 1),
                        else_=0
                    )
                ).label('answered_calls'),
                func.avg(
                    case(
                        (CallLevelData.call_duration_seconds > 0, CallLevelData.call_duration_seconds),
                        else_=None
                    )
                ).label('avg_duration')
            )
            .group_by(CallLevelData.state, CallLevelData.city)
            .order_by(func.count(CallLevelData.call_id).desc())
            .limit(20)
            .all()
        )

        top_cities = [
            CityAnalytics(
                state=row.state,
                city=row.city,
                total_calls=row.total_calls,
                answered_calls=row.answered_calls or 0,
                avg_duration_seconds=float(row.avg_duration or 0)
            )
            for row in city_data
        ]

        # Get total counts
        total_states_query = db.query(func.count(distinct(CallLevelData.state))).filter(CallLevelData.state.isnot(None))
        total_cities_query = db.query(func.count(distinct(CallLevelData.city))).filter(CallLevelData.city.isnot(None))
        if org_id:
            total_states_query = total_states_query.filter(CallLevelData.organization_id == org_id)
            total_cities_query = total_cities_query.filter(CallLevelData.organization_id == org_id)
        total_states = total_states_query.scalar() or 0
        total_cities = total_cities_query.scalar() or 0

        return GeographicAnalytics(
            states=states,
            top_cities=top_cities,
            total_states=total_states,
            total_cities=total_cities
        )

    except Exception as e:
        logger.error(f"Error fetching geographic analytics: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error fetching geographic analytics: {str(e)}")
