import uuid
from datetime import datetime, timedelta
from typing import List, Optional, Dict, Any
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, Query, Path
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy import func, distinct, Integer, or_, and_, case
from sqlalchemy.orm import Session

from app.core.security import get_api_key, get_current_user, get_current_organization, OrganizationContext
from app.db.session import get_marketing_db, get_app_db, set_rls_context
from app.models.sqlalchemy_models import (
    User,
    Organization,
    OrganizationMember,
    CRMEnhancement,
    CallLevelData,
    CampaignPerformance,
    PowerDialerLead,
    # B.E.N. models for eligibility integration
    BenPatient,
    BenInsurancePolicy,
    BenEligibilityCheck,
)
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

router = APIRouter(prefix="/crm", tags=["CRM"])
security = HTTPBearer(auto_error=False)


# Helper function to get user from JWT or allow API key
async def get_user_or_api_key(
    org: OrganizationContext = Depends(get_current_organization),
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
    app_db: Session = Depends(get_app_db)
) -> Optional[User]:
    """
    Accept either JWT token (for user auth) or API key (legacy).
    Returns User object if JWT is valid, None if API key is used.
    """
    set_rls_context(app_db, org.organization_id, org.is_platform_superadmin)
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
    # New fields (Feature 1.7)
    contact_name: Optional[str] = None
    contact_phone: Optional[str] = None
    lead_score: Optional[int] = 0
    assigned_to_user_id: Optional[int] = None
    next_follow_up_at: Optional[datetime] = None
    is_manual_entry: Optional[bool] = False
    # Salesforce-like fields
    lead_status_flag: Optional[str] = 'none'  # none, red, yellow, green
    disposition: Optional[str] = None
    facility_name: Optional[str] = None
    is_hotlist: Optional[bool] = False
    last_activity_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class LeadDetail(BaseModel):
    """Detailed lead information - Full Salesforce Parity"""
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
    updated_at: Optional[datetime] = None
    notes: Optional[str]
    # Contact Information (Feature 1.7)
    contact_name: Optional[str] = None
    contact_phone: Optional[str] = None
    contact_email: Optional[str] = None
    contact_address: Optional[str] = None
    contact_city: Optional[str] = None
    contact_state: Optional[str] = None
    contact_zip: Optional[str] = None
    # Assignment & Follow-up (Feature 1.7)
    assigned_to_user_id: Optional[int] = None
    next_follow_up_at: Optional[datetime] = None
    follow_up_notes: Optional[str] = None
    # Custom Fields (Feature 1.7)
    custom_fields: Optional[Dict[str, Any]] = None
    # Manual Entry (Feature 1.1)
    is_manual_entry: Optional[bool] = False
    created_by_user_id: Optional[int] = None
    # Soft Delete (Feature 1.3)
    is_deleted: Optional[bool] = False
    deleted_at: Optional[datetime] = None
    # Lead Scoring (Feature 1.5)
    lead_score: Optional[int] = 0
    score_breakdown: Optional[Dict[str, Any]] = None
    # Salesforce-like Fields
    closer_user_id: Optional[int] = None
    lead_owner_user_id: Optional[int] = None
    call_note: Optional[str] = None
    chat_id: Optional[str] = None
    last_activity_at: Optional[datetime] = None
    lead_status_flag: Optional[str] = 'none'  # none, red, yellow, green
    disposition: Optional[str] = None
    facility_id: Optional[int] = None
    facility_name: Optional[str] = None
    referred_by: Optional[str] = None
    referral_source: Optional[str] = None
    hotlist_note: Optional[str] = None
    is_hotlist: Optional[bool] = False
    alumni_followup_stage: Optional[str] = None
    is_form: Optional[bool] = False
    form_name: Optional[str] = None
    email_opt_in: Optional[bool] = False

    # =========================================================================
    # PHASE 2: Full Salesforce Parity Fields
    # =========================================================================

    # Patient Information (Extended)
    caller_is_patient: Optional[bool] = False
    patient_gender: Optional[str] = None
    patient_dob: Optional[str] = None  # Date as string for JSON serialization
    patient_age: Optional[int] = None
    patient_email_opt_in: Optional[bool] = False
    patient_name: Optional[str] = None

    # Emergency Contacts
    ec1_name: Optional[str] = None
    ec1_phone: Optional[str] = None
    ec1_email: Optional[str] = None
    ec1_relationship: Optional[str] = None
    ec2_name: Optional[str] = None
    ec2_phone: Optional[str] = None
    ec2_email: Optional[str] = None
    ec2_relationship: Optional[str] = None

    # Insurance Information
    verify_tx_link: Optional[str] = None
    insurance_name: Optional[str] = None
    insurance_picklist: Optional[str] = None
    policy_number: Optional[str] = None
    group_id: Optional[str] = None
    primary_subscriber: Optional[str] = None
    subscriber_dob: Optional[str] = None
    subscriber_employer: Optional[str] = None

    # VOB Per Facility
    live_vob_maple_moon: Optional[bool] = False
    live_vob_momentous: Optional[bool] = False
    live_vob_quest2recovery: Optional[bool] = False
    live_vob_spark_to_recovery: Optional[bool] = False
    live_vob_simonds: Optional[bool] = False
    live_vob_quest_bh: Optional[bool] = False
    live_vob_forward_recovery: Optional[bool] = False
    live_vob_new_beginnings: Optional[bool] = False
    live_vob_bright_mission: Optional[bool] = False
    live_vob_golden_road: Optional[bool] = False
    live_vob_nectar: Optional[bool] = False
    live_vob_pathways: Optional[bool] = False
    live_vob_wellness_haven: Optional[bool] = False
    live_vob_flagler: Optional[bool] = False
    live_vob_prism: Optional[bool] = False
    assessment_status: Optional[str] = None

    # Financials
    deductible: Optional[float] = None
    deductible_met: Optional[float] = None
    deductible_remaining: Optional[float] = None
    coinsurance_percent: Optional[float] = None
    copay: Optional[float] = None
    out_of_pocket_max: Optional[float] = None
    oop_met: Optional[float] = None
    oop_remaining: Optional[float] = None
    funds_collected: Optional[float] = None
    financial_notes: Optional[str] = None

    # Travel Information
    travel_type: Optional[str] = None
    airport_location: Optional[str] = None
    departure_datetime: Optional[datetime] = None
    arrival_datetime: Optional[datetime] = None
    airline_flight: Optional[str] = None
    flight_route: Optional[str] = None
    appearance_description: Optional[str] = None
    travel_notes: Optional[str] = None
    flight_cost: Optional[float] = None
    airline_name: Optional[str] = None
    flight_number: Optional[str] = None
    flight_confirmation: Optional[str] = None
    arrival_city_state: Optional[str] = None
    departure_city_state: Optional[str] = None

    # Admit Alert
    first_name_last_initial: Optional[str] = None
    projected_admit_datetime: Optional[datetime] = None
    projected_discharge_plan: Optional[str] = None
    discussed_treatment_plan: Optional[str] = None
    how_pt_remaining_insured: Optional[str] = None
    needs_fmla_cobra: Optional[str] = None
    special_notes: Optional[str] = None

    # Clinical Info
    substance_usage: Optional[str] = None
    prior_treatment: Optional[str] = None
    medical_issues: Optional[str] = None
    psych_issues: Optional[str] = None
    current_medications: Optional[str] = None
    current_legal_issues: Optional[str] = None

    # Admit Alert Per Facility
    admit_alert_maple_moon: Optional[bool] = False
    admit_alert_momentous: Optional[bool] = False
    admit_alert_quest2recovery: Optional[bool] = False
    admit_alert_spark_to_recovery: Optional[bool] = False
    admit_alert_simonds: Optional[bool] = False
    admit_alert_quest_bh: Optional[bool] = False
    admit_alert_forward_recovery: Optional[bool] = False
    admit_alert_new_beginnings: Optional[bool] = False
    admit_alert_nectar: Optional[bool] = False
    admit_alert_pathways: Optional[bool] = False
    admit_alert_wellness_haven: Optional[bool] = False
    admit_alert_flagler: Optional[bool] = False
    admit_alert_prism: Optional[bool] = False
    admit_alert_golden_road: Optional[bool] = False
    admit_alert_west_hollywood: Optional[bool] = False
    admit_alert_mindfree: Optional[bool] = False
    admit_alert_bright_mission: Optional[bool] = False

    # Business Development
    reason_for_refer_out: Optional[str] = None
    referred_to: Optional[str] = None
    facility_buckets: Optional[str] = None
    did_pt_admit: Optional[bool] = None

    # Marketing Data / UTM Tracking
    marketing_phone: Optional[str] = None
    conversion_time: Optional[datetime] = None
    utm_source: Optional[str] = None
    utm_medium: Optional[str] = None
    utm_campaign: Optional[str] = None
    campid: Optional[str] = None
    adgid: Optional[str] = None
    utm_term: Optional[str] = None
    utm_content: Optional[str] = None

    # Click IDs
    gbraid: Optional[str] = None
    wbraid: Optional[str] = None
    facebook_lead_id: Optional[str] = None
    facebook_click_id: Optional[str] = None

    # Call Tracking
    missed_call: Optional[bool] = False
    last_missed_call_datetime: Optional[datetime] = None
    landing_url_ctm: Optional[str] = None
    meta_chat_url: Optional[str] = None

    # Additional Information
    ctm_call_id: Optional[str] = None

    # System Information
    company: Optional[str] = None
    lead_record_type: Optional[str] = None
    ad_campaign_name: Optional[str] = None
    ad_group_assignment: Optional[str] = None
    last_modified_by_user_id: Optional[int] = None
    last_modified_at: Optional[datetime] = None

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
    """Request to update lead fields - Full Salesforce Parity"""
    # Original fields
    status: Optional[str] = None
    vob_verified: Optional[bool] = None
    admitted: Optional[bool] = None
    vob_status: Optional[str] = None
    rate: Optional[float] = None
    notes: Optional[str] = None
    # Contact Information (Feature 1.7)
    contact_name: Optional[str] = None
    contact_phone: Optional[str] = None
    contact_email: Optional[str] = None
    contact_address: Optional[str] = None
    contact_city: Optional[str] = None
    contact_state: Optional[str] = None
    contact_zip: Optional[str] = None
    # Assignment & Follow-up (Feature 1.7)
    assigned_to_user_id: Optional[int] = None
    next_follow_up_at: Optional[datetime] = None
    follow_up_notes: Optional[str] = None
    # Custom Fields (Feature 1.7)
    custom_fields: Optional[Dict[str, Any]] = None
    # Salesforce-like Fields
    closer_user_id: Optional[int] = None
    lead_owner_user_id: Optional[int] = None
    call_note: Optional[str] = None
    chat_id: Optional[str] = None
    lead_status_flag: Optional[str] = None
    disposition: Optional[str] = None
    facility_id: Optional[int] = None
    facility_name: Optional[str] = None
    referred_by: Optional[str] = None
    referral_source: Optional[str] = None
    hotlist_note: Optional[str] = None
    is_hotlist: Optional[bool] = None
    alumni_followup_stage: Optional[str] = None
    is_form: Optional[bool] = None
    form_name: Optional[str] = None
    email_opt_in: Optional[bool] = None

    # =========================================================================
    # PHASE 2: Full Salesforce Parity Fields
    # =========================================================================

    # Patient Information (Extended)
    caller_is_patient: Optional[bool] = None
    patient_gender: Optional[str] = None
    patient_dob: Optional[str] = None
    patient_age: Optional[int] = None
    patient_email_opt_in: Optional[bool] = None
    patient_name: Optional[str] = None

    # Emergency Contacts
    ec1_name: Optional[str] = None
    ec1_phone: Optional[str] = None
    ec1_email: Optional[str] = None
    ec1_relationship: Optional[str] = None
    ec2_name: Optional[str] = None
    ec2_phone: Optional[str] = None
    ec2_email: Optional[str] = None
    ec2_relationship: Optional[str] = None

    # Insurance Information
    verify_tx_link: Optional[str] = None
    insurance_name: Optional[str] = None
    insurance_picklist: Optional[str] = None
    policy_number: Optional[str] = None
    group_id: Optional[str] = None
    primary_subscriber: Optional[str] = None
    subscriber_dob: Optional[str] = None
    subscriber_employer: Optional[str] = None

    # VOB Per Facility
    live_vob_maple_moon: Optional[bool] = None
    live_vob_momentous: Optional[bool] = None
    live_vob_quest2recovery: Optional[bool] = None
    live_vob_spark_to_recovery: Optional[bool] = None
    live_vob_simonds: Optional[bool] = None
    live_vob_quest_bh: Optional[bool] = None
    live_vob_forward_recovery: Optional[bool] = None
    live_vob_new_beginnings: Optional[bool] = None
    live_vob_bright_mission: Optional[bool] = None
    live_vob_golden_road: Optional[bool] = None
    live_vob_nectar: Optional[bool] = None
    live_vob_pathways: Optional[bool] = None
    live_vob_wellness_haven: Optional[bool] = None
    live_vob_flagler: Optional[bool] = None
    live_vob_prism: Optional[bool] = None
    assessment_status: Optional[str] = None

    # Financials
    deductible: Optional[float] = None
    deductible_met: Optional[float] = None
    deductible_remaining: Optional[float] = None
    coinsurance_percent: Optional[float] = None
    copay: Optional[float] = None
    out_of_pocket_max: Optional[float] = None
    oop_met: Optional[float] = None
    oop_remaining: Optional[float] = None
    funds_collected: Optional[float] = None
    financial_notes: Optional[str] = None

    # Travel Information
    travel_type: Optional[str] = None
    airport_location: Optional[str] = None
    departure_datetime: Optional[datetime] = None
    arrival_datetime: Optional[datetime] = None
    airline_flight: Optional[str] = None
    flight_route: Optional[str] = None
    appearance_description: Optional[str] = None
    travel_notes: Optional[str] = None
    flight_cost: Optional[float] = None
    airline_name: Optional[str] = None
    flight_number: Optional[str] = None
    flight_confirmation: Optional[str] = None
    arrival_city_state: Optional[str] = None
    departure_city_state: Optional[str] = None

    # Admit Alert
    first_name_last_initial: Optional[str] = None
    projected_admit_datetime: Optional[datetime] = None
    projected_discharge_plan: Optional[str] = None
    discussed_treatment_plan: Optional[str] = None
    how_pt_remaining_insured: Optional[str] = None
    needs_fmla_cobra: Optional[str] = None
    special_notes: Optional[str] = None

    # Clinical Info
    substance_usage: Optional[str] = None
    prior_treatment: Optional[str] = None
    medical_issues: Optional[str] = None
    psych_issues: Optional[str] = None
    current_medications: Optional[str] = None
    current_legal_issues: Optional[str] = None

    # Admit Alert Per Facility
    admit_alert_maple_moon: Optional[bool] = None
    admit_alert_momentous: Optional[bool] = None
    admit_alert_quest2recovery: Optional[bool] = None
    admit_alert_spark_to_recovery: Optional[bool] = None
    admit_alert_simonds: Optional[bool] = None
    admit_alert_quest_bh: Optional[bool] = None
    admit_alert_forward_recovery: Optional[bool] = None
    admit_alert_new_beginnings: Optional[bool] = None
    admit_alert_nectar: Optional[bool] = None
    admit_alert_pathways: Optional[bool] = None
    admit_alert_wellness_haven: Optional[bool] = None
    admit_alert_flagler: Optional[bool] = None
    admit_alert_prism: Optional[bool] = None
    admit_alert_golden_road: Optional[bool] = None
    admit_alert_west_hollywood: Optional[bool] = None
    admit_alert_mindfree: Optional[bool] = None
    admit_alert_bright_mission: Optional[bool] = None

    # Business Development
    reason_for_refer_out: Optional[str] = None
    referred_to: Optional[str] = None
    facility_buckets: Optional[str] = None
    did_pt_admit: Optional[bool] = None

    # Marketing Data / UTM Tracking
    marketing_phone: Optional[str] = None
    conversion_time: Optional[datetime] = None
    utm_source: Optional[str] = None
    utm_medium: Optional[str] = None
    utm_campaign: Optional[str] = None
    campid: Optional[str] = None
    adgid: Optional[str] = None
    utm_term: Optional[str] = None
    utm_content: Optional[str] = None

    # Click IDs
    gbraid: Optional[str] = None
    wbraid: Optional[str] = None
    facebook_lead_id: Optional[str] = None
    facebook_click_id: Optional[str] = None

    # Call Tracking
    missed_call: Optional[bool] = None
    last_missed_call_datetime: Optional[datetime] = None
    landing_url_ctm: Optional[str] = None
    meta_chat_url: Optional[str] = None

    # Additional Information
    ctm_call_id: Optional[str] = None

    # System Information
    company: Optional[str] = None
    lead_record_type: Optional[str] = None
    ad_campaign_name: Optional[str] = None
    ad_group_assignment: Optional[str] = None


class LeadCreateRequest(BaseModel):
    """Request to create a new lead manually (Feature 1.1)"""
    lead_source: str = Field(..., description="Source of the lead (e.g., 'manual', 'referral')")
    campaign_id: Optional[int] = None
    campaign_name: Optional[str] = None
    status: Optional[str] = Field(default="new", description="Initial lead status")
    # Contact Information
    contact_name: Optional[str] = None
    contact_phone: Optional[str] = None
    contact_email: Optional[str] = None
    contact_address: Optional[str] = None
    contact_city: Optional[str] = None
    contact_state: Optional[str] = None
    contact_zip: Optional[str] = None
    notes: Optional[str] = None
    # Salesforce-like Fields
    closer_user_id: Optional[int] = None  # Closer assignment
    lead_owner_user_id: Optional[int] = None  # Lead owner
    call_note: Optional[str] = None  # Call notes
    chat_id: Optional[str] = None  # Chat ID
    lead_status_flag: Optional[str] = 'none'  # Visual flag: none, red, yellow, green
    disposition: Optional[str] = None  # Call disposition
    facility_id: Optional[int] = None  # Facility ID
    facility_name: Optional[str] = None  # Facility name
    referred_by: Optional[str] = None  # Referred by person/entity
    referral_source: Optional[str] = None  # Referral source category
    hotlist_note: Optional[str] = None  # Hotlist/priority notes
    is_hotlist: Optional[bool] = False  # Is priority lead
    alumni_followup_stage: Optional[str] = None  # Alumni F/U stage
    is_form: Optional[bool] = False  # From form submission
    form_name: Optional[str] = None  # Form name
    email_opt_in: Optional[bool] = False  # Email opt-in consent


class BulkUpdateRequest(BaseModel):
    """Request to bulk update multiple leads (Feature 1.2)"""
    lead_ids: List[int] = Field(..., max_length=100, description="List of lead IDs to update (max 100)")
    updates: Dict[str, Any] = Field(..., description="Fields to update")


class BulkUpdateResponse(BaseModel):
    """Response from bulk update operation (Feature 1.2)"""
    updated_count: int
    failed_ids: List[int]
    errors: List[str]


class BulkDeleteRequest(BaseModel):
    """Request to bulk delete multiple leads (Feature 1.3)"""
    lead_ids: List[int] = Field(..., max_length=100, description="List of lead IDs to delete (max 100)")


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
    search: Optional[str] = Query(None, description="Search by lead ID, GCLID, or contact info"),
    date_from: Optional[datetime] = Query(None, description="Filter from date"),
    date_to: Optional[datetime] = Query(None, description="Filter to date"),
    assigned_to: Optional[int] = Query(None, description="Filter by assigned user ID"),
    include_deleted: bool = Query(False, description="Include soft-deleted leads"),
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(50, ge=1, le=500, description="Items per page"),
    sort_by: str = Query("lead_created_at", description="Sort field"),
    sort_order: str = Query("desc", description="Sort order (asc/desc)"),
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get paginated list of leads with filtering and search.
    By default, soft-deleted leads are excluded.
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    try:
        # Build query
        query = db.query(CRMEnhancement)

        # Filter out soft-deleted leads by default (Feature 1.3)
        if not include_deleted:
            query = query.filter(
                or_(CRMEnhancement.is_deleted == False, CRMEnhancement.is_deleted.is_(None))
            )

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

        # Filter by assigned user (Feature 1.7)
        if assigned_to:
            query = query.filter(CRMEnhancement.assigned_to_user_id == assigned_to)

        if search:
            # Enhanced search includes contact info (Feature 1.7)
            search_filter = or_(
                CRMEnhancement.lead_id.ilike(f"%{search}%"),
                CRMEnhancement.gclid.ilike(f"%{search}%"),
                CRMEnhancement.contact_name.ilike(f"%{search}%"),
                CRMEnhancement.contact_phone.ilike(f"%{search}%"),
                CRMEnhancement.contact_email.ilike(f"%{search}%")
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
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get detailed information for a specific lead.

    Handles legacy column mapping (name -> contact_name, phone -> contact_phone)
    and enriches from power_dialer_leads if needed.
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    try:
        lead = db.query(CRMEnhancement).filter(CRMEnhancement.id == lead_id).first()

        if not lead:
            raise HTTPException(status_code=404, detail="Lead not found")

        # Convert to dict for potential enrichment
        lead_data = LeadDetail.model_validate(lead).model_dump()

        # Map legacy columns to new columns if new columns are empty
        # The database has both 'name'/'phone' (legacy) and 'contact_name'/'contact_phone' (new)
        if hasattr(lead, 'name') and lead.name and not lead_data.get('contact_name'):
            lead_data['contact_name'] = lead.name
            lead_data['patient_name'] = lead.name
            logger.info(f"Lead {lead_id}: Using legacy 'name' column: {lead.name}")

        if hasattr(lead, 'phone') and lead.phone and not lead_data.get('contact_phone'):
            lead_data['contact_phone'] = lead.phone
            logger.info(f"Lead {lead_id}: Using legacy 'phone' column: {lead.phone}")

        # If still no contact info, try to enrich from power_dialer_leads
        if not lead_data.get('contact_name') and not lead_data.get('patient_name'):
            power_dialer_lead = None

            # Try to find matching power_dialer_lead by facebook_lead_id -> meta_lead_id
            if lead.facebook_lead_id:
                power_dialer_lead = db.query(PowerDialerLead).filter(
                    PowerDialerLead.meta_lead_id == lead.facebook_lead_id
                ).first()

            # If no match, try by phone number
            phone_to_check = lead_data.get('contact_phone') or (lead.phone if hasattr(lead, 'phone') else None)
            if not power_dialer_lead and phone_to_check:
                clean_phone = ''.join(filter(str.isdigit, phone_to_check or ''))
                if len(clean_phone) >= 10:
                    power_dialer_lead = db.query(PowerDialerLead).filter(
                        PowerDialerLead.phone_number.contains(clean_phone[-10:])
                    ).first()

            # Enrich data from power_dialer_lead if found
            if power_dialer_lead:
                logger.info(f"Enriching lead {lead_id} from power_dialer_lead {power_dialer_lead.id}")

                if power_dialer_lead.full_name and not lead_data.get('contact_name'):
                    lead_data['contact_name'] = power_dialer_lead.full_name
                    lead_data['patient_name'] = power_dialer_lead.full_name

                if power_dialer_lead.phone_number and not lead_data.get('contact_phone'):
                    lead_data['contact_phone'] = power_dialer_lead.phone_number

                if power_dialer_lead.state and not lead_data.get('contact_state'):
                    lead_data['contact_state'] = power_dialer_lead.state

                if power_dialer_lead.facility_name and not lead_data.get('facility_name'):
                    lead_data['facility_name'] = power_dialer_lead.facility_name

        return LeadDetail(**lead_data)

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching lead {lead_id}: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error fetching lead: {str(e)}")


@router.post("/leads", response_model=LeadDetail)
async def create_lead(
    lead_data: LeadCreateRequest,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    app_db: Session = Depends(get_app_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Create a new lead manually (Feature 1.1).
    This allows users to add leads that weren't captured through Google Ads.
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    try:
        # Generate a unique lead_id for manual entries
        lead_id = f"MANUAL-{uuid.uuid4().hex[:12].upper()}"

        # Create the new lead
        new_lead = CRMEnhancement(
            lead_id=lead_id,
            lead_source=lead_data.lead_source,
            campaign_id=lead_data.campaign_id,
            campaign_name=lead_data.campaign_name,
            status=lead_data.status or "new",
            contact_name=lead_data.contact_name,
            contact_phone=lead_data.contact_phone,
            contact_email=lead_data.contact_email,
            contact_address=lead_data.contact_address,
            contact_city=lead_data.contact_city,
            contact_state=lead_data.contact_state,
            contact_zip=lead_data.contact_zip,
            notes=lead_data.notes,
            is_manual_entry=True,
            created_by_user_id=user.id if user else None,
            lead_created_at=datetime.now(),
            created_at=datetime.now(),
            updated_at=datetime.now(),
            is_deleted=False,
            lead_score=0,
            # Salesforce-like fields
            closer_user_id=lead_data.closer_user_id,
            lead_owner_user_id=lead_data.lead_owner_user_id or (user.id if user else None),
            call_note=lead_data.call_note,
            chat_id=lead_data.chat_id,
            lead_status_flag=lead_data.lead_status_flag or 'none',
            disposition=lead_data.disposition,
            facility_id=lead_data.facility_id,
            facility_name=lead_data.facility_name,
            referred_by=lead_data.referred_by,
            referral_source=lead_data.referral_source,
            hotlist_note=lead_data.hotlist_note,
            is_hotlist=lead_data.is_hotlist or False,
            alumni_followup_stage=lead_data.alumni_followup_stage,
            is_form=lead_data.is_form or False,
            form_name=lead_data.form_name,
            email_opt_in=lead_data.email_opt_in or False,
            last_activity_at=datetime.now(),
        )

        db.add(new_lead)
        db.commit()
        db.refresh(new_lead)

        logger.info(f"Created manual lead {new_lead.id} by user {user.id if user else 'API'}")

        return LeadDetail.model_validate(new_lead)

    except Exception as e:
        logger.error(f"Error creating lead: {str(e)}")
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error creating lead: {str(e)}")


@router.post("/leads/bulk-update", response_model=BulkUpdateResponse)
async def bulk_update_leads(
    bulk_data: BulkUpdateRequest,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Bulk update multiple leads at once (Feature 1.2).
    Maximum 100 leads per request.
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    try:
        if len(bulk_data.lead_ids) > 100:
            raise HTTPException(status_code=400, detail="Maximum 100 leads per bulk update")

        if len(bulk_data.lead_ids) == 0:
            raise HTTPException(status_code=400, detail="No lead IDs provided")

        updated_count = 0
        failed_ids = []
        errors = []

        # Process each lead
        for lead_id in bulk_data.lead_ids:
            try:
                lead = db.query(CRMEnhancement).filter(
                    CRMEnhancement.id == lead_id,
                    or_(CRMEnhancement.is_deleted == False, CRMEnhancement.is_deleted.is_(None))
                ).first()

                if not lead:
                    failed_ids.append(lead_id)
                    errors.append(f"Lead {lead_id} not found or deleted")
                    continue

                # Apply updates
                updates = bulk_data.updates
                if "status" in updates and updates["status"] is not None:
                    lead.status = updates["status"]
                if "vob_verified" in updates and updates["vob_verified"] is not None:
                    lead.vob_verified = updates["vob_verified"]
                if "admitted" in updates and updates["admitted"] is not None:
                    lead.admitted = updates["admitted"]
                if "rate" in updates and updates["rate"] is not None:
                    lead.rate = updates["rate"]
                if "assigned_to_user_id" in updates and updates["assigned_to_user_id"] is not None:
                    lead.assigned_to_user_id = updates["assigned_to_user_id"]
                if "add_note" in updates and updates["add_note"]:
                    # Append note instead of replacing
                    existing_notes = lead.notes or ""
                    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
                    lead.notes = f"{existing_notes}\n[{timestamp}] {updates['add_note']}".strip()

                lead.updated_at = datetime.now()
                updated_count += 1

            except Exception as e:
                failed_ids.append(lead_id)
                errors.append(f"Error updating lead {lead_id}: {str(e)}")

        db.commit()

        logger.info(f"Bulk updated {updated_count} leads, {len(failed_ids)} failed")

        return BulkUpdateResponse(
            updated_count=updated_count,
            failed_ids=failed_ids,
            errors=errors
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in bulk update: {str(e)}")
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error in bulk update: {str(e)}")


@router.delete("/leads/{lead_id}")
async def delete_lead(
    lead_id: int = Path(..., description="Lead database ID"),
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Soft delete a lead (Feature 1.3).
    The lead is marked as deleted but not permanently removed.
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    try:
        lead = db.query(CRMEnhancement).filter(CRMEnhancement.id == lead_id).first()

        if not lead:
            raise HTTPException(status_code=404, detail="Lead not found")

        if lead.is_deleted:
            raise HTTPException(status_code=400, detail="Lead is already deleted")

        lead.is_deleted = True
        lead.deleted_at = datetime.now()
        lead.deleted_by_user_id = user.id if user else None
        lead.updated_at = datetime.now()

        db.commit()

        logger.info(f"Soft deleted lead {lead_id} by user {user.id if user else 'API'}")

        return {"message": "Lead deleted successfully", "lead_id": lead_id}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting lead {lead_id}: {str(e)}")
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error deleting lead: {str(e)}")


@router.delete("/leads/bulk", response_model=BulkUpdateResponse)
async def bulk_delete_leads(
    bulk_data: BulkDeleteRequest,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Bulk soft delete multiple leads (Feature 1.3).
    Maximum 100 leads per request.
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    try:
        if len(bulk_data.lead_ids) > 100:
            raise HTTPException(status_code=400, detail="Maximum 100 leads per bulk delete")

        updated_count = 0
        failed_ids = []
        errors = []

        for lead_id in bulk_data.lead_ids:
            try:
                lead = db.query(CRMEnhancement).filter(
                    CRMEnhancement.id == lead_id,
                    or_(CRMEnhancement.is_deleted == False, CRMEnhancement.is_deleted.is_(None))
                ).first()

                if not lead:
                    failed_ids.append(lead_id)
                    errors.append(f"Lead {lead_id} not found or already deleted")
                    continue

                lead.is_deleted = True
                lead.deleted_at = datetime.now()
                lead.deleted_by_user_id = user.id if user else None
                lead.updated_at = datetime.now()
                updated_count += 1

            except Exception as e:
                failed_ids.append(lead_id)
                errors.append(f"Error deleting lead {lead_id}: {str(e)}")

        db.commit()

        logger.info(f"Bulk deleted {updated_count} leads, {len(failed_ids)} failed")

        return BulkUpdateResponse(
            updated_count=updated_count,
            failed_ids=failed_ids,
            errors=errors
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in bulk delete: {str(e)}")
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error in bulk delete: {str(e)}")


@router.post("/leads/{lead_id}/restore", response_model=LeadDetail)
async def restore_lead(
    lead_id: int = Path(..., description="Lead database ID"),
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Restore a soft-deleted lead (Feature 1.3).
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    try:
        lead = db.query(CRMEnhancement).filter(CRMEnhancement.id == lead_id).first()

        if not lead:
            raise HTTPException(status_code=404, detail="Lead not found")

        if not lead.is_deleted:
            raise HTTPException(status_code=400, detail="Lead is not deleted")

        lead.is_deleted = False
        lead.deleted_at = None
        lead.deleted_by_user_id = None
        lead.updated_at = datetime.now()

        db.commit()
        db.refresh(lead)

        logger.info(f"Restored lead {lead_id} by user {user.id if user else 'API'}")

        return LeadDetail.model_validate(lead)

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error restoring lead {lead_id}: {str(e)}")
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error restoring lead: {str(e)}")


@router.get("/leads/deleted", response_model=LeadsListResponse)
async def get_deleted_leads(
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(50, ge=1, le=100, description="Items per page"),
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get list of soft-deleted leads (Feature 1.3).
    Admin endpoint to view deleted leads for potential restoration.
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    try:
        query = db.query(CRMEnhancement).filter(CRMEnhancement.is_deleted == True)

        total = query.count()

        query = query.order_by(CRMEnhancement.deleted_at.desc())

        offset = (page - 1) * page_size
        leads = query.offset(offset).limit(page_size).all()

        total_pages = (total + page_size - 1) // page_size

        return LeadsListResponse(
            leads=[LeadListItem.model_validate(lead) for lead in leads],
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages
        )

    except Exception as e:
        logger.error(f"Error fetching deleted leads: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error fetching deleted leads: {str(e)}")


@router.patch("/leads/{lead_id}/status")
async def update_lead_status(
    lead_id: int = Path(..., description="Lead database ID"),
    update_data: LeadUpdateRequest = None,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Update lead status and related fields.
    Supports all editable fields including contact info, assignment, and custom fields.
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    try:
        lead = db.query(CRMEnhancement).filter(CRMEnhancement.id == lead_id).first()

        if not lead:
            raise HTTPException(status_code=404, detail="Lead not found")

        # Check if lead is soft-deleted
        if lead.is_deleted:
            raise HTTPException(status_code=400, detail="Cannot update a deleted lead")

        # Update original fields if provided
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

        # Update contact information (Feature 1.7)
        if update_data.contact_name is not None:
            lead.contact_name = update_data.contact_name
        if update_data.contact_phone is not None:
            lead.contact_phone = update_data.contact_phone
        if update_data.contact_email is not None:
            lead.contact_email = update_data.contact_email
        if update_data.contact_address is not None:
            lead.contact_address = update_data.contact_address
        if update_data.contact_city is not None:
            lead.contact_city = update_data.contact_city
        if update_data.contact_state is not None:
            lead.contact_state = update_data.contact_state
        if update_data.contact_zip is not None:
            lead.contact_zip = update_data.contact_zip

        # Update assignment & follow-up (Feature 1.7)
        if update_data.assigned_to_user_id is not None:
            lead.assigned_to_user_id = update_data.assigned_to_user_id
        if update_data.next_follow_up_at is not None:
            lead.next_follow_up_at = update_data.next_follow_up_at
        if update_data.follow_up_notes is not None:
            lead.follow_up_notes = update_data.follow_up_notes

        # Update custom fields (Feature 1.7)
        if update_data.custom_fields is not None:
            # Merge with existing custom fields instead of replacing
            existing_custom = lead.custom_fields or {}
            existing_custom.update(update_data.custom_fields)
            lead.custom_fields = existing_custom

        # Update timestamp
        lead.updated_at = datetime.now()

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
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get all calls associated with a lead (matched by GCLID)
    Returns full call details including transcript, keyword, and landing page
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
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


# =============================================================================
# B.E.N. ELIGIBILITY INTEGRATION
# =============================================================================

class BenEligibilityData(BaseModel):
    """B.E.N. eligibility data for a CRM lead"""
    has_eligibility: bool = False
    patient_id: Optional[str] = None
    patient_name: Optional[str] = None
    latest_check_id: Optional[str] = None
    latest_check_date: Optional[datetime] = None
    is_active: Optional[bool] = None
    coverage_status: Optional[str] = None
    payer_name: Optional[str] = None
    plan_name: Optional[str] = None
    plan_type: Optional[str] = None
    member_id: Optional[str] = None
    group_number: Optional[str] = None
    # Deductibles
    ind_deductible_total: Optional[float] = None
    ind_deductible_remaining: Optional[float] = None
    # Out of Pocket
    ind_oop_max: Optional[float] = None
    ind_oop_remaining: Optional[float] = None
    # Cost sharing
    copay_amount: Optional[float] = None
    coinsurance_percent: Optional[float] = None
    # Mental Health / Substance Abuse specifics
    mh_copay: Optional[float] = None
    mh_coinsurance_percent: Optional[float] = None
    mh_inpatient_days_remaining: Optional[int] = None
    sa_copay: Optional[float] = None
    sa_coinsurance_percent: Optional[float] = None
    sa_detox_days_remaining: Optional[int] = None
    residential_days_remaining: Optional[int] = None
    # Auth requirements
    prior_auth_required: Optional[bool] = None
    prior_auth_phone: Optional[str] = None
    # Additional info
    payer_contact_info: Optional[str] = None
    payer_notes: Optional[str] = None
    # Checks history count
    total_checks: int = 0


@router.get("/leads/{lead_id}/ben-eligibility", response_model=BenEligibilityData)
async def get_lead_ben_eligibility(
    lead_id: int = Path(..., description="Lead database ID"),
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get B.E.N. eligibility data for a CRM lead.

    Returns the latest eligibility check info if the lead is linked to a B.E.N. patient.
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    try:
        # Get the lead
        lead = db.query(CRMEnhancement).filter(CRMEnhancement.id == lead_id).first()

        if not lead:
            raise HTTPException(status_code=404, detail="Lead not found")

        # Check if lead has linked B.E.N. patient
        if not lead.ben_patient_id:
            # Try to find patient by matching phone number or name
            patient = None
            if lead.contact_phone:
                # Clean phone number for matching
                clean_phone = ''.join(filter(str.isdigit, lead.contact_phone or ''))
                if len(clean_phone) >= 10:
                    patient = db.query(BenPatient).filter(
                        BenPatient.phone.contains(clean_phone[-10:])
                    ).first()

            if not patient:
                return BenEligibilityData(has_eligibility=False)

            # Link the patient to the lead for future lookups
            lead.ben_patient_id = patient.id
            db.commit()
        else:
            patient = db.query(BenPatient).filter(BenPatient.id == lead.ben_patient_id).first()
            if not patient:
                return BenEligibilityData(has_eligibility=False)

        # Get latest eligibility check for this patient
        latest_check = db.query(BenEligibilityCheck).filter(
            BenEligibilityCheck.patient_id == patient.id,
            BenEligibilityCheck.status == "success"
        ).order_by(BenEligibilityCheck.response_received_at.desc()).first()

        if not latest_check:
            return BenEligibilityData(
                has_eligibility=False,
                patient_id=patient.id,
                patient_name=f"{patient.first_name} {patient.last_name}",
                total_checks=0
            )

        # Get the policy for member ID
        policy = db.query(BenInsurancePolicy).filter(
            BenInsurancePolicy.id == latest_check.policy_id
        ).first()

        # Count total checks
        total_checks = db.query(BenEligibilityCheck).filter(
            BenEligibilityCheck.patient_id == patient.id
        ).count()

        return BenEligibilityData(
            has_eligibility=True,
            patient_id=patient.id,
            patient_name=f"{patient.first_name} {patient.last_name}",
            latest_check_id=latest_check.id,
            latest_check_date=latest_check.response_received_at,
            is_active=latest_check.is_active,
            coverage_status=latest_check.coverage_status,
            payer_name=latest_check.payer_name_from_response or (policy.payer_name if policy else None),
            plan_name=latest_check.plan_name,
            plan_type=latest_check.plan_type,
            member_id=policy.member_id if policy else None,
            group_number=latest_check.group_number_from_response or (policy.group_number if policy else None),
            ind_deductible_total=float(latest_check.ind_deductible_total) if latest_check.ind_deductible_total else None,
            ind_deductible_remaining=float(latest_check.ind_deductible_remaining) if latest_check.ind_deductible_remaining else None,
            ind_oop_max=float(latest_check.ind_oop_max) if latest_check.ind_oop_max else None,
            ind_oop_remaining=float(latest_check.ind_oop_remaining) if latest_check.ind_oop_remaining else None,
            copay_amount=float(latest_check.copay_amount) if latest_check.copay_amount else None,
            coinsurance_percent=float(latest_check.coinsurance_percent) if latest_check.coinsurance_percent else None,
            mh_copay=float(latest_check.mh_copay) if latest_check.mh_copay else None,
            mh_coinsurance_percent=float(latest_check.mh_coinsurance_percent) if latest_check.mh_coinsurance_percent else None,
            mh_inpatient_days_remaining=latest_check.mh_inpatient_days_remaining,
            sa_copay=float(latest_check.sa_copay) if latest_check.sa_copay else None,
            sa_coinsurance_percent=float(latest_check.sa_coinsurance_percent) if latest_check.sa_coinsurance_percent else None,
            sa_detox_days_remaining=latest_check.sa_detox_days_remaining,
            residential_days_remaining=latest_check.residential_days_remaining,
            prior_auth_required=latest_check.prior_auth_required,
            prior_auth_phone=latest_check.prior_auth_phone,
            payer_contact_info=latest_check.payer_contact_info,
            payer_notes=latest_check.payer_notes,
            total_checks=total_checks
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching B.E.N. eligibility for lead {lead_id}: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error fetching eligibility: {str(e)}")


class RunVobCheckRequest(BaseModel):
    """Request to run VOB check from CRM lead"""
    # Patient info (pre-filled from lead, can be edited)
    first_name: str = Field(..., min_length=1)
    last_name: str = Field(..., min_length=1)
    date_of_birth: str = Field(..., description="YYYY-MM-DD format")
    gender: Optional[str] = Field(None, description="M, F, or U")
    # Insurance info
    payer_id: str = Field(..., description="Stedi payer ID")
    payer_name: str = Field(..., min_length=1)
    member_id: str = Field(..., min_length=1)
    group_number: Optional[str] = None
    # Subscriber info (if different from patient)
    subscriber_first_name: Optional[str] = None
    subscriber_last_name: Optional[str] = None
    subscriber_dob: Optional[str] = None
    subscriber_relationship: Optional[str] = Field(None, description="self, spouse, child, other")


class RunVobCheckResponse(BaseModel):
    """Response from running VOB check"""
    success: bool
    patient_id: str
    check_id: str
    is_active: Optional[bool] = None
    coverage_status: Optional[str] = None
    payer_name: Optional[str] = None
    plan_name: Optional[str] = None
    ind_deductible_remaining: Optional[float] = None
    ind_oop_remaining: Optional[float] = None
    copay_amount: Optional[float] = None
    coinsurance_percent: Optional[float] = None
    prior_auth_required: Optional[bool] = None
    error_message: Optional[str] = None


@router.post("/leads/{lead_id}/run-vob-check", response_model=RunVobCheckResponse)
async def run_vob_check_from_lead(
    lead_id: int = Path(..., description="Lead database ID"),
    request: RunVobCheckRequest = ...,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Run a VOB check directly from a CRM lead.

    This endpoint:
    1. Creates or updates a B.E.N. patient linked to this lead
    2. Creates an insurance policy for the patient
    3. Runs the eligibility check via Stedi
    4. Auto-syncs results back to the CRM lead
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    import uuid
    from datetime import date as date_type
    from app.services.stedi_service import stedi_service

    try:
        # Get the lead
        lead = db.query(CRMEnhancement).filter(CRMEnhancement.id == lead_id).first()
        if not lead:
            raise HTTPException(status_code=404, detail="Lead not found")

        # Parse date of birth
        try:
            dob = date_type.fromisoformat(request.date_of_birth)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid date_of_birth format. Use YYYY-MM-DD")

        # Check if patient already exists for this lead
        patient = None
        if lead.ben_patient_id:
            patient = db.query(BenPatient).filter(BenPatient.id == lead.ben_patient_id).first()

        # Create or update patient
        if not patient:
            patient_id = str(uuid.uuid4())
            patient = BenPatient(
                id=patient_id,
                lead_id=lead.lead_id,  # Link to CRM lead
                first_name=request.first_name,
                last_name=request.last_name,
                date_of_birth=dob,
                gender=request.gender,
                phone=lead.contact_phone,
                email=lead.contact_email,
            )
            db.add(patient)

            # Update lead with patient link
            lead.ben_patient_id = patient_id
        else:
            # Update existing patient
            patient.first_name = request.first_name
            patient.last_name = request.last_name
            patient.date_of_birth = dob
            patient.gender = request.gender

        db.flush()

        # Create or update insurance policy
        policy = db.query(BenInsurancePolicy).filter(
            BenInsurancePolicy.patient_id == patient.id,
            BenInsurancePolicy.member_id == request.member_id
        ).first()

        if not policy:
            policy_id = str(uuid.uuid4())
            policy = BenInsurancePolicy(
                id=policy_id,
                patient_id=patient.id,
                payer_id=request.payer_id,
                payer_name=request.payer_name,
                member_id=request.member_id,
                group_number=request.group_number,
                subscriber_first_name=request.subscriber_first_name,
                subscriber_last_name=request.subscriber_last_name,
                subscriber_dob=date_type.fromisoformat(request.subscriber_dob) if request.subscriber_dob else None,
                subscriber_relationship=request.subscriber_relationship or "self",
                is_primary=True,
            )
            db.add(policy)
        else:
            # Update existing policy
            policy.payer_id = request.payer_id
            policy.payer_name = request.payer_name
            policy.group_number = request.group_number

        db.flush()

        # Create eligibility check record
        check_id = str(uuid.uuid4())
        from app.models.sqlalchemy_models import BenEligibilityCheck

        # Get facility info from Organization (Phase 7: moved from User model)
        provider_name = None
        provider_npi = None
        provider_taxonomy = None
        if user:
            membership = db.query(OrganizationMember).filter(
                OrganizationMember.user_id == user.id,
                OrganizationMember.status == 'active'
            ).first()
            if membership:
                org = db.query(Organization).filter(Organization.id == membership.organization_id).first()
                if org:
                    provider_name = org.name
                    provider_npi = org.npi
                    provider_taxonomy = org.taxonomy_code

        db_check = BenEligibilityCheck(
            id=check_id,
            patient_id=patient.id,
            policy_id=policy.id,
            status="pending",
            provider_npi_used=provider_npi,
            provider_name_used=provider_name,
            provider_taxonomy_used=provider_taxonomy,
        )
        db.add(db_check)
        db.commit()

        logger.info(f"Running VOB check {check_id} for lead {lead_id}, patient {patient.id}")

        # Call Stedi API
        try:
            request_payload, response_payload = await stedi_service.check_eligibility(
                payer_id=request.payer_id,
                member_id=request.member_id,
                first_name=request.first_name,
                last_name=request.last_name,
                date_of_birth=dob,
                gender=request.gender,
                subscriber_first_name=request.subscriber_first_name,
                subscriber_last_name=request.subscriber_last_name,
                subscriber_dob=date_type.fromisoformat(request.subscriber_dob) if request.subscriber_dob else None,
                subscriber_relationship=request.subscriber_relationship,
                provider_name=provider_name,
                provider_npi=provider_npi,
                provider_taxonomy=provider_taxonomy,
            )

            # Parse response
            parsed = stedi_service.parse_response(response_payload)

            # Update check record with results
            db_check.request_payload = request_payload
            db_check.response_payload = response_payload
            db_check.status = "success" if parsed.get("status") == "success" else "error"
            db_check.response_received_at = datetime.utcnow()
            db_check.is_active = parsed.get("is_active")
            db_check.coverage_status = parsed.get("coverage_status")
            db_check.plan_name = parsed.get("plan_name")
            db_check.plan_type = parsed.get("plan_type")
            db_check.ind_deductible_remaining = parsed.get("ind_deductible_remaining")
            db_check.ind_oop_remaining = parsed.get("ind_oop_remaining")
            db_check.copay_amount = parsed.get("copay_amount")
            db_check.coinsurance_percent = parsed.get("coinsurance_percent")
            db_check.prior_auth_required = parsed.get("prior_auth_required")
            db_check.payer_name_from_response = parsed.get("payer_name_from_response")

            # Sync to CRM lead
            lead.vob_verified = db_check.is_active or False
            lead.vob_status = db_check.coverage_status or "checked"
            lead.vob_checked_at = datetime.utcnow()
            lead.ben_patient_id = patient.id
            lead.ben_eligibility_check_id = check_id
            lead.ben_payer_name = request.payer_name
            lead.ben_plan_name = db_check.plan_name
            lead.ben_coverage_status = db_check.coverage_status
            lead.ben_is_active = db_check.is_active
            lead.ben_deductible_remaining = db_check.ind_deductible_remaining
            lead.ben_oop_remaining = db_check.ind_oop_remaining
            lead.ben_copay_amount = db_check.copay_amount
            lead.ben_coinsurance_percent = db_check.coinsurance_percent
            lead.ben_prior_auth_required = db_check.prior_auth_required
            lead.ben_last_sync_at = datetime.utcnow()

            db.commit()

            logger.info(f"VOB check complete for lead {lead_id}: active={db_check.is_active}")

            return RunVobCheckResponse(
                success=True,
                patient_id=patient.id,
                check_id=check_id,
                is_active=db_check.is_active,
                coverage_status=db_check.coverage_status,
                payer_name=db_check.payer_name_from_response or request.payer_name,
                plan_name=db_check.plan_name,
                ind_deductible_remaining=float(db_check.ind_deductible_remaining) if db_check.ind_deductible_remaining else None,
                ind_oop_remaining=float(db_check.ind_oop_remaining) if db_check.ind_oop_remaining else None,
                copay_amount=float(db_check.copay_amount) if db_check.copay_amount else None,
                coinsurance_percent=float(db_check.coinsurance_percent) if db_check.coinsurance_percent else None,
                prior_auth_required=db_check.prior_auth_required,
            )

        except Exception as stedi_error:
            # Update check with error
            db_check.status = "error"
            db_check.error_message = str(stedi_error)[:500]
            db_check.response_received_at = datetime.utcnow()
            db.commit()

            logger.error(f"Stedi API error for lead {lead_id}: {stedi_error}")

            return RunVobCheckResponse(
                success=False,
                patient_id=patient.id,
                check_id=check_id,
                error_message=str(stedi_error)[:500],
            )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error running VOB check for lead {lead_id}: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error running VOB check: {str(e)}")


@router.get("/calls", response_model=List[CallListItem])
async def get_calls(
    call_outcome: Optional[str] = Query(None, description="Filter by call outcome"),
    date_from: Optional[datetime] = Query(None, description="Filter from date"),
    date_to: Optional[datetime] = Query(None, description="Filter to date"),
    campaign_id: Optional[int] = Query(None, description="Filter by campaign ID"),
    limit: int = Query(100, ge=1, le=500, description="Max results"),
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get list of calls with filtering
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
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
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get detailed information for a specific call including transcript
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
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
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get CRM overview analytics
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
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
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get conversion funnel data
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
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
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get all campaign performance metrics from campaign_performance table
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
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
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get list of unique lead statuses for filtering
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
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
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get list of unique lead sources for filtering
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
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
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get list of unique call outcomes for filtering
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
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
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get comprehensive call analytics including:
    - Average call duration by campaign
    - Call answer rate by hour of day
    - Correlation between call duration and admission rate
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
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
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get geographic analytics showing call and lead metrics by state and city.
    Includes call volume, answer rates, and admission rates by geographic location.
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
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
