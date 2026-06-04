"""
CRM Pydantic Models/Schemas

This module contains all Pydantic models for the CRM API,
extracted from crm_api.py for better organization and reusability.
"""

from datetime import date, datetime
from typing import List, Optional, Dict, Any

from pydantic import BaseModel, Field, field_validator

from app.routes.crm._field_validators import (
    validate_phone as _v_phone,
    validate_email_with_tld as _v_email,
    validate_zip as _v_zip,
    validate_state as _v_state,
)


# =============================================================================
# DATA COMPLETENESS
# =============================================================================

class DataCompleteness(BaseModel):
    """Data completeness indicators for a CRM lead."""
    has_gclid: bool = False
    has_campaign_match: bool = False
    has_sf_lead_match: bool = False
    has_call_data: bool = False
    has_contact_info: bool = False
    completeness_score: int = 0  # 0-5 count of True indicators


# =============================================================================
# LEAD MODELS
# =============================================================================

class LeadListItem(BaseModel):
    """Lead item for list view"""
    id: int
    # Nullable: CTM- and Meta-created prospects don't have a Google Ads lead_id
    # string. Only Google-Ads-sourced rows populate this column.
    lead_id: Optional[str] = None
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
    # Multi-org facility flags (JSONB)
    facility_vob_flags: Optional[Dict[str, bool]] = None
    facility_admit_alerts: Optional[Dict[str, bool]] = None
    # Patient-inquiry fields (migration 115)
    qualifying_factors: Optional[List[str]] = None
    labels: Optional[List[str]] = None
    # Derived activity bucket for My Leads dashboard
    activity_bucket: Optional[str] = None  # no_activity|idle|no_upcoming|overdue|due_today|upcoming
    # Data completeness (lightweight — no call data check to avoid N+1)
    completeness_score: Optional[int] = None
    # Seller Hub worklist fields (computed server-side)
    last_touch_hrs: Optional[int] = None  # hours since last_activity_at
    heat: Optional[str] = None  # hot|cooling|cold
    clarion_score: Optional[int] = None  # 0-100 fit/intent score
    insurance_name: Optional[str] = None  # payer name for worklist display
    # Soft-delete metadata (populated by /leads/deleted; ignored elsewhere)
    is_deleted: Optional[bool] = False
    deleted_at: Optional[datetime] = None
    deleted_by_user_id: Optional[int] = None

    @field_validator("qualifying_factors", "labels", mode="before")
    @classmethod
    def _coerce_str_to_list(cls, v):
        if isinstance(v, str):
            return [s.strip() for s in v.split(";") if s.strip()] if v else []
        return v

    class Config:
        from_attributes = True


class LeadDetail(BaseModel):
    """Detailed lead information - Full Salesforce Parity"""
    id: int
    # Nullable: CTM- and Meta-created prospects don't have a Google Ads lead_id
    # string. Only Google-Ads-sourced rows populate this column.
    lead_id: Optional[str] = None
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
    probability: Optional[float] = None
    # Salesforce-like Fields
    closer_user_id: Optional[int] = None
    lead_owner_user_id: Optional[int] = None
    # Issue 7 (Flagler 2026-05-28) — Lead Information section.
    insurance_obtained_by_user_id: Optional[int] = None
    pa_completed_by_user_id: Optional[int] = None
    closer_assist_user_id: Optional[int] = None
    finances_disclosed_by_user_id: Optional[int] = None
    pitch_1: Optional[str] = None
    pitch_2: Optional[str] = None
    pitch_1_by_user_id: Optional[int] = None
    pitch_2_by_user_id: Optional[int] = None
    inbound_referral_org: Optional[str] = None
    comments: Optional[str] = None
    call_note: Optional[str] = None
    chat_id: Optional[str] = None
    last_activity_at: Optional[datetime] = None
    lead_status_flag: Optional[str] = 'none'  # none, red, yellow, green
    disposition: Optional[str] = None
    facility_id: Optional[str] = None  # UUID String(36) (Epic 12)
    facility_name: Optional[str] = None
    referred_by: Optional[str] = None
    referral_source: Optional[str] = None
    hotlist_note: Optional[str] = None
    is_hotlist: Optional[bool] = False
    alumni_followup_stage: Optional[str] = None
    is_form: Optional[bool] = False
    form_name: Optional[str] = None
    email_opt_in: Optional[bool] = False

    # Patient-Inquiry Fields (migration 115)
    qualifying_factors: Optional[List[str]] = None
    how_did_you_hear: Optional[str] = None
    labels: Optional[List[str]] = None

    # =========================================================================
    # PHASE 2: Full Salesforce Parity Fields
    # =========================================================================

    # Patient Information (Extended)
    caller_is_patient: Optional[bool] = False
    patient_gender: Optional[str] = None
    patient_dob: Optional[str] = None  # Date as string for JSON serialization
    patient_age: Optional[int] = None
    # Issue 8 (Flagler 2026-05-28) — Patient Details parity fields.
    preferred_name: Optional[str] = None
    is_transgender: Optional[bool] = False
    guest_email: Optional[str] = None
    time_zone: Optional[str] = None
    patient_ssn_encrypted: Optional[str] = None
    patient_email_opt_in: Optional[bool] = False
    patient_name: Optional[str] = None

    # Emergency Contacts
    ec1_name: Optional[str] = None
    ec1_phone: Optional[str] = None
    ec1_email: Optional[str] = None
    ec1_relationship: Optional[str] = None
    ec1_email_opt_in: Optional[bool] = None
    ec2_name: Optional[str] = None
    ec2_phone: Optional[str] = None
    ec2_email: Optional[str] = None
    ec2_relationship: Optional[str] = None
    ec2_email_opt_in: Optional[bool] = None

    # Insurance Information
    verify_tx_link: Optional[str] = None
    insurance_name: Optional[str] = None
    insurance_picklist: Optional[str] = None
    plan_type: Optional[str] = None  # F6 — primary insurance plan type (HMO/PPO/etc)
    insurance_phone: Optional[str] = None  # F6 — primary insurance provider phone
    policy_number: Optional[str] = None
    group_id: Optional[str] = None
    # Issue 10 (Flagler 2026-05-28): primary_subscriber was semantically the
    # subscriber-relationship dropdown (self/spouse/parent/other), not a name.
    # Split into subscriber_name (encrypted person name) + subscriber_relationship.
    # primary_subscriber stays as a read-through shim for one release.
    primary_subscriber: Optional[str] = None
    subscriber_name: Optional[str] = None
    subscriber_relationship: Optional[str] = None
    member_id: Optional[str] = None
    funding_type: Optional[str] = None
    subscriber_dob: Optional[str] = None
    subscriber_employer: Optional[str] = None

    # Secondary Insurance
    sec_insurance_provider: Optional[str] = None
    sec_subscriber_name: Optional[str] = None
    sec_member_id: Optional[str] = None
    sec_subscriber_relationship: Optional[str] = None
    sec_group_number: Optional[str] = None
    sec_subscriber_employer: Optional[str] = None
    sec_provider_phone: Optional[str] = None
    sec_plan_type: Optional[str] = None
    sec_subscriber_dob: Optional[str] = None
    # Issue 11 (Flagler 2026-05-28): parity with primary funding_type +
    # verify_tx_link.
    sec_funding_type: Optional[str] = None
    sec_verify_tx_link: Optional[str] = None

    # VOB flags — JSONB keyed by facility slug
    facility_vob_flags: Optional[Dict[str, bool]] = None
    assessment_status: Optional[str] = None

    # VOB workflow fields
    rx_bin: Optional[str] = None
    rx_pcn: Optional[str] = None
    rx_group: Optional[str] = None
    vob_pulled_by_user_id: Optional[int] = None
    vob_priority: Optional[str] = None
    vob_working: Optional[bool] = None
    vob_pulled_date: Optional[datetime] = None

    # Manager section — F10 (added 2026-05-27)
    vob_approval: Optional[str] = None
    vob_approved_denied_by_user_id: Optional[int] = None
    vob_denial_reason: Optional[str] = None
    vob_approved: Optional[bool] = None
    vob_approval_notes: Optional[str] = None
    minimum_amount_needed: Optional[float] = None
    submit_to_google: Optional[bool] = None
    pa_approval_status: Optional[str] = None
    pa_reviewed_by_user_id: Optional[int] = None
    pa_approval_notes: Optional[str] = None
    program: Optional[str] = None
    file_priority: Optional[str] = None
    loss_qa: Optional[bool] = None
    loss_review_by_user_id: Optional[int] = None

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
    guest_phone: Optional[str] = None
    travel_description: Optional[str] = None
    website_booked_on: Optional[str] = None
    travel_close_date: Optional[datetime] = None
    confirmation_number: Optional[str] = None
    ct_paid_for_travel: Optional[bool] = None
    booked_date: Optional[datetime] = None
    travel_cost: Optional[float] = None
    promissory_note: Optional[str] = None
    travel_admit_alert: Optional[bool] = None

    # Admit Alert
    first_name_last_initial: Optional[str] = None
    admit_alert_facility: Optional[str] = None
    date_of_commitment: Optional[datetime] = None
    projected_admit_datetime: Optional[datetime] = None
    projected_loc: Optional[str] = None
    committed_length_of_stay: Optional[str] = None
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

    # Admit alert flags — JSONB keyed by facility slug
    facility_admit_alerts: Optional[Dict[str, bool]] = None

    # Data completeness indicators
    data_completeness: Optional[DataCompleteness] = None

    # HFA / Finance
    total_amount_collected: Optional[float] = None
    billing_account_number: Optional[str] = None
    amount_collected: Optional[float] = None
    date_processed: Optional[datetime] = None
    type_of_payment: Optional[str] = None
    processed_by_user_id: Optional[int] = None
    additional_funds_collected: Optional[float] = None
    hfa_discussed_for_travel: Optional[bool] = None
    additional_funds_date: Optional[datetime] = None
    additional_funds_by_user_id: Optional[int] = None
    cost_hfa_travel: Optional[float] = None

    # Refer Out / INN Transfer
    refer_out_insurance_type: Optional[str] = None
    willing_to_travel: Optional[str] = None
    sa_or_mh: Optional[str] = None
    desired_loc: Optional[str] = None
    transferred_to: Optional[str] = None
    refer_out_note: Optional[str] = None
    is_refer_out: Optional[bool] = None

    # Outbound Referral Detail
    outbound_referral_org: Optional[str] = None
    outbound_representative: Optional[str] = None
    outbound_referral_contact: Optional[str] = None
    step_down_referral_status: Optional[str] = None
    discharge_date: Optional[datetime] = None
    discharge_location: Optional[str] = None
    discharge_type: Optional[str] = None
    alumni_discharge_notes: Optional[str] = None

    # Business Development (legacy)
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

    @field_validator("qualifying_factors", "labels", mode="before")
    @classmethod
    def _coerce_str_to_list(cls, v):
        if isinstance(v, str):
            return [s.strip() for s in v.split(";") if s.strip()] if v else []
        return v

    @field_validator("patient_dob", "subscriber_dob", "sec_subscriber_dob", mode="before")
    @classmethod
    def _coerce_date_to_iso(cls, v):
        if isinstance(v, (date, datetime)):
            return v.isoformat()[:10]
        return v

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
    probability: Optional[float] = None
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
    # Issue 7 (Flagler 2026-05-28) — Lead Information section.
    insurance_obtained_by_user_id: Optional[int] = None
    pa_completed_by_user_id: Optional[int] = None
    closer_assist_user_id: Optional[int] = None
    finances_disclosed_by_user_id: Optional[int] = None
    pitch_1: Optional[str] = None
    pitch_2: Optional[str] = None
    pitch_1_by_user_id: Optional[int] = None
    pitch_2_by_user_id: Optional[int] = None
    inbound_referral_org: Optional[str] = None
    comments: Optional[str] = None
    call_note: Optional[str] = None
    chat_id: Optional[str] = None
    lead_status_flag: Optional[str] = None
    disposition: Optional[str] = None
    facility_id: Optional[str] = None  # UUID String(36) (Epic 12)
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
    # Issue 8 (Flagler 2026-05-28) — Patient Details parity fields.
    preferred_name: Optional[str] = None
    is_transgender: Optional[bool] = None
    guest_email: Optional[str] = None
    time_zone: Optional[str] = None
    patient_ssn_encrypted: Optional[str] = None
    patient_email_opt_in: Optional[bool] = None
    patient_name: Optional[str] = None

    # Emergency Contacts
    ec1_name: Optional[str] = None
    ec1_phone: Optional[str] = None
    ec1_email: Optional[str] = None
    ec1_relationship: Optional[str] = None
    ec1_email_opt_in: Optional[bool] = None
    ec2_name: Optional[str] = None
    ec2_phone: Optional[str] = None
    ec2_email: Optional[str] = None
    ec2_relationship: Optional[str] = None
    ec2_email_opt_in: Optional[bool] = None

    # Insurance Information
    verify_tx_link: Optional[str] = None
    insurance_name: Optional[str] = None
    insurance_picklist: Optional[str] = None
    plan_type: Optional[str] = None  # F6 — primary insurance plan type (HMO/PPO/etc)
    insurance_phone: Optional[str] = None  # F6 — primary insurance provider phone
    policy_number: Optional[str] = None
    group_id: Optional[str] = None
    # Issue 10 (Flagler 2026-05-28): primary_subscriber was semantically the
    # subscriber-relationship dropdown (self/spouse/parent/other), not a name.
    # Split into subscriber_name (encrypted person name) + subscriber_relationship.
    # primary_subscriber stays as a read-through shim for one release.
    primary_subscriber: Optional[str] = None
    subscriber_name: Optional[str] = None
    subscriber_relationship: Optional[str] = None
    member_id: Optional[str] = None
    funding_type: Optional[str] = None
    subscriber_dob: Optional[str] = None
    subscriber_employer: Optional[str] = None

    # Secondary Insurance
    sec_insurance_provider: Optional[str] = None
    sec_subscriber_name: Optional[str] = None
    sec_member_id: Optional[str] = None
    sec_subscriber_relationship: Optional[str] = None
    sec_group_number: Optional[str] = None
    sec_subscriber_employer: Optional[str] = None
    sec_provider_phone: Optional[str] = None
    sec_plan_type: Optional[str] = None
    sec_subscriber_dob: Optional[str] = None
    # Issue 11 (Flagler 2026-05-28): parity with primary funding_type +
    # verify_tx_link.
    sec_funding_type: Optional[str] = None
    sec_verify_tx_link: Optional[str] = None

    # VOB flags — JSONB keyed by facility slug
    facility_vob_flags: Optional[Dict[str, bool]] = None
    assessment_status: Optional[str] = None

    # VOB workflow fields
    rx_bin: Optional[str] = None
    rx_pcn: Optional[str] = None
    rx_group: Optional[str] = None
    vob_pulled_by_user_id: Optional[int] = None
    vob_priority: Optional[str] = None
    vob_working: Optional[bool] = None
    vob_pulled_date: Optional[datetime] = None

    # Manager section — F10 (added 2026-05-27)
    vob_approval: Optional[str] = None
    vob_approved_denied_by_user_id: Optional[int] = None
    vob_denial_reason: Optional[str] = None
    vob_approved: Optional[bool] = None
    vob_approval_notes: Optional[str] = None
    minimum_amount_needed: Optional[float] = None
    submit_to_google: Optional[bool] = None
    pa_approval_status: Optional[str] = None
    pa_reviewed_by_user_id: Optional[int] = None
    pa_approval_notes: Optional[str] = None
    program: Optional[str] = None
    file_priority: Optional[str] = None
    loss_qa: Optional[bool] = None
    loss_review_by_user_id: Optional[int] = None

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
    guest_phone: Optional[str] = None
    travel_description: Optional[str] = None
    website_booked_on: Optional[str] = None
    travel_close_date: Optional[datetime] = None
    confirmation_number: Optional[str] = None
    ct_paid_for_travel: Optional[bool] = None
    booked_date: Optional[datetime] = None
    travel_cost: Optional[float] = None
    promissory_note: Optional[str] = None
    travel_admit_alert: Optional[bool] = None

    # Admit Alert
    first_name_last_initial: Optional[str] = None
    admit_alert_facility: Optional[str] = None
    date_of_commitment: Optional[datetime] = None
    projected_admit_datetime: Optional[datetime] = None
    projected_loc: Optional[str] = None
    committed_length_of_stay: Optional[str] = None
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

    # Admit alert flags — JSONB keyed by facility slug
    facility_admit_alerts: Optional[Dict[str, bool]] = None

    # HFA / Finance
    total_amount_collected: Optional[float] = None
    billing_account_number: Optional[str] = None
    amount_collected: Optional[float] = None
    date_processed: Optional[datetime] = None
    type_of_payment: Optional[str] = None
    processed_by_user_id: Optional[int] = None
    additional_funds_collected: Optional[float] = None
    hfa_discussed_for_travel: Optional[bool] = None
    additional_funds_date: Optional[datetime] = None
    additional_funds_by_user_id: Optional[int] = None
    cost_hfa_travel: Optional[float] = None

    # Refer Out / INN Transfer
    refer_out_insurance_type: Optional[str] = None
    willing_to_travel: Optional[str] = None
    sa_or_mh: Optional[str] = None
    desired_loc: Optional[str] = None
    transferred_to: Optional[str] = None
    refer_out_note: Optional[str] = None
    is_refer_out: Optional[bool] = None

    # Outbound Referral Detail
    outbound_referral_org: Optional[str] = None
    outbound_representative: Optional[str] = None
    outbound_referral_contact: Optional[str] = None
    step_down_referral_status: Optional[str] = None
    discharge_date: Optional[datetime] = None
    discharge_location: Optional[str] = None
    discharge_type: Optional[str] = None
    alumni_discharge_notes: Optional[str] = None

    # Business Development (legacy)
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

    # Patient-Inquiry Fields (migration 115)
    qualifying_factors: Optional[List[str]] = None
    how_did_you_hear: Optional[str] = None
    labels: Optional[List[str]] = None

    @field_validator("facility_name", mode="before")
    @classmethod
    def _normalize_facility_name(cls, v):
        # Mirror of LeadCreateRequest validator — collapses placeholder/empty
        # values to None so updates can clear a stale "--None--" sentinel.
        if v is None:
            return None
        s = str(v).strip()
        if not s or s == "--None--":
            return None
        return s

    # Bundle 5 — server-side mirror of the Zod schemas in
    # Front_End_UI/clearpath-ui/src/lib/validators.ts. Closes the QA gap
    # where a client bypassing the form could PATCH a lead with
    # contact_email="test@test" / contact_zip="ASLDK" etc.
    _validate_phone_fields = field_validator(
        "contact_phone", "ec1_phone", "ec2_phone", "guest_phone",
        "marketing_phone", "sec_provider_phone",
        check_fields=False, mode="after",
    )(lambda cls, v: _v_phone(v))
    _validate_email_fields = field_validator(
        "contact_email", "ec1_email", "ec2_email", "marketing_email",
        check_fields=False, mode="after",
    )(lambda cls, v: _v_email(v))
    _validate_zip_fields = field_validator(
        "contact_zip", check_fields=False, mode="after",
    )(lambda cls, v: _v_zip(v))
    _validate_state_fields = field_validator(
        "contact_state", check_fields=False, mode="after",
    )(lambda cls, v: _v_state(v))


class LeadCreateRequest(BaseModel):
    """Request to create a new lead manually (Feature 1.1)"""
    lead_source: str = Field(..., description="Source of the lead (e.g., 'manual', 'referral')")
    campaign_id: Optional[int] = None
    campaign_name: Optional[str] = None
    status: Optional[str] = Field(default="new", description="Initial lead status (2026-06-01: unified intake default, reverted from 'open')")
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
    # Facility ID — String(36) UUID under the multi-facility schema (Epic 12).
    # Accepts ``str`` (canonical) or ``int`` (legacy clients that still send
    # the dropped Integer column value; coerced via the validator below).
    facility_id: Optional[str] = None
    facility_name: Optional[str] = None  # Facility name
    referred_by: Optional[str] = None  # Referred by person/entity
    referral_source: Optional[str] = None  # Referral source category
    hotlist_note: Optional[str] = None  # Hotlist/priority notes
    is_hotlist: Optional[bool] = False  # Is priority lead
    alumni_followup_stage: Optional[str] = None  # Alumni F/U stage
    is_form: Optional[bool] = False  # From form submission
    form_name: Optional[str] = None  # Form name
    email_opt_in: Optional[bool] = False  # Email opt-in consent
    # Patient-Inquiry fields (migration 115)
    qualifying_factors: Optional[List[str]] = None  # ["calling_for_self","wants_inpatient",...]
    how_did_you_hear: Optional[str] = None
    labels: Optional[List[str]] = None

    @field_validator("facility_name", mode="before")
    @classmethod
    def _normalize_facility_name(cls, v):
        # Treat empty, whitespace-only, and the "--None--" placeholder label
        # as no facility. Without this, leads land with facility_name="--None--"
        # and become unreachable to the creator (facility access check 403s).
        if v is None:
            return None
        s = str(v).strip()
        if not s or s == "--None--":
            return None
        return s

    # Bundle 5 — server-side mirror of the Zod schemas in
    # Front_End_UI/clearpath-ui/src/lib/validators.ts. See identical
    # block on LeadUpdateRequest for context.
    _validate_phone_fields = field_validator(
        "contact_phone", check_fields=False, mode="after",
    )(lambda cls, v: _v_phone(v))
    _validate_email_fields = field_validator(
        "contact_email", check_fields=False, mode="after",
    )(lambda cls, v: _v_email(v))
    _validate_zip_fields = field_validator(
        "contact_zip", check_fields=False, mode="after",
    )(lambda cls, v: _v_zip(v))
    _validate_state_fields = field_validator(
        "contact_state", check_fields=False, mode="after",
    )(lambda cls, v: _v_state(v))


# =============================================================================
# BULK OPERATION MODELS
# =============================================================================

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


# =============================================================================
# RESPONSE MODELS
# =============================================================================

class LeadsListResponse(BaseModel):
    """Response for leads list"""
    leads: List[LeadListItem]
    total: int
    page: int
    page_size: int
    total_pages: int


# =============================================================================
# CALL MODELS
# =============================================================================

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


# =============================================================================
# ANALYTICS MODELS
# =============================================================================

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
    vob_by_status: Optional[Dict[str, int]] = None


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


# =============================================================================
# GEOGRAPHIC ANALYTICS MODELS
# =============================================================================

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


# =============================================================================
# B.E.N. ELIGIBILITY MODELS
# =============================================================================

class BenEligibilityData(BaseModel):
    """B.E.N. eligibility data for a CRM lead"""
    has_eligibility: bool = False
    patient_id: Optional[str] = None
    patient_name: Optional[str] = None
    latest_check_id: Optional[str] = None

    @field_validator("patient_id", "latest_check_id", mode="before")
    @classmethod
    def _coerce_uuid_to_str(cls, v):
        return str(v) if v is not None else v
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
    # Additional info. payer_contact_info is the parsed 271 contact object
    # ({phone/fax/email/url}) — NOT a string. Typing it as str 500'd this endpoint
    # for any payer that returned contact details (e.g. Medica). Matches the
    # standalone B.E.N. tool, which already models it as an object.
    payer_contact_info: Optional[Dict[str, Any]] = None
    payer_notes: Optional[str] = None
    # Latest-check status + payer rejection details. Surfaced so the lead detail
    # B.E.N. panel can render an error banner when the latest check came back
    # AAA-rejected or errored, instead of silently falling through to the
    # "No eligibility data available" empty state.
    latest_check_status: Optional[str] = None
    payer_error_code: Optional[str] = None
    payer_error_description: Optional[str] = None
    payer_error_resolution: Optional[str] = None
    payer_error_user_message: Optional[str] = None
    # Checks history count
    total_checks: int = 0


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
    group_number: str = Field(..., min_length=1)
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

    @field_validator("patient_id", "check_id", "vob_record_id", mode="before")
    @classmethod
    def _coerce_uuid_to_str(cls, v):
        return str(v) if v is not None else v
    is_active: Optional[bool] = None
    coverage_status: Optional[str] = None
    payer_name: Optional[str] = None
    plan_name: Optional[str] = None
    plan_type: Optional[str] = None
    # Subscriber returned by Stedi 271 — frontend compares to entered patient
    # name to flag policies that belong to someone other than the patient (a
    # parent's plan, a spouse's plan, etc.).
    subscriber_name: Optional[str] = None
    ind_deductible_remaining: Optional[float] = None
    ind_oop_remaining: Optional[float] = None
    copay_amount: Optional[float] = None
    coinsurance_percent: Optional[float] = None
    # Out-of-network — populated whenever the 271 carries OON deductible/OOP
    # entries (or net="W" entries that the parser mirrors into OON columns).
    # Many Aetna POS plans return OON only at the FAMILY coverage level (no
    # individual breakdown), so the family fields are surfaced in addition to
    # individual to keep the modal accurate for those plans.
    ind_deductible_oon_remaining: Optional[float] = None
    ind_oop_oon_remaining: Optional[float] = None
    fam_deductible_oon_remaining: Optional[float] = None
    fam_oop_oon_remaining: Optional[float] = None
    copay_oon_amount: Optional[float] = None
    coinsurance_oon_percent: Optional[float] = None
    prior_auth_required: Optional[bool] = None
    error_message: Optional[str] = None
    # Payer AAA rejection (e.g. code 75 "Subscriber/Insured Not Found"). When set,
    # coverage_status will be 'Payer Rejected' and the agent should re-check the
    # entered patient/policy details rather than treat the result as Inactive.
    payer_error_code: Optional[str] = None
    payer_error_description: Optional[str] = None
    payer_error_resolution: Optional[str] = None
    payer_error_location: Optional[str] = None
    payer_error_user_message: Optional[str] = None
    vob_record_id: Optional[str] = None  # UUID of auto-created CRMVOBRecord for biller queue


# =============================================================================
# DASHBOARD & ACTIVITY INSIGHTS ANALYTICS
# =============================================================================

class ConversionTimeseriesPoint(BaseModel):
    """Single time bucket in conversion timeseries."""
    period: str
    total_leads: int = 0
    contacted: int = 0
    vob_verified: int = 0
    admitted: int = 0
    contact_rate: float = 0.0
    vob_rate: float = 0.0
    admit_rate: float = 0.0


class ConversionTimeseries(BaseModel):
    """Conversion funnel metrics over time."""
    interval: str
    series: List[ConversionTimeseriesPoint] = []


class LeadGeographicState(BaseModel):
    """Lead metrics for a single state."""
    state: str
    state_name: str
    total_leads: int = 0
    vob_count: int = 0
    admitted_count: int = 0
    vob_rate: float = 0.0
    admission_rate: float = 0.0


class LeadGeographicAnalytics(BaseModel):
    """Geographic analytics sourced from CRM leads."""
    states: List[LeadGeographicState] = []
    total_states: int = 0
    total_leads_with_state: int = 0


class ActivitySummary(BaseModel):
    """Summary of CRM note and task activity."""
    total_notes: int = 0
    notes_by_type: Dict[str, int] = {}
    total_tasks_created: int = 0
    tasks_by_status: Dict[str, int] = {}
    tasks_completed: int = 0


class ActivityTimeseriesPoint(BaseModel):
    """Single time bucket of activity volume."""
    period: str
    notes_count: int = 0
    call_notes_count: int = 0
    status_changes_count: int = 0
    comments_count: int = 0
    tasks_completed: int = 0


class ActivityTimeseries(BaseModel):
    """Activity volume over time."""
    interval: str
    series: List[ActivityTimeseriesPoint] = []


class TeamMemberPerformance(BaseModel):
    """Activity metrics for a single team member."""
    user_id: int
    user_name: Optional[str] = None
    notes_created: int = 0
    tasks_completed: int = 0
    leads_touched: int = 0


class TeamPerformance(BaseModel):
    """Team-level activity metrics."""
    members: List[TeamMemberPerformance] = []


class StageTransitionSummary(BaseModel):
    """Count of leads moving between two pipeline stages."""
    from_stage: Optional[str] = None
    to_stage: str
    count: int = 0


class StageTransitions(BaseModel):
    """Pipeline stage movement summary."""
    transitions: List[StageTransitionSummary] = []
    total_transitions: int = 0
