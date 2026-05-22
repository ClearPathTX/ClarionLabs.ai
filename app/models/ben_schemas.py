"""
B.E.N. (Benefits Eligibility Navigator) Pydantic Schemas

Request/response models for the B.E.N. insurance verification API.
"""

from datetime import date, datetime
from typing import Optional, List, Dict, Any, Union
from uuid import UUID
from pydantic import BaseModel, Field, field_validator, model_validator
import re


# =============================================================================
# PAYER SCHEMAS
# =============================================================================

class PayerBase(BaseModel):
    """Base payer fields"""
    name: str = Field(..., description="Insurance company display name")
    eligibility_supported: bool = Field(True, description="Supports 270/271 eligibility checks")
    claims_supported: bool = Field(False, description="Supports claims submission")
    enrollment_required: bool = Field(False, description="Requires enrollment before use")
    notes: Optional[str] = Field(None, description="Payer-specific notes")
    logo_url: Optional[str] = Field(None, description="Payer logo URL")


class PayerCreate(PayerBase):
    """Create a new payer"""
    id: str = Field(..., description="Stedi payer ID (e.g., 'AETNA', 'BCBS')")
    alternate_names: Optional[List[str]] = Field(None, description="Other names this payer goes by")


class PayerResponse(PayerBase):
    """Payer response model"""
    id: str
    alternate_names: Optional[List[str]] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class PayerListResponse(BaseModel):
    """List of payers"""
    payers: List[PayerResponse]
    total: int


# =============================================================================
# PATIENT SCHEMAS
# =============================================================================

class PatientBase(BaseModel):
    """Base patient fields"""
    first_name: str = Field(..., min_length=1, max_length=100, description="Patient first name")
    last_name: str = Field(..., min_length=1, max_length=100, description="Patient last name")
    date_of_birth: date = Field(..., description="Patient date of birth")
    gender: Optional[str] = Field(None, description="M, F, or U")
    ssn_last_four: Optional[str] = Field(None, min_length=4, max_length=4, description="Last 4 digits of SSN")
    phone: Optional[str] = Field(None, max_length=20)
    email: Optional[str] = Field(None, max_length=255)
    address_line1: Optional[str] = Field(None, max_length=255)
    address_line2: Optional[str] = Field(None, max_length=255)
    city: Optional[str] = Field(None, max_length=100)
    state: Optional[str] = Field(None, max_length=2, description="Two-letter state code")
    zip_code: Optional[str] = Field(None, max_length=10)

    @field_validator('gender')
    @classmethod
    def validate_gender(cls, v: Optional[str]) -> Optional[str]:
        if v and v.upper() not in ['M', 'F', 'U']:
            raise ValueError("Gender must be 'M', 'F', or 'U'")
        return v.upper() if v else None

    @field_validator('state')
    @classmethod
    def validate_state(cls, v: Optional[str]) -> Optional[str]:
        if v and len(v) != 2:
            raise ValueError("State must be a two-letter code")
        return v.upper() if v else None


class PatientCreate(PatientBase):
    """Create a new patient"""
    lead_id: Optional[str] = Field(None, description="Link to CRM lead (optional)")


class PatientUpdate(BaseModel):
    """Update patient fields (all optional)"""
    first_name: Optional[str] = Field(None, min_length=1, max_length=100)
    last_name: Optional[str] = Field(None, min_length=1, max_length=100)
    date_of_birth: Optional[date] = None
    gender: Optional[str] = None
    ssn_last_four: Optional[str] = Field(None, min_length=4, max_length=4)
    phone: Optional[str] = Field(None, max_length=20)
    email: Optional[str] = Field(None, max_length=255)
    address_line1: Optional[str] = Field(None, max_length=255)
    address_line2: Optional[str] = Field(None, max_length=255)
    city: Optional[str] = Field(None, max_length=100)
    state: Optional[str] = Field(None, max_length=2)
    zip_code: Optional[str] = Field(None, max_length=10)


class PatientResponse(PatientBase):
    """Patient response model"""
    id: str
    lead_id: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    created_by: Optional[str] = None

    class Config:
        from_attributes = True

    @field_validator('id', 'lead_id', 'created_by', mode='before')
    @classmethod
    def convert_uuid_to_str(cls, v):
        if isinstance(v, UUID):
            return str(v)
        return v


class PatientWithPolicies(PatientResponse):
    """Patient with their insurance policies"""
    policies: List["InsurancePolicyResponse"] = []


# =============================================================================
# INSURANCE POLICY SCHEMAS
# =============================================================================

class InsurancePolicyBase(BaseModel):
    """Base insurance policy fields"""
    payer_id: Optional[str] = Field(None, description="Stedi payer ID")
    payer_name: str = Field(..., description="Insurance company name")
    member_id: str = Field(..., description="Member/subscriber ID from card")
    group_number: Optional[str] = Field(None, description="Group number from card")
    plan_name: Optional[str] = Field(None, description="Plan name")
    plan_type: Optional[str] = Field(None, description="PPO, HMO, EPO, POS, etc.")
    subscriber_relationship: str = Field("self", description="self, spouse, child, other")
    subscriber_first_name: Optional[str] = Field(None, description="Subscriber first name (if dependent)")
    subscriber_last_name: Optional[str] = Field(None, description="Subscriber last name (if dependent)")
    subscriber_dob: Optional[date] = Field(None, description="Subscriber DOB (if dependent)")
    policy_start_date: Optional[date] = Field(None, description="Coverage start date")
    policy_end_date: Optional[date] = Field(None, description="Coverage end date")
    is_primary: bool = Field(True, description="Primary vs secondary insurance")


class InsurancePolicyCreate(InsurancePolicyBase):
    """Create insurance policy"""
    patient_id: str = Field(..., description="Patient UUID")


class InsurancePolicyUpdate(BaseModel):
    """Update insurance policy (all optional)"""
    payer_id: Optional[str] = None
    payer_name: Optional[str] = None
    member_id: Optional[str] = None
    group_number: Optional[str] = None
    plan_name: Optional[str] = None
    plan_type: Optional[str] = None
    subscriber_relationship: Optional[str] = None
    subscriber_first_name: Optional[str] = None
    subscriber_last_name: Optional[str] = None
    subscriber_dob: Optional[date] = None
    policy_start_date: Optional[date] = None
    policy_end_date: Optional[date] = None
    is_primary: Optional[bool] = None


class InsurancePolicyResponse(InsurancePolicyBase):
    """Insurance policy response"""
    id: str
    patient_id: str
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True

    @field_validator('id', 'patient_id', mode='before')
    @classmethod
    def convert_uuid_to_str(cls, v):
        if isinstance(v, UUID):
            return str(v)
        return v


# =============================================================================
# ELIGIBILITY CHECK SCHEMAS
# =============================================================================

class EligibilityCheckRequest(BaseModel):
    """Request an eligibility check"""
    patient_id: str = Field(..., description="Patient UUID")
    policy_id: str = Field(..., description="Insurance policy UUID")
    service_type_codes: List[str] = Field(
        default=["30", "MH"],
        description="Service type codes to check (30=General, MH=Mental Health, AI/AJ/AK=Substance Abuse)"
    )
    date_of_service: Optional[date] = Field(None, description="Proposed treatment date")
    # New: diagnosis and procedure codes
    diagnosis_codes: Optional[List[str]] = Field(
        None,
        description="ICD-10 diagnosis codes (e.g., ['F33.1', 'F41.1'])"
    )
    procedure_codes: Optional[List[str]] = Field(
        None,
        description="CPT/HCPCS procedure codes (e.g., ['90837', 'H0015'])"
    )

    @field_validator('service_type_codes')
    @classmethod
    def validate_stcs(cls, v: List[str]) -> List[str]:
        if not v:
            return ["30"]  # Default to general coverage
        return v


# =============================================================================
# BATCH ELIGIBILITY SCHEMAS
# =============================================================================

class BatchCheckItem(BaseModel):
    """Single item in a batch eligibility request"""
    patient_id: str = Field(..., description="Patient UUID")
    policy_id: str = Field(..., description="Insurance policy UUID")
    service_type_codes: Optional[List[str]] = Field(None, description="Service type codes")
    date_of_service: Optional[date] = Field(None, description="Proposed treatment date")
    diagnosis_codes: Optional[List[str]] = Field(None, description="ICD-10 codes")
    procedure_codes: Optional[List[str]] = Field(None, description="CPT/HCPCS codes")
    trace_number: Optional[str] = Field(None, max_length=50, description="Custom tracking ID")


class BatchEligibilityRequest(BaseModel):
    """Request batch eligibility checks"""
    checks: List[BatchCheckItem] = Field(..., min_length=1, max_length=10000)
    batch_name: Optional[str] = Field(None, max_length=100, description="Name for this batch")
    max_retry_hours: int = Field(8, ge=8, le=24, description="Hours to retry failed payer connections")


class BatchEligibilityResponse(BaseModel):
    """Response from batch submission"""
    batch_id: str
    submitted_at: datetime
    check_count: int
    status: str = "pending"


class BatchStatusResponse(BaseModel):
    """Status of a batch eligibility check"""
    batch_id: str
    status: str
    submitted_at: datetime
    completed_at: Optional[datetime] = None
    total_checks: int
    completed_checks: int
    failed_checks: int
    results: Optional[List[Dict[str, Any]]] = None


# =============================================================================
# INSURANCE DISCOVERY SCHEMAS
# =============================================================================

class InsuranceDiscoveryRequest(BaseModel):
    """Request to discover patient's insurance coverage"""
    patient_id: Optional[str] = Field(None, description="Patient UUID (optional, uses patient info if provided)")
    # Direct patient info (used if patient_id not provided)
    first_name: Optional[str] = Field(None, description="Patient first name")
    last_name: Optional[str] = Field(None, description="Patient last name")
    date_of_birth: Optional[date] = Field(None, description="Patient DOB")
    gender: Optional[str] = Field(None, description="M, F, or U")
    ssn_last_four: Optional[str] = Field(None, min_length=4, max_length=4, description="Last 4 of SSN (improves matching)")
    address_line1: Optional[str] = Field(None, description="Street address")
    city: Optional[str] = Field(None, description="City")
    state: Optional[str] = Field(None, max_length=2, description="State code")
    zip_code: Optional[str] = Field(None, description="ZIP code")

    @model_validator(mode='after')
    def validate_patient_info(self):
        if not self.patient_id and not (self.first_name and self.last_name and self.date_of_birth):
            raise ValueError("Either patient_id or (first_name, last_name, date_of_birth) required")
        return self


class DiscoveredCoverage(BaseModel):
    """A discovered insurance coverage"""
    payer_id: Optional[str] = None
    payer_name: Optional[str] = None
    member_id: Optional[str] = None
    group_number: Optional[str] = None
    plan_name: Optional[str] = None
    plan_type: Optional[str] = None
    coverage_type: Optional[str] = None
    is_active: bool = False
    effective_date: Optional[str] = None
    termination_date: Optional[str] = None
    subscriber_relationship: Optional[str] = None


class InsuranceDiscoveryResponse(BaseModel):
    """Response from insurance discovery"""
    patient_id: Optional[str] = None
    patient_name: Optional[str] = None
    coverages: List[DiscoveredCoverage] = []
    discovery_date: datetime
    status: str = "success"
    error_message: Optional[str] = None


# =============================================================================
# SMART VERIFY SCHEMAS
# =============================================================================

class SmartVerifyRequest(BaseModel):
    """
    Universal one-call insurance verification.

    Given name + DOB + member_id, the system automatically identifies the payer,
    runs the eligibility check, and returns full VOB data — no manual payer selection.
    """
    first_name: str = Field(..., description="Patient first name")
    last_name: str = Field(..., description="Patient last name")
    date_of_birth: date = Field(..., description="Patient date of birth")
    member_id: str = Field(..., description="Insurance member ID")
    gender: Optional[str] = Field(None, description="M, F, or U")
    subscriber_relationship: Optional[str] = Field("self", description="self, spouse, child, etc.")
    # Optional: if you already know the payer, skip auto-identification
    payer_stedi_id: Optional[str] = Field(None, description="Known Stedi trading partner ID — skips auto-identification")
    payer_name: Optional[str] = Field(None, description="Known payer display name — used as label if stedi_id provided")
    # Optional: patient address state — improves BCBS disambiguation but not required
    state: Optional[str] = Field(None, max_length=2, description="Patient state (2-letter) — helps when member ID prefix is unknown")
    # Optional: if patient/policy already exist in DB, saves the check result
    patient_id: Optional[str] = Field(None, description="Existing patient UUID — if provided, check is saved to DB")
    policy_id: Optional[str] = Field(None, description="Existing policy UUID — if provided, updates this policy")
    # Optional: override facility info
    provider_npi: Optional[str] = Field(None, description="Override facility NPI")
    provider_name: Optional[str] = Field(None, description="Override facility name")


class SmartVerifyResponse(BaseModel):
    """
    Result from smart-verify. Contains full eligibility data plus payer identification metadata.
    """
    status: str  # "verified" | "payer_identified" | "not_found" | "error"
    identification_method: str  # "alpha_prefix" | "member_id_pattern" | "discovery" | "unknown"
    payer_name: Optional[str] = None
    payer_stedi_id: Optional[str] = None
    confidence: int = 0  # 0-100

    # Eligibility results (populated on status="verified")
    check_id: Optional[str] = None  # DB check UUID if saved
    is_active: Optional[bool] = None
    coverage_status: Optional[str] = None
    is_aso: Optional[bool] = None  # Self-insured trust plan; benefits live in SPD, not 271
    plan_name: Optional[str] = None
    plan_type: Optional[str] = None
    plan_begin_date: Optional[date] = None
    plan_end_date: Optional[date] = None
    group_number: Optional[str] = None
    group_name: Optional[str] = None
    subscriber_name: Optional[str] = None
    subscriber_member_id: Optional[str] = None

    # Financial summary
    ind_deductible_total: Optional[float] = None
    ind_deductible_met: Optional[float] = None
    ind_deductible_remaining: Optional[float] = None
    ind_oop_max: Optional[float] = None
    ind_oop_met: Optional[float] = None
    ind_oop_remaining: Optional[float] = None
    copay_amount: Optional[float] = None
    coinsurance_percent: Optional[float] = None

    # Behavioral health
    mh_copay: Optional[float] = None
    mh_coinsurance_percent: Optional[float] = None
    mh_inpatient_days_remaining: Optional[int] = None
    mh_outpatient_visits_remaining: Optional[int] = None
    sa_copay: Optional[float] = None
    sa_coinsurance_percent: Optional[float] = None
    sa_inpatient_days_remaining: Optional[int] = None
    sa_detox_days_remaining: Optional[int] = None

    # Payer contact
    payer_phone: Optional[str] = None
    prior_auth_required: Optional[bool] = None

    # Error info
    error_message: Optional[str] = None
    # Raw discovered coverages (when method="discovery" and no eligibility check possible)
    discovered_coverages: Optional[List[Dict[str, Any]]] = None

    # Per-benefit detail rows (in-network + out-of-network) so the UI can render
    # the In-Network and Out-of-Network tabs after a Smart Verify run, the same
    # way it does after a regular eligibility check.
    benefits: List["BenefitDetail"] = []

    # Out-of-network summary fields (mirrors EligibilityCheckResponse)
    ind_deductible_oon_total: Optional[float] = None
    ind_deductible_oon_remaining: Optional[float] = None
    ind_oop_oon_max: Optional[float] = None
    ind_oop_oon_remaining: Optional[float] = None
    copay_oon_amount: Optional[float] = None
    coinsurance_oon_percent: Optional[float] = None
    mh_copay_oon: Optional[float] = None
    mh_coinsurance_oon_percent: Optional[float] = None
    sa_copay_oon: Optional[float] = None
    sa_coinsurance_oon_percent: Optional[float] = None


# =============================================================================
# CODE REFERENCE SCHEMAS
# =============================================================================

class DiagnosisCodeInfo(BaseModel):
    """ICD-10 diagnosis code info"""
    code: str
    description: str


class ProcedureCodeInfo(BaseModel):
    """CPT/HCPCS procedure code info"""
    code: str
    description: str


class ServiceTypeCodeInfo(BaseModel):
    """Service type code info"""
    code: str
    description: str


class CodeReferenceResponse(BaseModel):
    """Reference data for codes"""
    diagnosis_codes: List[DiagnosisCodeInfo] = []
    procedure_codes: List[ProcedureCodeInfo] = []
    service_type_codes: List[ServiceTypeCodeInfo] = []


class EligibilitySummary(BaseModel):
    """Quick summary of eligibility for UI display"""
    is_active: bool
    coverage_status: str
    plan_name: Optional[str] = None
    plan_type: Optional[str] = None

    # Key financial summary
    ind_deductible_remaining: Optional[float] = None
    ind_oop_remaining: Optional[float] = None
    copay_amount: Optional[float] = None
    coinsurance_percent: Optional[int] = None

    # Mental health summary
    mh_copay: Optional[float] = None
    mh_coinsurance_percent: Optional[int] = None
    mh_inpatient_days_remaining: Optional[int] = None
    mh_outpatient_visits_remaining: Optional[int] = None

    # Substance abuse summary
    sa_copay: Optional[float] = None
    sa_coinsurance_percent: Optional[int] = None
    sa_inpatient_days_remaining: Optional[int] = None
    sa_detox_days_remaining: Optional[int] = None

    # Authorization
    prior_auth_required: Optional[bool] = None
    referral_required: Optional[bool] = None


class BenefitDetail(BaseModel):
    """Individual benefit line item"""
    id: str
    code: Optional[str] = None
    name: Optional[str] = None
    service_type_codes: Optional[List[str]] = None
    service_types: Optional[List[str]] = None
    coverage_level: Optional[str] = None
    is_in_network: Optional[bool] = None
    benefit_amount: Optional[float] = None
    benefit_percent: Optional[float] = None
    benefit_quantity: Optional[int] = None
    benefit_quantity_qualifier: Optional[str] = None
    time_qualifier: Optional[str] = None
    auth_or_cert_indicator: Optional[str] = None
    additional_info: Optional[List[str]] = None

    # Additional fields
    plan_coverage: Optional[str] = None
    insurance_type: Optional[str] = None
    description: Optional[str] = None
    message_text: Optional[str] = None
    benefits_date_info: Optional[Dict[str, Any]] = None

    # Related entity info
    entity_identifier: Optional[str] = None
    entity_name: Optional[str] = None
    entity_member_id: Optional[str] = None
    entity_phone: Optional[str] = None
    entity_url: Optional[str] = None

    class Config:
        from_attributes = True

    @field_validator('id', mode='before')
    @classmethod
    def convert_uuid_to_str(cls, v):
        if isinstance(v, UUID):
            return str(v)
        return v


class EligibilityCheckResponse(BaseModel):
    """Full eligibility check response"""
    id: str
    patient_id: str
    policy_id: str
    status: str
    error_code: Optional[str] = None
    error_message: Optional[str] = None

    # Provider/Facility info used in request (for network determination accuracy)
    provider_npi_used: Optional[str] = None  # If set, network status is facility-specific
    provider_name_used: Optional[str] = None
    provider_taxonomy_used: Optional[str] = None
    service_codes_used: Optional[List[str]] = None  # Service codes that were queried

    # Summary for quick display
    summary: Optional[EligibilitySummary] = None

    # Full coverage details
    is_active: Optional[bool] = None
    coverage_status: Optional[str] = None
    is_aso: Optional[bool] = None  # Self-insured trust plan; benefits live in SPD, not 271
    # Plan-status matcher outputs (ClickUp 86e12jq67). Resolve which planStatus[]
    # entry in the 271 corresponds to the entered policy, and surface other Active
    # plans the member has on file for agent follow-up.
    matched_plan_status: Optional[str] = None  # Active, Inactive, Mixed, Unknown
    matched_plan_details: Optional[str] = None  # planDetails string of matched entry
    other_active_plans: Optional[List[Dict[str, Any]]] = None  # [{plan_details, status, status_code, service_type_codes}]

    # Payer AAA rejection (e.g. code 75 "Subscriber/Insured Not Found"). When set,
    # coverage_status will be 'Payer Rejected' and the agent should re-check the
    # entered patient/policy details rather than treat the result as Unknown.
    payer_error_code: Optional[str] = None
    payer_error_description: Optional[str] = None
    payer_error_resolution: Optional[str] = None
    payer_error_location: Optional[str] = None  # 'top' | 'subscriber' | 'payer'
    payer_error_user_message: Optional[str] = None  # Short agent-facing label derived from code

    plan_name: Optional[str] = None
    plan_type: Optional[str] = None
    plan_begin_date: Optional[date] = None
    plan_end_date: Optional[date] = None

    # Subscriber info from response
    subscriber_name: Optional[str] = None
    subscriber_member_id: Optional[str] = None
    subscriber_group_number: Optional[str] = None
    subscriber_address: Optional[Dict[str, Any]] = None
    subscriber_dob_from_response: Optional[date] = None
    subscriber_gender_from_response: Optional[str] = None

    # Patient identity from BenPatient (authoritative — survives 271 omissions)
    patient_first_name: Optional[str] = None
    patient_last_name: Optional[str] = None
    patient_dob: Optional[date] = None
    patient_gender: Optional[str] = None

    # Dependent info
    dependent_name: Optional[str] = None
    dependent_relationship: Optional[str] = None
    dependent_dob_from_response: Optional[date] = None
    dependent_address: Optional[Dict[str, Any]] = None

    # Payer info from response
    payer_name_from_response: Optional[str] = None
    payer_id_from_response: Optional[str] = None
    payer_contact_info: Optional[Dict[str, Any]] = None

    # Additional plan details
    plan_number: Optional[str] = None
    group_number_from_response: Optional[str] = None
    group_name: Optional[str] = None
    plan_description: Optional[str] = None
    plan_network_id: Optional[str] = None
    plan_network_description: Optional[str] = None
    eligibility_begin_date: Optional[date] = None
    eligibility_end_date: Optional[date] = None

    # Deductibles (in-network)
    ind_deductible_total: Optional[float] = None
    ind_deductible_met: Optional[float] = None
    ind_deductible_remaining: Optional[float] = None
    fam_deductible_total: Optional[float] = None
    fam_deductible_met: Optional[float] = None
    fam_deductible_remaining: Optional[float] = None

    # Deductibles (out-of-network)
    ind_deductible_oon_total: Optional[float] = None
    ind_deductible_oon_met: Optional[float] = None
    ind_deductible_oon_remaining: Optional[float] = None
    fam_deductible_oon_total: Optional[float] = None
    fam_deductible_oon_met: Optional[float] = None
    fam_deductible_oon_remaining: Optional[float] = None

    # Out-of-pocket (in-network)
    ind_oop_max: Optional[float] = None
    ind_oop_met: Optional[float] = None
    ind_oop_remaining: Optional[float] = None
    fam_oop_max: Optional[float] = None
    fam_oop_met: Optional[float] = None
    fam_oop_remaining: Optional[float] = None

    # Out-of-pocket (out-of-network)
    ind_oop_oon_max: Optional[float] = None
    ind_oop_oon_met: Optional[float] = None
    ind_oop_oon_remaining: Optional[float] = None
    fam_oop_oon_max: Optional[float] = None
    fam_oop_oon_met: Optional[float] = None
    fam_oop_oon_remaining: Optional[float] = None

    # Copay/coinsurance (in-network)
    copay_amount: Optional[float] = None
    coinsurance_percent: Optional[int] = None

    # Copay/coinsurance (out-of-network)
    copay_oon_amount: Optional[float] = None
    coinsurance_oon_percent: Optional[int] = None

    # Mental health (in-network)
    mh_copay: Optional[float] = None
    mh_coinsurance_percent: Optional[int] = None
    mh_inpatient_days_allowed: Optional[int] = None
    mh_inpatient_days_used: Optional[int] = None
    mh_inpatient_days_remaining: Optional[int] = None
    mh_outpatient_visits_allowed: Optional[int] = None
    mh_outpatient_visits_used: Optional[int] = None
    mh_outpatient_visits_remaining: Optional[int] = None

    # Mental health (out-of-network)
    mh_copay_oon: Optional[float] = None
    mh_coinsurance_oon_percent: Optional[int] = None
    mh_inpatient_days_oon_allowed: Optional[int] = None
    mh_inpatient_days_oon_remaining: Optional[int] = None
    mh_outpatient_visits_oon_allowed: Optional[int] = None
    mh_outpatient_visits_oon_remaining: Optional[int] = None

    # Substance abuse (in-network)
    sa_copay: Optional[float] = None
    sa_coinsurance_percent: Optional[int] = None
    sa_inpatient_days_allowed: Optional[int] = None
    sa_inpatient_days_used: Optional[int] = None
    sa_inpatient_days_remaining: Optional[int] = None
    sa_detox_days_allowed: Optional[int] = None
    sa_detox_days_used: Optional[int] = None
    sa_detox_days_remaining: Optional[int] = None

    # Substance abuse (out-of-network)
    sa_copay_oon: Optional[float] = None
    sa_coinsurance_oon_percent: Optional[int] = None
    sa_inpatient_days_oon_allowed: Optional[int] = None
    sa_inpatient_days_oon_remaining: Optional[int] = None
    sa_detox_days_oon_allowed: Optional[int] = None
    sa_detox_days_oon_remaining: Optional[int] = None

    # Hospital/facility
    hospital_inpatient_copay: Optional[float] = None
    hospital_inpatient_coinsurance: Optional[int] = None
    hospital_outpatient_copay: Optional[float] = None
    hospital_outpatient_coinsurance: Optional[int] = None
    urgent_care_copay: Optional[float] = None
    er_copay: Optional[float] = None

    # Pharmacy
    pharmacy_deductible: Optional[float] = None
    pharmacy_deductible_remaining: Optional[float] = None
    rx_generic_copay: Optional[float] = None
    rx_brand_copay: Optional[float] = None
    rx_specialty_copay: Optional[float] = None
    rx_mail_order_copay: Optional[float] = None
    pbm_name: Optional[str] = None
    pbm_phone: Optional[str] = None
    pbm_member_id: Optional[str] = None
    drug_formulary_number: Optional[str] = None

    # Administered by (BlueCard / delegated plan administrator)
    administered_by_name: Optional[str] = None
    administered_by_id: Optional[str] = None

    # Carve-outs
    mh_carveout_name: Optional[str] = None
    mh_carveout_phone: Optional[str] = None
    mh_carveout_member_id: Optional[str] = None
    sa_carveout_name: Optional[str] = None
    sa_carveout_phone: Optional[str] = None
    sa_carveout_member_id: Optional[str] = None

    # Lifetime/annual limits
    lifetime_max: Optional[float] = None
    lifetime_remaining: Optional[float] = None
    annual_benefit_max: Optional[float] = None
    annual_benefit_remaining: Optional[float] = None

    # Residential/PHP/IOP
    residential_days_allowed: Optional[int] = None
    residential_days_used: Optional[int] = None
    residential_days_remaining: Optional[int] = None
    residential_copay: Optional[float] = None
    residential_coinsurance: Optional[int] = None
    php_days_allowed: Optional[int] = None
    php_days_remaining: Optional[int] = None
    php_copay: Optional[float] = None
    iop_days_allowed: Optional[int] = None
    iop_days_remaining: Optional[int] = None
    iop_copay: Optional[float] = None

    # Medicare/Medicaid
    medicare_part: Optional[str] = None
    medicare_mbi: Optional[str] = None
    medicaid_recipient_id: Optional[str] = None
    is_medicare: Optional[bool] = None
    is_medicaid: Optional[bool] = None
    is_managed_care: Optional[bool] = None

    # COB
    cob_indicator: Optional[str] = None
    other_insurance_info: Optional[Dict[str, Any]] = None

    # Authorization
    prior_auth_required: Optional[bool] = None
    prior_auth_phone: Optional[str] = None
    referral_required: Optional[bool] = None

    # Payer notes
    payer_notes: Optional[str] = None

    # Provider-affiliation status (HMO/EPO non-affiliated-provider banner)
    provider_affiliation_status: Optional[str] = None  # "affiliated" | "non_affiliated"
    plan_is_hmo_like: Optional[bool] = None
    non_affiliated_remap_applied: Optional[bool] = None

    # Detailed benefits (from ben_benefits table)
    benefits: List[BenefitDetail] = []

    # Timestamps
    created_at: datetime
    response_received_at: Optional[datetime] = None

    # Stedi tracking
    stedi_eligibility_search_id: Optional[str] = None

    # Internal placement-friendliness ranking (rep_admin only). NULL = unranked.
    policy_ranking: Optional[str] = None  # tier_1..tier_5

    class Config:
        from_attributes = True

    @field_validator('id', 'patient_id', 'policy_id', mode='before')
    @classmethod
    def convert_uuid_to_str(cls, v):
        if isinstance(v, UUID):
            return str(v)
        return v


class EligibilityCheckListItem(BaseModel):
    """Eligibility check list item (for history view)"""
    id: str
    patient_id: str
    policy_id: str
    patient_name: str  # Computed: "Last, First"
    payer_name: str
    member_id: str
    status: str
    is_active: Optional[bool] = None
    coverage_status: Optional[str] = None
    is_aso: Optional[bool] = None  # Self-insured trust plan flag for list filter
    created_at: datetime
    # New fields for enhanced list view
    plan_type: Optional[str] = None  # PPO, HMO, etc.
    facility_name: Optional[str] = None  # provider_name_used
    verified_by_name: Optional[str] = None  # User full name who ran the check
    verified_by_id: Optional[str] = None  # User ID who ran the check
    patient_state: Optional[str] = None  # Patient state for filtering
    policy_ranking: Optional[str] = None  # tier_1..tier_5, NULL = unranked

    @field_validator('id', 'patient_id', 'policy_id', 'verified_by_id', mode='before')
    @classmethod
    def convert_uuid_to_str(cls, v):
        if isinstance(v, UUID):
            return str(v)
        return v


class EligibilityCheckListResponse(BaseModel):
    """List of eligibility checks"""
    checks: List[EligibilityCheckListItem]
    total: int
    page: int
    page_size: int


# =============================================================================
# STEDI API SCHEMAS (for internal use)
# =============================================================================

class StediProviderInfo(BaseModel):
    """Provider info for Stedi request"""
    organizationName: str
    npi: str


class StediSubscriberInfo(BaseModel):
    """Subscriber info for Stedi request"""
    memberId: str
    firstName: str
    lastName: str
    dateOfBirth: str  # YYYYMMDD format
    gender: Optional[str] = None


class StediDependentInfo(BaseModel):
    """Dependent info for Stedi request"""
    firstName: str
    lastName: str
    dateOfBirth: str  # YYYYMMDD format
    gender: Optional[str] = None


class StediEncounterInfo(BaseModel):
    """Encounter info for Stedi request"""
    beginningDateOfService: Optional[str] = None  # YYYYMMDD
    endDateOfService: Optional[str] = None  # YYYYMMDD
    serviceTypeCodes: List[str] = ["30"]


class StediEligibilityRequest(BaseModel):
    """Full Stedi eligibility request payload"""
    controlNumber: str
    tradingPartnerServiceId: str  # Payer ID
    provider: StediProviderInfo
    subscriber: StediSubscriberInfo
    dependents: Optional[List[StediDependentInfo]] = None
    encounter: Optional[StediEncounterInfo] = None


# =============================================================================
# HISTORY/AUDIT SCHEMAS
# =============================================================================

class CheckHistoryItem(BaseModel):
    """Eligibility check history entry"""
    id: str
    check_id: str
    action: str
    performed_by: Optional[str] = None
    details: Optional[Dict[str, Any]] = None
    created_at: datetime

    class Config:
        from_attributes = True

    @field_validator('id', 'check_id', 'performed_by', mode='before')
    @classmethod
    def convert_uuid_to_str(cls, v):
        if isinstance(v, UUID):
            return str(v)
        return v


# =============================================================================
# TEAM FEATURE SCHEMAS
# =============================================================================

class CheckNoteCreate(BaseModel):
    """Create a new note on an eligibility check"""
    content: str = Field(..., min_length=1, description="Note content")
    note_type: str = Field("comment", description="Note type: comment, system, alert, resolution")
    is_pinned: bool = Field(False, description="Pin this note to the top")
    parent_note_id: Optional[str] = Field(None, description="Parent note ID for replies")


class CheckNoteUpdate(BaseModel):
    """Update an existing note"""
    content: Optional[str] = Field(None, min_length=1)
    is_pinned: Optional[bool] = None


class CheckNoteResponse(BaseModel):
    """Note response model"""
    id: str
    check_id: str
    user_id: Optional[int] = None
    user_name: Optional[str] = None  # Populated from user relationship
    content: str
    note_type: str
    is_pinned: bool
    parent_note_id: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class CheckAssignmentUpdate(BaseModel):
    """Update check assignment and workflow"""
    assigned_to: Optional[str] = Field(None, description="User ID to assign to")
    priority: Optional[str] = Field(None, description="Priority: urgent, high, normal, low")
    workflow_status: Optional[str] = Field(None, description="Status: new, in_review, pending_auth, approved, denied, completed")
    tags: Optional[List[str]] = Field(None, description="Tags for categorization")
    due_date: Optional[date] = Field(None, description="Due date for follow-up")
    internal_notes: Optional[str] = Field(None, description="Internal notes")


class TeamMemberInfo(BaseModel):
    """Basic team member info for assignment dropdowns"""
    id: str
    full_name: Optional[str] = None
    email: str

    class Config:
        from_attributes = True


class CheckTeamInfo(BaseModel):
    """Team-related info for a check"""
    assigned_to: Optional[str] = None
    assignee_name: Optional[str] = None
    priority: str = "normal"
    workflow_status: str = "new"
    tags: List[str] = []
    due_date: Optional[date] = None
    internal_notes: Optional[str] = None
    notes_count: int = 0
    last_activity_at: Optional[datetime] = None

    class Config:
        from_attributes = True


# =============================================================================
# DASHBOARD ANALYTICS SCHEMAS
# =============================================================================

class DashboardSummary(BaseModel):
    """Summary KPIs for the dashboard"""
    total_patients: int = Field(..., description="Total number of patients")
    total_vobs: int = Field(..., description="Total number of VOBs (all time)")
    total_facilities: int = Field(..., description="Total unique facilities")
    active_coverage_rate: float = Field(..., description="Percentage of active coverage")
    total_vobs_period: int = Field(..., description="VOBs within selected date range")

    # Period comparison (vs previous period)
    vobs_previous_period: int = Field(0, description="VOBs in previous equivalent period")
    vobs_change_percent: Optional[float] = Field(None, description="Percent change vs previous period")
    patients_previous_period: int = Field(0, description="New patients in previous period")
    patients_change_percent: Optional[float] = Field(None, description="Percent change in new patients")

    # Success/Error metrics
    success_count: int = Field(0, description="Successful VOB checks in period")
    error_count: int = Field(0, description="Failed VOB checks in period")
    success_rate: float = Field(0.0, description="Success rate percentage")

    # Processing time
    avg_processing_time_seconds: Optional[float] = Field(None, description="Average processing time in seconds")


class VOBsByDay(BaseModel):
    """VOBs count by day"""
    date: str = Field(..., description="Date in YYYY-MM-DD format")
    count: int = Field(..., description="Number of VOBs on this day")


class VOBsByState(BaseModel):
    """VOBs count by state"""
    state: str = Field(..., description="Two-letter state code")
    state_name: str = Field(..., description="Full state name")
    count: int = Field(..., description="Number of VOBs from this state")


class PayerCount(BaseModel):
    """Payer VOB count"""
    payer_name: str = Field(..., description="Insurance payer name")
    count: int = Field(..., description="Number of VOBs for this payer")


class PlanTypeCount(BaseModel):
    """Plan type distribution"""
    plan_type: str = Field(..., description="Plan type (PPO, HMO, etc.)")
    count: int = Field(..., description="Number of VOBs with this plan type")


class InsuranceTypeCount(BaseModel):
    """Insurance type distribution"""
    insurance_type: str = Field(..., description="Insurance type (Commercial, Medicare, etc.)")
    count: int = Field(..., description="Number of VOBs of this type")


class WorkflowStatusCount(BaseModel):
    """Workflow status distribution"""
    status: str = Field(..., description="Workflow status")
    count: int = Field(..., description="Number of VOBs in this status")


class PriorityCount(BaseModel):
    """Priority distribution"""
    priority: str = Field(..., description="Priority level")
    count: int = Field(..., description="Number of VOBs with this priority")


class PayerDenialRate(BaseModel):
    """Denial rate by payer"""
    payer_name: str = Field(..., description="Insurance payer name")
    total_vobs: int = Field(..., description="Total VOBs for this payer")
    active_count: int = Field(..., description="Active coverage count")
    inactive_count: int = Field(..., description="Inactive/denied coverage count")
    denial_rate: float = Field(..., description="Denial/inactive rate percentage")


class BENDashboardResponse(BaseModel):
    """Complete dashboard analytics response"""
    summary: DashboardSummary
    vobs_by_day: List[VOBsByDay]
    vobs_by_state: List[VOBsByState]
    top_payers: List[PayerCount]
    plan_types: List[PlanTypeCount]
    insurance_types: List[InsuranceTypeCount]
    workflow_status: List[WorkflowStatusCount]
    priority_distribution: List[PriorityCount]
    payer_denial_rates: List[PayerDenialRate] = Field(default=[], description="Denial rates by payer")


# Forward reference resolution
PatientWithPolicies.model_rebuild()
