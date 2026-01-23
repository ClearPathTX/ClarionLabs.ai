from datetime import datetime, timedelta
from typing import List, Optional, Dict, Any
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, Query, Path
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy import func, distinct, Integer, or_, and_, case
from sqlalchemy.orm import Session

from app.core.security import get_api_key, get_current_user
from app.db.session import get_marketing_db, get_app_db
from app.models.sqlalchemy_models import (
    User,
    CRMEnhancement,
    CallLevelData,
    CampaignPerformance,
)
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

router = APIRouter(prefix="/crm", tags=["CRM"])
security = HTTPBearer(auto_error=False)


# Helper function to get user from JWT or allow API key
async def get_user_or_api_key(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
    app_db: Session = Depends(get_app_db)
) -> Optional[User]:
    """
    Accept either JWT token (for user auth) or API key (legacy).
    Returns User object if JWT is valid, None if API key is used.
    """
    if credentials:
        try:
            # Try JWT authentication - use app_db for user lookup
            user = await get_current_user(credentials, app_db)
            return user
        except:
            # If JWT fails, try API key
            pass

    # Fall back to API key authentication
    try:
        await get_api_key(credentials.credentials if credentials else None)
        return None  # API key auth - no user restrictions
    except:
        raise HTTPException(
            status_code=401,
            detail="Invalid authentication credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )


# Pydantic Models
class LeadListItem(BaseModel):
    """Lead item for list view"""
    id: int
    lead_id: str
    status: Optional[str]
    campaign_name: Optional[str]
    ad_group_name: Optional[str]
    lead_source: Optional[str]
    lead_created_at: Optional[datetime]
    vob_verified: Optional[bool]
    admitted: Optional[bool]
    vob_status: Optional[str]
    rate: Optional[float]
    gclid: Optional[str]
    campaign_id: Optional[int]
    notes: Optional[str]

    class Config:
        from_attributes = True


class LeadDetail(BaseModel):
    """Detailed lead information"""
    id: int
    lead_id: str
    gclid: Optional[str]
    campaign_id: Optional[int]
    campaign_name: Optional[str]
    ad_group_id: Optional[int]
    ad_group_name: Optional[str]
    status: Optional[str]
    lead_created_at: Optional[datetime]
    vob_verified: Optional[bool]
    admitted: Optional[bool]
    rate: Optional[float]
    vob_status: Optional[str]
    lead_source: Optional[str]
    created_at: Optional[datetime]
    notes: Optional[str]

    class Config:
        from_attributes = True


class CallListItem(BaseModel):
    """Call item for list view"""
    call_id: int
    gclid: Optional[str]
    caller_phone: Optional[str]
    call_datetime: Optional[datetime]
    call_duration_seconds: Optional[int]
    call_outcome: Optional[str]
    caller_age: Optional[int]
    caller_gender: Optional[str]
    city: Optional[str]
    state: Optional[str]
    campaign_id: Optional[int]

    class Config:
        from_attributes = True


class CallDetail(BaseModel):
    """Detailed call information"""
    call_id: int
    gclid: Optional[str]
    caller_phone: Optional[str]
    call_datetime: Optional[datetime]
    call_duration_seconds: Optional[int]
    transcript: Optional[str]
    call_outcome: Optional[str]
    caller_age: Optional[int]
    caller_gender: Optional[str]
    city: Optional[str]
    state: Optional[str]
    zip_code: Optional[str]
    campaign_id: Optional[int]
    ad_group_id: Optional[int]
    keyword: Optional[str]
    landing_page_url: Optional[str]

    class Config:
        from_attributes = True


class LeadUpdateRequest(BaseModel):
    """Request to update lead"""
    status: Optional[str] = None
    vob_verified: Optional[bool] = None
    admitted: Optional[bool] = None
    vob_status: Optional[str] = None
    rate: Optional[float] = None
    notes: Optional[str] = None


class LeadsListResponse(BaseModel):
    """Response for leads list"""
    leads: List[LeadListItem]
    total: int
    page: int
    page_size: int
    total_pages: int


class CRMAnalytics(BaseModel):
    """CRM overview analytics"""
    total_leads: int
    vob_verified_count: int
    admitted_count: int
    vob_rate: float
    admission_rate: float
    conversion_rate: float
    leads_by_status: Dict[str, int]
    leads_by_source: Dict[str, int]
    recent_activity_count: int


class ConversionFunnel(BaseModel):
    """Conversion funnel data"""
    total_leads: int
    contacted: int
    vob_verified: int
    admitted: int
    conversion_rates: Dict[str, float]


class CampaignROI(BaseModel):
    """Campaign ROI metrics"""
    campaign_id: int
    campaign_name: str
    total_leads: int
    vob_verified: int
    admitted: int
    vob_rate: float
    admission_rate: float


class CampaignPerformanceSummary(BaseModel):
    """Campaign performance summary from campaign_performance table"""
    campaign_id: int
    campaign_name: str
    status: str
    impressions: int
    clicks: int
    ctr: float
    cost: float
    conversions: float
    cost_per_conversion: Optional[float]
    conversion_rate: float
    roas: Optional[float]


class CallDurationByCampaign(BaseModel):
    """Average call duration by campaign"""
    campaign_id: int
    campaign_name: str
    avg_duration_seconds: float
    total_calls: int


class CallAnswerRateByHour(BaseModel):
    """Call answer rate by hour of day"""
    hour: int
    total_calls: int
    answered_calls: int
    answer_rate: float


class CallDurationAdmissionCorrelation(BaseModel):
    """Correlation between call duration and admission rate"""
    duration_bucket: str  # e.g., "0-60s", "60-180s", "180-300s", "300+"
    total_calls: int
    admitted_count: int
    admission_rate: float
    avg_duration_seconds: float


class CallAnalytics(BaseModel):
    """Complete call analytics"""
    duration_by_campaign: List[CallDurationByCampaign]
    answer_rate_by_hour: List[CallAnswerRateByHour]
    duration_admission_correlation: List[CallDurationAdmissionCorrelation]


class StateAnalytics(BaseModel):
    """Call and lead metrics by state"""
    state: str
    state_name: str
    total_calls: int
    answered_calls: int
    answer_rate: float
    avg_duration_seconds: float
    total_leads: int
    admitted_count: int
    admission_rate: float


class CityAnalytics(BaseModel):
    """Call metrics by city"""
    state: str
    city: str
    total_calls: int
    answered_calls: int
    avg_duration_seconds: float


class GeographicAnalytics(BaseModel):
    """Complete geographic analytics"""
    states: List[StateAnalytics]
    top_cities: List[CityAnalytics]
    total_states: int
    total_cities: int


# API Endpoints

@router.get("/leads", response_model=LeadsListResponse)
async def get_leads(
    status: Optional[str] = Query(None, description="Filter by lead status"),
    vob_verified: Optional[bool] = Query(None, description="Filter by VOB verification"),
    admitted: Optional[bool] = Query(None, description="Filter by admission status"),
    lead_source: Optional[str] = Query(None, description="Filter by lead source"),
    campaign_id: Optional[int] = Query(None, description="Filter by campaign ID"),
    search: Optional[str] = Query(None, description="Search by lead ID or GCLID"),
    date_from: Optional[datetime] = Query(None, description="Filter from date"),
    date_to: Optional[datetime] = Query(None, description="Filter to date"),
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(50, ge=1, le=500, description="Items per page"),
    sort_by: str = Query("lead_created_at", description="Sort field"),
    sort_order: str = Query("desc", description="Sort order (asc/desc)"),
    db: Session = Depends(get_marketing_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get paginated list of leads with filtering and search
    """
    try:
        # Build query
        query = db.query(CRMEnhancement)

        # Apply filters
        if status:
            query = query.filter(CRMEnhancement.status == status)

        if vob_verified is not None:
            query = query.filter(CRMEnhancement.vob_verified == vob_verified)

        if admitted is not None:
            query = query.filter(CRMEnhancement.admitted == admitted)

        if lead_source:
            query = query.filter(CRMEnhancement.lead_source == lead_source)

        if campaign_id:
            query = query.filter(CRMEnhancement.campaign_id == campaign_id)

        if search:
            search_filter = or_(
                CRMEnhancement.lead_id.ilike(f"%{search}%"),
                CRMEnhancement.gclid.ilike(f"%{search}%")
            )
            query = query.filter(search_filter)

        if date_from:
            query = query.filter(CRMEnhancement.lead_created_at >= date_from)

        if date_to:
            query = query.filter(CRMEnhancement.lead_created_at <= date_to)

        # Get total count
        total = query.count()

        # Apply sorting
        if sort_order.lower() == "desc":
            query = query.order_by(getattr(CRMEnhancement, sort_by).desc())
        else:
            query = query.order_by(getattr(CRMEnhancement, sort_by).asc())

        # Apply pagination
        offset = (page - 1) * page_size
        leads = query.offset(offset).limit(page_size).all()

        # Calculate total pages
        total_pages = (total + page_size - 1) // page_size

        return LeadsListResponse(
            leads=[LeadListItem.model_validate(lead) for lead in leads],
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages
        )

    except Exception as e:
        logger.error(f"Error fetching leads: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error fetching leads: {str(e)}")


@router.get("/leads/{lead_id}", response_model=LeadDetail)
async def get_lead_by_id(
    lead_id: int = Path(..., description="Lead database ID"),
    db: Session = Depends(get_marketing_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get detailed information for a specific lead
    """
    try:
        lead = db.query(CRMEnhancement).filter(CRMEnhancement.id == lead_id).first()

        if not lead:
            raise HTTPException(status_code=404, detail="Lead not found")

        return LeadDetail.model_validate(lead)

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching lead {lead_id}: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error fetching lead: {str(e)}")


@router.patch("/leads/{lead_id}/status")
async def update_lead_status(
    lead_id: int = Path(..., description="Lead database ID"),
    update_data: LeadUpdateRequest = None,
    db: Session = Depends(get_marketing_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Update lead status and related fields
    """
    try:
        lead = db.query(CRMEnhancement).filter(CRMEnhancement.id == lead_id).first()

        if not lead:
            raise HTTPException(status_code=404, detail="Lead not found")

        # Update fields if provided
        if update_data.status is not None:
            lead.status = update_data.status
        if update_data.vob_verified is not None:
            lead.vob_verified = update_data.vob_verified
        if update_data.admitted is not None:
            lead.admitted = update_data.admitted
        if update_data.vob_status is not None:
            lead.vob_status = update_data.vob_status
        if update_data.rate is not None:
            lead.rate = update_data.rate
        if update_data.notes is not None:
            lead.notes = update_data.notes

        db.commit()
        db.refresh(lead)

        return LeadDetail.model_validate(lead)

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error updating lead {lead_id}: {str(e)}")
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error updating lead: {str(e)}")


@router.get("/leads/{lead_id}/calls", response_model=List[CallDetail])
async def get_lead_calls(
    lead_id: int = Path(..., description="Lead database ID"),
    db: Session = Depends(get_marketing_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get all calls associated with a lead (matched by GCLID)
    Returns full call details including transcript, keyword, and landing page
    """
    try:
        # First get the lead to find its GCLID
        lead = db.query(CRMEnhancement).filter(CRMEnhancement.id == lead_id).first()

        if not lead:
            raise HTTPException(status_code=404, detail="Lead not found")

        if not lead.gclid:
            return []

        # Find all calls with matching GCLID
        calls = db.query(CallLevelData).filter(
            CallLevelData.gclid == lead.gclid
        ).order_by(CallLevelData.call_datetime.desc()).all()

        return [CallDetail.model_validate(call) for call in calls]

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching calls for lead {lead_id}: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error fetching calls: {str(e)}")


@router.get("/calls", response_model=List[CallListItem])
async def get_calls(
    call_outcome: Optional[str] = Query(None, description="Filter by call outcome"),
    date_from: Optional[datetime] = Query(None, description="Filter from date"),
    date_to: Optional[datetime] = Query(None, description="Filter to date"),
    campaign_id: Optional[int] = Query(None, description="Filter by campaign ID"),
    limit: int = Query(100, ge=1, le=500, description="Max results"),
    db: Session = Depends(get_marketing_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get list of calls with filtering
    """
    try:
        query = db.query(CallLevelData)

        if call_outcome:
            query = query.filter(CallLevelData.call_outcome == call_outcome)

        if date_from:
            query = query.filter(CallLevelData.call_datetime >= date_from)

        if date_to:
            query = query.filter(CallLevelData.call_datetime <= date_to)

        if campaign_id:
            query = query.filter(CallLevelData.campaign_id == campaign_id)

        calls = query.order_by(CallLevelData.call_datetime.desc()).limit(limit).all()

        return [CallListItem.model_validate(call) for call in calls]

    except Exception as e:
        logger.error(f"Error fetching calls: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error fetching calls: {str(e)}")


@router.get("/calls/{call_id}", response_model=CallDetail)
async def get_call_by_id(
    call_id: int = Path(..., description="Call ID"),
    db: Session = Depends(get_marketing_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get detailed information for a specific call including transcript
    """
    try:
        call = db.query(CallLevelData).filter(CallLevelData.call_id == call_id).first()

        if not call:
            raise HTTPException(status_code=404, detail="Call not found")

        return CallDetail.model_validate(call)

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching call {call_id}: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error fetching call: {str(e)}")


@router.get("/analytics/overview", response_model=CRMAnalytics)
async def get_crm_analytics(
    date_from: Optional[datetime] = Query(None, description="Filter from date"),
    date_to: Optional[datetime] = Query(None, description="Filter to date"),
    db: Session = Depends(get_marketing_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get CRM overview analytics
    """
    try:
        # Build base query
        query = db.query(CRMEnhancement)

        if date_from:
            query = query.filter(CRMEnhancement.lead_created_at >= date_from)
        if date_to:
            query = query.filter(CRMEnhancement.lead_created_at <= date_to)

        # Total leads
        total_leads = query.count()

        # VOB verified count
        vob_verified_count = query.filter(CRMEnhancement.vob_verified == True).count()

        # Admitted count
        admitted_count = query.filter(CRMEnhancement.admitted == True).count()

        # Calculate rates (as decimals 0.0-1.0, not percentages)
        vob_rate = (vob_verified_count / total_leads) if total_leads > 0 else 0
        admission_rate = (admitted_count / total_leads) if total_leads > 0 else 0
        conversion_rate = admission_rate  # Same as admission rate for now

        # Leads by status
        status_counts = db.query(
            CRMEnhancement.status,
            func.count(CRMEnhancement.id)
        ).filter(
            and_(
                CRMEnhancement.lead_created_at >= date_from if date_from else True,
                CRMEnhancement.lead_created_at <= date_to if date_to else True
            )
        ).group_by(CRMEnhancement.status).all()

        leads_by_status = {status: count for status, count in status_counts if status}

        # Leads by source
        source_counts = db.query(
            CRMEnhancement.lead_source,
            func.count(CRMEnhancement.id)
        ).filter(
            and_(
                CRMEnhancement.lead_created_at >= date_from if date_from else True,
                CRMEnhancement.lead_created_at <= date_to if date_to else True
            )
        ).group_by(CRMEnhancement.lead_source).all()

        leads_by_source = {source: count for source, count in source_counts if source}

        # Recent activity (last 7 days)
        seven_days_ago = datetime.now() - timedelta(days=7)
        recent_activity_count = db.query(CRMEnhancement).filter(
            CRMEnhancement.lead_created_at >= seven_days_ago
        ).count()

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
    db: Session = Depends(get_marketing_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get conversion funnel data
    """
    try:
        query = db.query(CRMEnhancement)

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
    db: Session = Depends(get_marketing_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get all campaign performance metrics from campaign_performance table
    """
    try:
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
    db: Session = Depends(get_marketing_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get list of unique lead statuses for filtering
    """
    try:
        statuses = db.query(distinct(CRMEnhancement.status)).filter(
            CRMEnhancement.status.isnot(None)
        ).all()

        return [status[0] for status in statuses if status[0]]

    except Exception as e:
        logger.error(f"Error fetching statuses: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error fetching statuses: {str(e)}")


@router.get("/filters/sources", response_model=List[str])
async def get_lead_sources(
    db: Session = Depends(get_marketing_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get list of unique lead sources for filtering
    """
    try:
        sources = db.query(distinct(CRMEnhancement.lead_source)).filter(
            CRMEnhancement.lead_source.isnot(None)
        ).all()

        return [source[0] for source in sources if source[0]]

    except Exception as e:
        logger.error(f"Error fetching sources: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error fetching sources: {str(e)}")


@router.get("/filters/call-outcomes", response_model=List[str])
async def get_call_outcomes(
    db: Session = Depends(get_marketing_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get list of unique call outcomes for filtering
    """
    try:
        outcomes = db.query(distinct(CallLevelData.call_outcome)).filter(
            CallLevelData.call_outcome.isnot(None)
        ).all()

        return [outcome[0] for outcome in outcomes if outcome[0]]

    except Exception as e:
        logger.error(f"Error fetching call outcomes: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error fetching call outcomes: {str(e)}")


@router.get("/analytics/call-analytics", response_model=CallAnalytics)
async def get_call_analytics(
    date_from: Optional[datetime] = Query(None, description="Filter from date"),
    date_to: Optional[datetime] = Query(None, description="Filter to date"),
    db: Session = Depends(get_marketing_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get comprehensive call analytics including:
    - Average call duration by campaign
    - Call answer rate by hour of day
    - Correlation between call duration and admission rate
    """
    try:
        # Base query with date filters
        base_query = db.query(CallLevelData)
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
    db: Session = Depends(get_marketing_db),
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

        # Base query with date filters
        base_query = db.query(CallLevelData)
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
        total_states = db.query(func.count(distinct(CallLevelData.state))).filter(CallLevelData.state.isnot(None)).scalar() or 0
        total_cities = db.query(func.count(distinct(CallLevelData.city))).filter(CallLevelData.city.isnot(None)).scalar() or 0

        return GeographicAnalytics(
            states=states,
            top_cities=top_cities,
            total_states=total_states,
            total_cities=total_cities
        )

    except Exception as e:
        logger.error(f"Error fetching geographic analytics: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error fetching geographic analytics: {str(e)}")
