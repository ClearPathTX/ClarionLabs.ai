"""
B.E.N. (Benefits Eligibility Navigator) API Routes

FastAPI endpoints for insurance eligibility verification using Stedi.
"""

from fastapi import APIRouter, HTTPException, status, Depends, Query
from sqlalchemy.orm import Session
from typing import List, Optional
from datetime import datetime, date
import uuid
from loguru import logger

from app.db.session import get_marketing_db, set_rls_context
from app.models.sqlalchemy_models import (
    BenPayer,
    BenPatient,
    BenInsurancePolicy,
    BenEligibilityCheck,
    BenBenefit,
    BenCheckHistory,
    BenCheckNote,
    User,
    Organization,
    OrganizationMember,
    CRMEnhancement,  # For VOB sync to CRM
)
from app.core.security import get_current_user_optional, get_current_organization, OrganizationContext
from app.models.ben_schemas import (
    PayerResponse,
    PayerListResponse,
    PatientCreate,
    PatientUpdate,
    PatientResponse,
    PatientWithPolicies,
    InsurancePolicyCreate,
    InsurancePolicyUpdate,
    InsurancePolicyResponse,
    EligibilityCheckRequest,
    EligibilityCheckResponse,
    EligibilityCheckListItem,
    EligibilityCheckListResponse,
    EligibilitySummary,
    BenefitDetail,
    CheckHistoryItem,
    # New schemas for batch and discovery
    BatchEligibilityRequest,
    BatchEligibilityResponse,
    BatchStatusResponse,
    InsuranceDiscoveryRequest,
    InsuranceDiscoveryResponse,
    DiscoveredCoverage,
    CodeReferenceResponse,
    DiagnosisCodeInfo,
    ProcedureCodeInfo,
    ServiceTypeCodeInfo,
    # Team feature schemas
    CheckNoteCreate,
    CheckNoteUpdate,
    CheckNoteResponse,
    CheckAssignmentUpdate,
    TeamMemberInfo,
    CheckTeamInfo,
)
from app.services.stedi_service import stedi_service
from app.services.smart_payer_service import get_smart_payer_service


router = APIRouter(prefix="/ben", tags=["B.E.N. Insurance Verification"])


def _get_org_facility_info(db: Session, user_id: int) -> dict:
    """Get facility info from user's Organization (Phase 7: moved from User model)."""
    membership = db.query(OrganizationMember).filter(
        OrganizationMember.user_id == user_id,
        OrganizationMember.status == 'active'
    ).first()
    if not membership:
        return {"name": None, "npi": None, "taxonomy": None, "service_codes": None}
    org = db.query(Organization).filter(Organization.id == membership.organization_id).first()
    if not org:
        return {"name": None, "npi": None, "taxonomy": None, "service_codes": None}
    return {
        "name": org.name,
        "npi": org.npi,
        "taxonomy": org.taxonomy_code,
        "service_codes": (org.settings or {}).get('facility_service_codes'),
    }


# =============================================================================
# SMART PAYER SEARCH ENDPOINTS
# =============================================================================

@router.get("/payers/search")
async def search_payers(
    q: str = Query(..., min_length=1, description="Search query (e.g., 'Blue Shield', 'Aetna')"),
    state: Optional[str] = Query(None, max_length=2, description="Patient state (2-letter code)"),
    member_id: Optional[str] = Query(None, description="Member ID (helps identify payer)"),
    limit: int = Query(10, ge=1, le=50, description="Max results"),
):
    """
    Smart payer search - type 'Blue Shield' and get the right payer.

    Returns payers matching the search, prioritized by:
    - Exact name/alias match
    - State-specific payers (if state provided)
    - Member ID pattern match (if member_id provided)
    """
    service = get_smart_payer_service()
    payers = service.search_payers(q, state=state, member_id=member_id, limit=limit)

    return {
        "payers": [
            {
                "id": p.id,
                "name": p.name,
                "states": p.states,
                "aliases": p.aliases[:3],  # First 3 aliases for display
            }
            for p in payers
        ],
        "total": len(payers),
        "query": q,
        "state_filter": state,
    }


@router.get("/payers/for-state/{state}")
async def get_payers_for_state(
    state: str,
):
    """
    Get all payers that operate in a specific state.

    Useful for populating payer dropdown based on patient's state.
    """
    if len(state) != 2:
        raise HTTPException(status_code=400, detail="State must be 2-letter code")

    service = get_smart_payer_service()
    payers = service.get_payers_for_state(state)

    return {
        "payers": [
            {
                "id": p.id,
                "name": p.name,
                "is_state_specific": state.upper() in p.states,
            }
            for p in payers
        ],
        "total": len(payers),
        "state": state.upper(),
    }


@router.get("/payers/suggest-by-member-id")
async def suggest_payers_by_member_id(
    member_id: str = Query(..., min_length=3, description="Member ID to analyze"),
):
    """
    Suggest payers based on member ID pattern.

    Some payers have distinctive member ID formats:
    - Aetna: Often starts with 'W'
    - UHC: Often starts with 'U' or 9 digits
    - Medicare MBI: Specific format
    """
    service = get_smart_payer_service()
    payers = service.suggest_payers_for_member_id(member_id)

    return {
        "payers": [
            {
                "id": p.id,
                "name": p.name,
            }
            for p in payers
        ],
        "total": len(payers),
        "member_id": member_id,
        "note": "These payers have member ID patterns matching your input" if payers else "No pattern match found - please select payer manually",
    }


@router.get("/payers/all")
async def get_all_smart_payers():
    """
    Get all payers from the smart payer database.

    Use this instead of /payers for the complete payer list with search capabilities.
    """
    service = get_smart_payer_service()
    payers = service.get_all_payers()

    return {
        "payers": [
            {
                "id": p.id,
                "name": p.name,
                "states": p.states,
            }
            for p in payers
        ],
        "total": len(payers),
    }


# =============================================================================
# LEGACY PAYER ENDPOINTS (Database-backed)
# =============================================================================

@router.get("/payers", response_model=PayerListResponse)
async def list_payers(
    db: Session = Depends(get_marketing_db),
    eligibility_only: bool = Query(True, description="Only show payers that support eligibility checks"),
):
    """
    Get list of supported insurance payers from database.

    NOTE: Prefer /payers/search or /payers/all for smart matching.
    """
    query = db.query(BenPayer)
    if eligibility_only:
        query = query.filter(BenPayer.eligibility_supported == True)

    payers = query.order_by(BenPayer.name).all()

    return PayerListResponse(
        payers=[PayerResponse.model_validate(p) for p in payers],
        total=len(payers),
    )


@router.get("/payers/{payer_id}", response_model=PayerResponse)
async def get_payer(
    payer_id: str,
    db: Session = Depends(get_marketing_db),
):
    """
    Get a specific payer by ID.
    """
    payer = db.query(BenPayer).filter(BenPayer.id == payer_id).first()
    if not payer:
        raise HTTPException(status_code=404, detail=f"Payer {payer_id} not found")

    return PayerResponse.model_validate(payer)


# =============================================================================
# PATIENT ENDPOINTS
# =============================================================================

@router.post("/patients", response_model=PatientResponse, status_code=status.HTTP_201_CREATED)
async def create_patient(
    patient: PatientCreate,
    db: Session = Depends(get_marketing_db),
):
    """
    Create a new patient record.
    """
    db_patient = BenPatient(
        id=str(uuid.uuid4()),
        lead_id=patient.lead_id,
        first_name=patient.first_name,
        last_name=patient.last_name,
        date_of_birth=patient.date_of_birth,
        gender=patient.gender,
        ssn_last_four=patient.ssn_last_four,
        phone=patient.phone,
        email=patient.email,
        address_line1=patient.address_line1,
        address_line2=patient.address_line2,
        city=patient.city,
        state=patient.state,
        zip_code=patient.zip_code,
    )

    db.add(db_patient)
    db.commit()
    db.refresh(db_patient)

    logger.info(f"Created patient: {db_patient.id} - {db_patient.last_name}, {db_patient.first_name}")

    return PatientResponse.model_validate(db_patient)


@router.get("/patients", response_model=List[PatientResponse])
async def list_patients(
    db: Session = Depends(get_marketing_db),
    search: Optional[str] = Query(None, description="Search by name"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    """
    List patients with optional search.
    """
    query = db.query(BenPatient)

    if search:
        search_term = f"%{search}%"
        query = query.filter(
            (BenPatient.first_name.ilike(search_term)) |
            (BenPatient.last_name.ilike(search_term))
        )

    patients = query.order_by(BenPatient.last_name, BenPatient.first_name).offset(offset).limit(limit).all()

    return [PatientResponse.model_validate(p) for p in patients]


@router.get("/patients/{patient_id}", response_model=PatientWithPolicies)
async def get_patient(
    patient_id: str,
    db: Session = Depends(get_marketing_db),
):
    """
    Get a patient with their insurance policies.
    """
    patient = db.query(BenPatient).filter(BenPatient.id == patient_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail=f"Patient {patient_id} not found")

    # Build response with policies
    response = PatientWithPolicies.model_validate(patient)
    response.policies = [InsurancePolicyResponse.model_validate(p) for p in patient.policies]

    return response


@router.patch("/patients/{patient_id}", response_model=PatientResponse)
async def update_patient(
    patient_id: str,
    patient_update: PatientUpdate,
    db: Session = Depends(get_marketing_db),
):
    """
    Update a patient record.
    """
    patient = db.query(BenPatient).filter(BenPatient.id == patient_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail=f"Patient {patient_id} not found")

    update_data = patient_update.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(patient, field, value)

    patient.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(patient)

    return PatientResponse.model_validate(patient)


@router.delete("/patients/{patient_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_patient(
    patient_id: str,
    db: Session = Depends(get_marketing_db),
):
    """
    Delete a patient and all associated records.
    """
    patient = db.query(BenPatient).filter(BenPatient.id == patient_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail=f"Patient {patient_id} not found")

    db.delete(patient)
    db.commit()

    logger.info(f"Deleted patient: {patient_id}")


# =============================================================================
# INSURANCE POLICY ENDPOINTS
# =============================================================================

@router.post("/policies", response_model=InsurancePolicyResponse, status_code=status.HTTP_201_CREATED)
async def create_policy(
    policy: InsurancePolicyCreate,
    db: Session = Depends(get_marketing_db),
):
    """
    Add an insurance policy to a patient.
    """
    # Verify patient exists
    patient = db.query(BenPatient).filter(BenPatient.id == policy.patient_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail=f"Patient {policy.patient_id} not found")

    db_policy = BenInsurancePolicy(
        id=str(uuid.uuid4()),
        patient_id=policy.patient_id,
        payer_id=policy.payer_id,
        payer_name=policy.payer_name,
        member_id=policy.member_id,
        group_number=policy.group_number,
        plan_name=policy.plan_name,
        plan_type=policy.plan_type,
        subscriber_relationship=policy.subscriber_relationship,
        subscriber_first_name=policy.subscriber_first_name,
        subscriber_last_name=policy.subscriber_last_name,
        subscriber_dob=policy.subscriber_dob,
        policy_start_date=policy.policy_start_date,
        policy_end_date=policy.policy_end_date,
        is_primary=policy.is_primary,
    )

    db.add(db_policy)
    db.commit()
    db.refresh(db_policy)

    logger.info(f"Created policy: {db_policy.id} for patient {policy.patient_id}")

    return InsurancePolicyResponse.model_validate(db_policy)


@router.get("/policies/{policy_id}", response_model=InsurancePolicyResponse)
async def get_policy(
    policy_id: str,
    db: Session = Depends(get_marketing_db),
):
    """
    Get a specific insurance policy.
    """
    policy = db.query(BenInsurancePolicy).filter(BenInsurancePolicy.id == policy_id).first()
    if not policy:
        raise HTTPException(status_code=404, detail=f"Policy {policy_id} not found")

    return InsurancePolicyResponse.model_validate(policy)


@router.patch("/policies/{policy_id}", response_model=InsurancePolicyResponse)
async def update_policy(
    policy_id: str,
    policy_update: InsurancePolicyUpdate,
    db: Session = Depends(get_marketing_db),
):
    """
    Update an insurance policy.
    """
    policy = db.query(BenInsurancePolicy).filter(BenInsurancePolicy.id == policy_id).first()
    if not policy:
        raise HTTPException(status_code=404, detail=f"Policy {policy_id} not found")

    update_data = policy_update.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(policy, field, value)

    policy.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(policy)

    return InsurancePolicyResponse.model_validate(policy)


@router.delete("/policies/{policy_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_policy(
    policy_id: str,
    db: Session = Depends(get_marketing_db),
):
    """
    Delete an insurance policy.
    """
    policy = db.query(BenInsurancePolicy).filter(BenInsurancePolicy.id == policy_id).first()
    if not policy:
        raise HTTPException(status_code=404, detail=f"Policy {policy_id} not found")

    db.delete(policy)
    db.commit()

    logger.info(f"Deleted policy: {policy_id}")


# =============================================================================
# ELIGIBILITY CHECK ENDPOINTS
# =============================================================================

@router.post("/eligibility/check", response_model=EligibilityCheckResponse)
async def check_eligibility(
    request: EligibilityCheckRequest,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    current_user: Optional[User] = Depends(get_current_user_optional),
):
    """
    Perform an insurance eligibility check via Stedi.

    This endpoint:
    1. Looks up patient and policy info
    2. Calls Stedi API for 270/271 eligibility check (using user's facility NPI if configured)
    3. Parses response and extracts benefits
    4. Stores results in database
    5. Returns structured eligibility data

    If the user has configured their facility settings (NPI, name, taxonomy),
    those will be used in the eligibility request for accurate network status.
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    # Get patient
    patient = db.query(BenPatient).filter(BenPatient.id == request.patient_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail=f"Patient {request.patient_id} not found")

    # Get policy
    policy = db.query(BenInsurancePolicy).filter(BenInsurancePolicy.id == request.policy_id).first()
    if not policy:
        raise HTTPException(status_code=404, detail=f"Policy {request.policy_id} not found")

    # Verify policy belongs to patient
    if policy.patient_id != patient.id:
        raise HTTPException(status_code=400, detail="Policy does not belong to this patient")

    # Get facility info from user's Organization (Phase 7: moved from User model)
    provider_name = None
    provider_npi = None
    provider_taxonomy = None
    facility_service_codes = None
    if current_user:
        facility_info = _get_org_facility_info(db, current_user.id)
        provider_name = facility_info["name"]
        provider_npi = facility_info["npi"]
        provider_taxonomy = facility_info["taxonomy"]
        facility_service_codes = facility_info["service_codes"]

    # Determine which service type codes to use:
    # 1. Use request.service_type_codes if explicitly provided
    # 2. Otherwise use user's configured facility_service_codes
    # 3. Fall back to Stedi's default behavioral health codes
    service_codes_to_use = request.service_type_codes
    if not service_codes_to_use and facility_service_codes:
        service_codes_to_use = facility_service_codes
        logger.info(f"Using facility's configured service codes: {service_codes_to_use}")

    # Create eligibility check record (include provider info used)
    check_id = str(uuid.uuid4())
    db_check = BenEligibilityCheck(
        id=check_id,
        patient_id=patient.id,
        policy_id=policy.id,
        service_type_codes=service_codes_to_use,
        date_of_service=request.date_of_service,
        status="pending",
        # Track which facility NPI was used for network determination
        provider_npi_used=provider_npi,
        provider_name_used=provider_name,
        provider_taxonomy_used=provider_taxonomy,
    )
    db.add(db_check)
    db.commit()

    logger.info(f"Starting eligibility check: {check_id} for patient {patient.id}, payer {policy.payer_name}, provider_npi={provider_npi or 'NOT SET'}")

    try:
        # Call Stedi API with user's facility info
        request_payload, response_payload = await stedi_service.check_eligibility(
            payer_id=policy.payer_id or policy.payer_name.upper().replace(" ", "_"),
            member_id=policy.member_id,
            first_name=patient.first_name,
            last_name=patient.last_name,
            date_of_birth=patient.date_of_birth,
            gender=patient.gender,
            service_type_codes=service_codes_to_use,
            date_of_service=request.date_of_service,
            subscriber_first_name=policy.subscriber_first_name,
            subscriber_last_name=policy.subscriber_last_name,
            subscriber_dob=policy.subscriber_dob,
            subscriber_relationship=policy.subscriber_relationship,
            # User's facility info for accurate network status
            provider_name=provider_name,
            provider_npi=provider_npi,
            provider_taxonomy=provider_taxonomy,
        )

        # Parse response
        parsed = stedi_service.parse_response(response_payload)

        # Extract benefits
        benefits = stedi_service.extract_benefits(response_payload)

        # Build summary JSON
        summary_json = stedi_service.build_summary_json(parsed)

        # Update check record
        db_check.request_payload = request_payload
        db_check.response_payload = response_payload
        db_check.status = "success" if parsed.get("status") == "success" else "error"
        db_check.response_received_at = datetime.utcnow()

        # Set Stedi IDs
        db_check.stedi_eligibility_search_id = parsed.get("stedi_eligibility_search_id")
        db_check.stedi_trace_id = parsed.get("stedi_trace_id")

        # Set summary fields
        db_check.is_active = parsed.get("is_active")
        db_check.coverage_status = parsed.get("coverage_status")
        db_check.plan_name = parsed.get("plan_name")
        db_check.plan_type = parsed.get("plan_type")
        db_check.plan_begin_date = parsed.get("plan_begin_date")
        db_check.plan_end_date = parsed.get("plan_end_date")

        # Subscriber info from response
        db_check.subscriber_name = parsed.get("subscriber_name")
        db_check.subscriber_member_id = parsed.get("subscriber_member_id")
        db_check.subscriber_group_number = parsed.get("subscriber_group_number")
        db_check.subscriber_address = parsed.get("subscriber_address")
        db_check.subscriber_dob_from_response = parsed.get("subscriber_dob_from_response")
        db_check.subscriber_gender_from_response = parsed.get("subscriber_gender_from_response")

        # Dependent info
        db_check.dependent_name = parsed.get("dependent_name")
        db_check.dependent_relationship = parsed.get("dependent_relationship")
        db_check.dependent_dob_from_response = parsed.get("dependent_dob_from_response")

        # Payer info from response
        db_check.payer_name_from_response = parsed.get("payer_name_from_response")
        db_check.payer_id_from_response = parsed.get("payer_id_from_response")
        db_check.payer_contact_info = parsed.get("payer_contact_info")

        # Additional plan details
        db_check.plan_number = parsed.get("plan_number")
        db_check.group_number_from_response = parsed.get("group_number_from_response")
        db_check.group_name = parsed.get("group_name")
        db_check.plan_description = parsed.get("plan_description")
        db_check.plan_network_id = parsed.get("plan_network_id")
        db_check.plan_network_description = parsed.get("plan_network_description")
        db_check.eligibility_begin_date = parsed.get("eligibility_begin_date")
        db_check.eligibility_end_date = parsed.get("eligibility_end_date")

        db_check.ind_deductible_total = parsed.get("ind_deductible_total")
        db_check.ind_deductible_met = parsed.get("ind_deductible_met")
        db_check.ind_deductible_remaining = parsed.get("ind_deductible_remaining")
        db_check.fam_deductible_total = parsed.get("fam_deductible_total")
        db_check.fam_deductible_met = parsed.get("fam_deductible_met")
        db_check.fam_deductible_remaining = parsed.get("fam_deductible_remaining")

        db_check.ind_oop_max = parsed.get("ind_oop_max")
        db_check.ind_oop_met = parsed.get("ind_oop_met")
        db_check.ind_oop_remaining = parsed.get("ind_oop_remaining")
        db_check.fam_oop_max = parsed.get("fam_oop_max")
        db_check.fam_oop_met = parsed.get("fam_oop_met")
        db_check.fam_oop_remaining = parsed.get("fam_oop_remaining")

        db_check.copay_amount = parsed.get("copay_amount")
        db_check.coinsurance_percent = parsed.get("coinsurance_percent")

        db_check.mh_copay = parsed.get("mh_copay")
        db_check.mh_coinsurance_percent = parsed.get("mh_coinsurance_percent")
        db_check.mh_inpatient_days_allowed = parsed.get("mh_inpatient_days_allowed")
        db_check.mh_inpatient_days_used = parsed.get("mh_inpatient_days_used")
        db_check.mh_inpatient_days_remaining = parsed.get("mh_inpatient_days_remaining")
        db_check.mh_outpatient_visits_allowed = parsed.get("mh_outpatient_visits_allowed")
        db_check.mh_outpatient_visits_used = parsed.get("mh_outpatient_visits_used")
        db_check.mh_outpatient_visits_remaining = parsed.get("mh_outpatient_visits_remaining")

        db_check.sa_copay = parsed.get("sa_copay")
        db_check.sa_coinsurance_percent = parsed.get("sa_coinsurance_percent")
        db_check.sa_inpatient_days_allowed = parsed.get("sa_inpatient_days_allowed")
        db_check.sa_inpatient_days_used = parsed.get("sa_inpatient_days_used")
        db_check.sa_inpatient_days_remaining = parsed.get("sa_inpatient_days_remaining")
        db_check.sa_detox_days_allowed = parsed.get("sa_detox_days_allowed")
        db_check.sa_detox_days_used = parsed.get("sa_detox_days_used")
        db_check.sa_detox_days_remaining = parsed.get("sa_detox_days_remaining")

        # Out-of-network deductibles
        db_check.ind_deductible_oon_total = parsed.get("ind_deductible_oon_total")
        db_check.ind_deductible_oon_met = parsed.get("ind_deductible_oon_met")
        db_check.ind_deductible_oon_remaining = parsed.get("ind_deductible_oon_remaining")
        db_check.fam_deductible_oon_total = parsed.get("fam_deductible_oon_total")
        db_check.fam_deductible_oon_met = parsed.get("fam_deductible_oon_met")
        db_check.fam_deductible_oon_remaining = parsed.get("fam_deductible_oon_remaining")

        # Out-of-network OOP
        db_check.ind_oop_oon_max = parsed.get("ind_oop_oon_max")
        db_check.ind_oop_oon_met = parsed.get("ind_oop_oon_met")
        db_check.ind_oop_oon_remaining = parsed.get("ind_oop_oon_remaining")
        db_check.fam_oop_oon_max = parsed.get("fam_oop_oon_max")
        db_check.fam_oop_oon_met = parsed.get("fam_oop_oon_met")
        db_check.fam_oop_oon_remaining = parsed.get("fam_oop_oon_remaining")

        # Out-of-network copay/coinsurance
        db_check.copay_oon_amount = parsed.get("copay_oon_amount")
        db_check.coinsurance_oon_percent = parsed.get("coinsurance_oon_percent")
        db_check.mh_copay_oon = parsed.get("mh_copay_oon")
        db_check.mh_coinsurance_oon_percent = parsed.get("mh_coinsurance_oon_percent")
        db_check.sa_copay_oon = parsed.get("sa_copay_oon")
        db_check.sa_coinsurance_oon_percent = parsed.get("sa_coinsurance_oon_percent")

        # OON day/visit limits
        db_check.mh_inpatient_days_oon_allowed = parsed.get("mh_inpatient_days_oon_allowed")
        db_check.mh_inpatient_days_oon_remaining = parsed.get("mh_inpatient_days_oon_remaining")
        db_check.mh_outpatient_visits_oon_allowed = parsed.get("mh_outpatient_visits_oon_allowed")
        db_check.mh_outpatient_visits_oon_remaining = parsed.get("mh_outpatient_visits_oon_remaining")
        db_check.sa_inpatient_days_oon_allowed = parsed.get("sa_inpatient_days_oon_allowed")
        db_check.sa_inpatient_days_oon_remaining = parsed.get("sa_inpatient_days_oon_remaining")
        db_check.sa_detox_days_oon_allowed = parsed.get("sa_detox_days_oon_allowed")
        db_check.sa_detox_days_oon_remaining = parsed.get("sa_detox_days_oon_remaining")

        # Hospital/facility copays
        db_check.hospital_inpatient_copay = parsed.get("hospital_inpatient_copay")
        db_check.hospital_inpatient_coinsurance = parsed.get("hospital_inpatient_coinsurance")
        db_check.hospital_outpatient_copay = parsed.get("hospital_outpatient_copay")
        db_check.hospital_outpatient_coinsurance = parsed.get("hospital_outpatient_coinsurance")
        db_check.urgent_care_copay = parsed.get("urgent_care_copay")
        db_check.er_copay = parsed.get("er_copay")

        # Pharmacy benefits
        db_check.pharmacy_deductible = parsed.get("pharmacy_deductible")
        db_check.pharmacy_deductible_remaining = parsed.get("pharmacy_deductible_remaining")
        db_check.rx_generic_copay = parsed.get("rx_generic_copay")
        db_check.rx_brand_copay = parsed.get("rx_brand_copay")
        db_check.rx_specialty_copay = parsed.get("rx_specialty_copay")
        db_check.rx_mail_order_copay = parsed.get("rx_mail_order_copay")
        db_check.pbm_name = parsed.get("pbm_name")
        db_check.pbm_phone = parsed.get("pbm_phone")
        db_check.pbm_member_id = parsed.get("pbm_member_id")
        db_check.drug_formulary_number = parsed.get("drug_formulary_number")

        # Carve-outs
        db_check.mh_carveout_name = parsed.get("mh_carveout_name")
        db_check.mh_carveout_phone = parsed.get("mh_carveout_phone")
        db_check.mh_carveout_member_id = parsed.get("mh_carveout_member_id")
        db_check.sa_carveout_name = parsed.get("sa_carveout_name")
        db_check.sa_carveout_phone = parsed.get("sa_carveout_phone")
        db_check.sa_carveout_member_id = parsed.get("sa_carveout_member_id")

        # Lifetime/annual limits
        db_check.lifetime_max = parsed.get("lifetime_max")
        db_check.lifetime_remaining = parsed.get("lifetime_remaining")
        db_check.annual_benefit_max = parsed.get("annual_benefit_max")
        db_check.annual_benefit_remaining = parsed.get("annual_benefit_remaining")

        # Residential/PHP/IOP
        db_check.residential_days_allowed = parsed.get("residential_days_allowed")
        db_check.residential_days_used = parsed.get("residential_days_used")
        db_check.residential_days_remaining = parsed.get("residential_days_remaining")
        db_check.residential_copay = parsed.get("residential_copay")
        db_check.residential_coinsurance = parsed.get("residential_coinsurance")
        db_check.php_days_allowed = parsed.get("php_days_allowed")
        db_check.php_days_remaining = parsed.get("php_days_remaining")
        db_check.php_copay = parsed.get("php_copay")
        db_check.iop_days_allowed = parsed.get("iop_days_allowed")
        db_check.iop_days_remaining = parsed.get("iop_days_remaining")
        db_check.iop_copay = parsed.get("iop_copay")

        # Medicare/Medicaid
        db_check.medicare_part = parsed.get("medicare_part")
        db_check.medicare_mbi = parsed.get("medicare_mbi")
        db_check.medicaid_recipient_id = parsed.get("medicaid_recipient_id")
        db_check.is_medicare = parsed.get("is_medicare")
        db_check.is_medicaid = parsed.get("is_medicaid")
        db_check.is_managed_care = parsed.get("is_managed_care")

        # COB
        db_check.cob_indicator = parsed.get("cob_indicator")
        db_check.other_insurance_info = parsed.get("other_insurance_info")

        db_check.prior_auth_required = parsed.get("prior_auth_required")
        db_check.prior_auth_phone = parsed.get("prior_auth_phone")
        db_check.referral_required = parsed.get("referral_required")

        db_check.payer_notes = parsed.get("payer_notes")
        db_check.summary_json = summary_json

        # Store normalized benefits
        for benefit_data in benefits:
            db_benefit = BenBenefit(
                id=benefit_data["id"],
                check_id=check_id,
                code=benefit_data.get("code"),
                name=benefit_data.get("name"),
                service_type_codes=benefit_data.get("service_type_codes"),
                service_types=benefit_data.get("service_types"),
                coverage_level_code=benefit_data.get("coverage_level_code"),
                coverage_level=benefit_data.get("coverage_level"),
                in_plan_network_indicator=benefit_data.get("in_plan_network_indicator"),
                is_in_network=benefit_data.get("is_in_network"),
                benefit_amount=benefit_data.get("benefit_amount"),
                benefit_percent=benefit_data.get("benefit_percent"),
                benefit_quantity=benefit_data.get("benefit_quantity"),
                benefit_quantity_qualifier=benefit_data.get("benefit_quantity_qualifier"),
                benefit_quantity_qualifier_name=benefit_data.get("benefit_quantity_qualifier_name"),
                time_qualifier_code=benefit_data.get("time_qualifier_code"),
                time_qualifier=benefit_data.get("time_qualifier"),
                auth_or_cert_indicator=benefit_data.get("auth_or_cert_indicator"),
                additional_info=benefit_data.get("additional_info"),
                related_entities=benefit_data.get("related_entities"),
                raw_benefit=benefit_data.get("raw_benefit"),
                # Additional benefit details
                plan_coverage=benefit_data.get("plan_coverage"),
                insurance_type_code=benefit_data.get("insurance_type_code"),
                insurance_type=benefit_data.get("insurance_type"),
                description=benefit_data.get("description"),
                message_text=benefit_data.get("message_text"),
                benefits_date_info=benefit_data.get("benefits_date_info"),
                # Place of service
                place_of_service=benefit_data.get("place_of_service"),
                place_of_service_code=benefit_data.get("place_of_service_code"),
                # Enhanced entity info
                entity_identifier=benefit_data.get("entity_identifier"),
                entity_name=benefit_data.get("entity_name"),
                entity_member_id=benefit_data.get("entity_member_id"),
                entity_phone=benefit_data.get("entity_phone"),
                entity_fax=benefit_data.get("entity_fax"),
                entity_url=benefit_data.get("entity_url"),
                entity_contact_name=benefit_data.get("entity_contact_name"),
                entity_address=benefit_data.get("entity_address"),
                entity_npi=benefit_data.get("entity_npi"),
                entity_taxonomy=benefit_data.get("entity_taxonomy"),
            )
            db.add(db_benefit)

        # Add history entry
        db_history = BenCheckHistory(
            id=str(uuid.uuid4()),
            check_id=check_id,
            action="created",
            details={"service_type_codes": request.service_type_codes},
        )
        db.add(db_history)

        db.commit()
        db.refresh(db_check)

        logger.info(f"Eligibility check complete: {check_id}, active={db_check.is_active}")

        # ====================================================================
        # CRM SYNC: Update CRM lead if patient has a linked lead_id
        # ====================================================================
        if patient.lead_id:
            try:
                crm_lead = db.query(CRMEnhancement).filter(
                    CRMEnhancement.lead_id == patient.lead_id
                ).first()

                if crm_lead:
                    # Update VOB fields
                    crm_lead.vob_verified = db_check.is_active or False
                    crm_lead.vob_status = db_check.coverage_status or "checked"
                    crm_lead.vob_checked_at = datetime.utcnow()

                    # Link to B.E.N. records
                    crm_lead.ben_patient_id = patient.id
                    crm_lead.ben_eligibility_check_id = check_id
                    crm_lead.ben_payer_name = policy.payer_name
                    crm_lead.ben_plan_name = db_check.plan_name
                    crm_lead.ben_coverage_status = db_check.coverage_status
                    crm_lead.ben_is_active = db_check.is_active

                    # Sync financial details
                    crm_lead.ben_deductible_remaining = db_check.ind_deductible_remaining
                    crm_lead.ben_oop_remaining = db_check.ind_oop_remaining
                    crm_lead.ben_copay_amount = db_check.copay_amount
                    crm_lead.ben_coinsurance_percent = db_check.coinsurance_percent
                    crm_lead.ben_prior_auth_required = db_check.prior_auth_required
                    crm_lead.ben_last_sync_at = datetime.utcnow()

                    db.commit()
                    logger.info(f"CRM lead {patient.lead_id} synced with B.E.N. check {check_id}, vob_verified={crm_lead.vob_verified}")
                else:
                    logger.warning(f"CRM lead {patient.lead_id} not found for B.E.N. patient {patient.id}")

            except Exception as sync_error:
                # Don't fail the whole check if CRM sync fails
                logger.error(f"Failed to sync VOB to CRM lead {patient.lead_id}: {sync_error}")

    except Exception as e:
        logger.error(f"Eligibility check failed: {e}")

        # Update check with error
        db_check.status = "error"
        db_check.error_message = str(e)[:500]
        db_check.response_received_at = datetime.utcnow()
        db.commit()

        raise HTTPException(
            status_code=500,
            detail=f"Eligibility check failed: {str(e)}"
        )

    # Build response
    return _build_check_response(db_check, db)


@router.get("/eligibility/checks", response_model=EligibilityCheckListResponse)
async def list_eligibility_checks(
    db: Session = Depends(get_marketing_db),
    patient_id: Optional[str] = Query(None),
    status: Optional[str] = Query(None, description="pending, success, error"),
    coverage_status: Optional[str] = Query(None, description="active, inactive"),
    payer_name: Optional[str] = Query(None, description="Filter by insurance company name (partial match)"),
    facility_name: Optional[str] = Query(None, description="Filter by facility name (partial match)"),
    plan_type: Optional[str] = Query(None, description="Filter by plan type: PPO, HMO, etc."),
    verified_by: Optional[str] = Query(None, description="Filter by user ID who ran the check"),
    date_from: Optional[date] = Query(None, description="Filter by date range start"),
    date_to: Optional[date] = Query(None, description="Filter by date range end"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
):
    """
    List eligibility checks with advanced filtering.
    """
    query = db.query(BenEligibilityCheck)

    if patient_id:
        query = query.filter(BenEligibilityCheck.patient_id == patient_id)

    if status:
        query = query.filter(BenEligibilityCheck.status == status)

    # Coverage status filter (active/inactive)
    if coverage_status:
        if coverage_status.lower() == 'active':
            query = query.filter(BenEligibilityCheck.is_active == True)
        elif coverage_status.lower() == 'inactive':
            query = query.filter(BenEligibilityCheck.is_active == False)

    # Payer name filter (partial match)
    if payer_name:
        query = query.join(BenInsurancePolicy).filter(
            BenInsurancePolicy.payer_name.ilike(f"%{payer_name}%")
        )

    # Facility name filter
    if facility_name:
        query = query.filter(
            BenEligibilityCheck.provider_name_used.ilike(f"%{facility_name}%")
        )

    # Plan type filter
    if plan_type:
        query = query.filter(BenEligibilityCheck.plan_type == plan_type)

    # User filter
    if verified_by:
        query = query.filter(BenEligibilityCheck.requested_by == verified_by)

    # Date range filters
    if date_from:
        query = query.filter(BenEligibilityCheck.created_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        query = query.filter(BenEligibilityCheck.created_at <= datetime.combine(date_to, datetime.max.time()))

    total = query.count()

    checks = query.order_by(BenEligibilityCheck.created_at.desc()).offset(
        (page - 1) * page_size
    ).limit(page_size).all()

    # Pre-fetch users for efficient lookup
    user_ids = [c.requested_by for c in checks if c.requested_by]
    users_map = {}
    if user_ids:
        users = db.query(User).filter(User.id.in_([int(uid) for uid in user_ids if uid and uid.isdigit()])).all()
        users_map = {str(u.id): u.full_name or u.email for u in users}

    # Build list items with patient/payer info
    items = []
    for check in checks:
        patient = check.patient
        policy = check.policy
        items.append(EligibilityCheckListItem(
            id=check.id,
            patient_id=check.patient_id,
            policy_id=check.policy_id,
            patient_name=f"{patient.last_name}, {patient.first_name}",
            payer_name=policy.payer_name,
            member_id=policy.member_id,
            status=check.status,
            is_active=check.is_active,
            coverage_status=check.coverage_status,
            created_at=check.created_at,
            # New fields
            plan_type=check.plan_type or policy.plan_type,
            facility_name=check.provider_name_used,
            verified_by_id=check.requested_by,
            verified_by_name=users_map.get(check.requested_by) if check.requested_by else None,
            patient_state=patient.state,
        ))

    return EligibilityCheckListResponse(
        checks=items,
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/eligibility/checks/{check_id}", response_model=EligibilityCheckResponse)
async def get_eligibility_check(
    check_id: str,
    db: Session = Depends(get_marketing_db),
):
    """
    Get a specific eligibility check with full details.
    """
    check = db.query(BenEligibilityCheck).filter(BenEligibilityCheck.id == check_id).first()
    if not check:
        raise HTTPException(status_code=404, detail=f"Eligibility check {check_id} not found")

    # Add view history
    db_history = BenCheckHistory(
        id=str(uuid.uuid4()),
        check_id=check_id,
        action="viewed",
    )
    db.add(db_history)
    db.commit()

    return _build_check_response(check, db)


@router.get("/eligibility/checks/{check_id}/history", response_model=List[CheckHistoryItem])
async def get_check_history(
    check_id: str,
    db: Session = Depends(get_marketing_db),
):
    """
    Get history/audit log for an eligibility check.
    """
    check = db.query(BenEligibilityCheck).filter(BenEligibilityCheck.id == check_id).first()
    if not check:
        raise HTTPException(status_code=404, detail=f"Eligibility check {check_id} not found")

    history = db.query(BenCheckHistory).filter(
        BenCheckHistory.check_id == check_id
    ).order_by(BenCheckHistory.created_at.desc()).all()

    return [CheckHistoryItem.model_validate(h) for h in history]


# =============================================================================
# BATCH ELIGIBILITY ENDPOINTS
# =============================================================================

@router.post("/eligibility/batch", response_model=BatchEligibilityResponse)
async def submit_batch_eligibility(
    request: BatchEligibilityRequest,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    current_user: Optional[User] = Depends(get_current_user_optional),
):
    """
    Submit a batch of eligibility checks for async processing.

    Supports up to 10,000 checks per batch. Results are processed asynchronously
    and can be retrieved via GET /ben/eligibility/batch/{batch_id}.

    Use cases:
    - Morning census check for all current patients
    - Periodic eligibility refresh for patient population
    - Pre-admission batch verification
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    # Get facility info from Organization (Phase 7)
    facility_info = _get_org_facility_info(db, current_user.id) if current_user else {}
    provider_name = facility_info.get("name")
    provider_npi = facility_info.get("npi")
    provider_taxonomy = facility_info.get("taxonomy")

    # Build batch checks
    batch_checks = []
    for item in request.checks:
        # Get patient and policy
        patient = db.query(BenPatient).filter(BenPatient.id == item.patient_id).first()
        policy = db.query(BenInsurancePolicy).filter(BenInsurancePolicy.id == item.policy_id).first()

        if not patient or not policy:
            continue  # Skip invalid entries

        check = stedi_service.build_batch_check(
            payer_id=policy.payer_id or policy.payer_name.upper().replace(" ", "_"),
            member_id=policy.member_id,
            first_name=patient.first_name,
            last_name=patient.last_name,
            date_of_birth=patient.date_of_birth,
            gender=patient.gender,
            service_type_codes=item.service_type_codes,
            date_of_service=item.date_of_service,
            subscriber_first_name=policy.subscriber_first_name,
            subscriber_last_name=policy.subscriber_last_name,
            subscriber_dob=policy.subscriber_dob,
            subscriber_relationship=policy.subscriber_relationship or "self",
            provider_name=provider_name,
            provider_npi=provider_npi,
            provider_taxonomy=provider_taxonomy,
            diagnosis_codes=item.diagnosis_codes,
            procedure_codes=item.procedure_codes,
            trace_number=item.trace_number or item.patient_id[:8],
        )
        batch_checks.append(check)

    if not batch_checks:
        raise HTTPException(status_code=400, detail="No valid checks in batch")

    try:
        result = await stedi_service.submit_batch_eligibility(
            checks=batch_checks,
            batch_name=request.batch_name,
            max_retry_hours=request.max_retry_hours,
        )

        return BatchEligibilityResponse(
            batch_id=result.get("batchId", ""),
            submitted_at=datetime.utcnow(),
            check_count=len(batch_checks),
            status="pending",
        )

    except Exception as e:
        logger.error(f"Batch submission failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/eligibility/batch/{batch_id}", response_model=BatchStatusResponse)
async def get_batch_status(
    batch_id: str,
    db: Session = Depends(get_marketing_db),
):
    """
    Get the status and results of a batch eligibility check.
    """
    try:
        result = await stedi_service.get_batch_status(batch_id)

        return BatchStatusResponse(
            batch_id=batch_id,
            status=result.get("status", "unknown"),
            submitted_at=datetime.fromisoformat(result.get("submittedAt", datetime.utcnow().isoformat()).replace("Z", "+00:00")),
            completed_at=datetime.fromisoformat(result["completedAt"].replace("Z", "+00:00")) if result.get("completedAt") else None,
            total_checks=result.get("totalChecks", 0),
            completed_checks=result.get("completedChecks", 0),
            failed_checks=result.get("failedChecks", 0),
            results=result.get("results"),
        )

    except Exception as e:
        logger.error(f"Failed to get batch status: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# =============================================================================
# INSURANCE DISCOVERY ENDPOINTS
# =============================================================================

@router.post("/insurance/discover", response_model=InsuranceDiscoveryResponse)
async def discover_insurance(
    request: InsuranceDiscoveryRequest,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    current_user: Optional[User] = Depends(get_current_user_optional),
):
    """
    Discover a patient's insurance coverage without their member ID.

    This is useful when:
    - Patient doesn't have their insurance card
    - Verifying coverage exists before intake
    - Finding all active coverages for a patient
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    # Get patient info
    patient_name = None
    if request.patient_id:
        patient = db.query(BenPatient).filter(BenPatient.id == request.patient_id).first()
        if not patient:
            raise HTTPException(status_code=404, detail=f"Patient {request.patient_id} not found")

        first_name = patient.first_name
        last_name = patient.last_name
        date_of_birth = patient.date_of_birth
        gender = patient.gender
        ssn_last_four = patient.ssn_last_four
        patient_name = f"{patient.last_name}, {patient.first_name}"
        address = {
            "line1": patient.address_line1,
            "city": patient.city,
            "state": patient.state,
            "zip": patient.zip_code,
        } if patient.address_line1 else None
    else:
        first_name = request.first_name
        last_name = request.last_name
        date_of_birth = request.date_of_birth
        gender = request.gender
        ssn_last_four = request.ssn_last_four
        patient_name = f"{last_name}, {first_name}"
        address = {
            "line1": request.address_line1,
            "city": request.city,
            "state": request.state,
            "zip": request.zip_code,
        } if request.address_line1 else None

    # Get facility info from Organization (Phase 7)
    facility_info = _get_org_facility_info(db, current_user.id) if current_user else {}
    provider_name = facility_info.get("name")
    provider_npi = facility_info.get("npi")

    try:
        result = await stedi_service.discover_insurance(
            first_name=first_name,
            last_name=last_name,
            date_of_birth=date_of_birth,
            gender=gender,
            ssn_last_four=ssn_last_four,
            address=address,
            provider_name=provider_name,
            provider_npi=provider_npi,
        )

        # Parse coverages
        coverages = stedi_service.parse_discovery_response(result)

        return InsuranceDiscoveryResponse(
            patient_id=request.patient_id,
            patient_name=patient_name,
            coverages=[DiscoveredCoverage(**c) for c in coverages],
            discovery_date=datetime.utcnow(),
            status="success",
        )

    except Exception as e:
        logger.error(f"Insurance discovery failed: {e}")
        return InsuranceDiscoveryResponse(
            patient_id=request.patient_id,
            patient_name=patient_name,
            coverages=[],
            discovery_date=datetime.utcnow(),
            status="error",
            error_message=str(e),
        )


# =============================================================================
# CODE REFERENCE ENDPOINTS
# =============================================================================

@router.get("/codes", response_model=CodeReferenceResponse)
async def get_code_references():
    """
    Get reference data for diagnosis codes, procedure codes, and service type codes.

    Returns common codes used in behavioral health eligibility checks.
    """
    diagnosis_codes = [
        DiagnosisCodeInfo(code=code, description=desc)
        for code, desc in stedi_service.get_common_diagnosis_codes().items()
    ]

    procedure_codes = [
        ProcedureCodeInfo(code=code, description=desc)
        for code, desc in stedi_service.get_common_procedure_codes().items()
    ]

    service_type_codes = [
        ServiceTypeCodeInfo(code=code, description=desc)
        for code, desc in stedi_service.get_service_type_codes().items()
    ]

    return CodeReferenceResponse(
        diagnosis_codes=diagnosis_codes,
        procedure_codes=procedure_codes,
        service_type_codes=service_type_codes,
    )


@router.get("/codes/diagnosis")
async def get_diagnosis_codes():
    """Get common ICD-10 diagnosis codes for behavioral health."""
    return stedi_service.get_common_diagnosis_codes()


@router.get("/codes/procedure")
async def get_procedure_codes():
    """Get common CPT/HCPCS procedure codes for behavioral health."""
    return stedi_service.get_common_procedure_codes()


@router.get("/codes/service-type")
async def get_service_type_codes():
    """Get all supported service type codes."""
    return stedi_service.get_service_type_codes()


# =============================================================================
# ELIGIBILITY CACHING/REFRESH ENDPOINTS
# =============================================================================

@router.get("/eligibility/cache/{patient_id}")
async def get_cached_eligibility(
    patient_id: str,
    max_age_hours: int = Query(24, ge=1, le=168, description="Maximum age of cached result in hours"),
    db: Session = Depends(get_marketing_db),
):
    """
    Get the most recent eligibility check for a patient if within cache age.

    Returns the latest eligibility check if it's newer than max_age_hours,
    otherwise returns null with a flag indicating a refresh is needed.
    """
    patient = db.query(BenPatient).filter(BenPatient.id == patient_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail=f"Patient {patient_id} not found")

    # Get most recent successful check
    from datetime import timedelta
    cutoff = datetime.utcnow() - timedelta(hours=max_age_hours)

    latest_check = db.query(BenEligibilityCheck).filter(
        BenEligibilityCheck.patient_id == patient_id,
        BenEligibilityCheck.status == "success",
        BenEligibilityCheck.created_at >= cutoff,
    ).order_by(BenEligibilityCheck.created_at.desc()).first()

    if latest_check:
        return {
            "cached": True,
            "needs_refresh": False,
            "cache_age_hours": (datetime.utcnow() - latest_check.created_at).total_seconds() / 3600,
            "check": _build_check_response(latest_check, db),
        }
    else:
        # Get last check regardless of age
        last_check = db.query(BenEligibilityCheck).filter(
            BenEligibilityCheck.patient_id == patient_id,
            BenEligibilityCheck.status == "success",
        ).order_by(BenEligibilityCheck.created_at.desc()).first()

        return {
            "cached": False,
            "needs_refresh": True,
            "cache_age_hours": (datetime.utcnow() - last_check.created_at).total_seconds() / 3600 if last_check else None,
            "last_check_date": last_check.created_at if last_check else None,
            "check": None,
        }


@router.post("/eligibility/refresh/{patient_id}")
async def refresh_eligibility(
    patient_id: str,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    current_user: Optional[User] = Depends(get_current_user_optional),
):
    """
    Refresh eligibility for a patient using their primary policy.

    This is a convenience endpoint that:
    1. Finds the patient's primary policy
    2. Performs a new eligibility check
    3. Returns the updated result
    """
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    patient = db.query(BenPatient).filter(BenPatient.id == patient_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail=f"Patient {patient_id} not found")

    # Get primary policy
    policy = db.query(BenInsurancePolicy).filter(
        BenInsurancePolicy.patient_id == patient_id,
        BenInsurancePolicy.is_primary == True,
    ).first()

    if not policy:
        # Fall back to any policy
        policy = db.query(BenInsurancePolicy).filter(
            BenInsurancePolicy.patient_id == patient_id,
        ).first()

    if not policy:
        raise HTTPException(status_code=404, detail="No insurance policy found for patient")

    # Create eligibility request
    request = EligibilityCheckRequest(
        patient_id=patient_id,
        policy_id=policy.id,
    )

    # Perform check (reuse existing endpoint logic)
    return await check_eligibility(request, db, current_user)


# =============================================================================
# VOB EXPORT ENDPOINTS (PDF/Excel)
# =============================================================================

@router.get("/eligibility/checks/{check_id}/export/json")
async def export_check_json(
    check_id: str,
    db: Session = Depends(get_marketing_db),
):
    """
    Export eligibility check as JSON for external use.

    Returns a structured JSON document suitable for:
    - Integration with other systems
    - Custom report generation
    - Data archival
    """
    check = db.query(BenEligibilityCheck).filter(BenEligibilityCheck.id == check_id).first()
    if not check:
        raise HTTPException(status_code=404, detail=f"Eligibility check {check_id} not found")

    patient = check.patient
    policy = check.policy

    export_data = {
        "export_date": datetime.utcnow().isoformat(),
        "export_type": "VOB",
        "check_id": check_id,
        "patient": {
            "id": patient.id,
            "name": f"{patient.last_name}, {patient.first_name}",
            "date_of_birth": patient.date_of_birth.isoformat() if patient.date_of_birth else None,
            "gender": patient.gender,
        },
        "insurance": {
            "payer_name": policy.payer_name,
            "member_id": policy.member_id,
            "group_number": policy.group_number,
            "plan_name": check.plan_name,
            "plan_type": check.plan_type,
        },
        "eligibility": {
            "check_date": check.created_at.isoformat(),
            "is_active": check.is_active,
            "coverage_status": check.coverage_status,
            "plan_begin_date": check.plan_begin_date.isoformat() if check.plan_begin_date else None,
            "plan_end_date": check.plan_end_date.isoformat() if check.plan_end_date else None,
        },
        "deductibles": {
            "individual": {
                "total": check.ind_deductible_total,
                "met": check.ind_deductible_met,
                "remaining": check.ind_deductible_remaining,
            },
            "family": {
                "total": check.fam_deductible_total,
                "met": check.fam_deductible_met,
                "remaining": check.fam_deductible_remaining,
            },
        },
        "out_of_pocket": {
            "individual": {
                "max": check.ind_oop_max,
                "met": check.ind_oop_met,
                "remaining": check.ind_oop_remaining,
            },
            "family": {
                "max": check.fam_oop_max,
                "met": check.fam_oop_met,
                "remaining": check.fam_oop_remaining,
            },
        },
        "copay_coinsurance": {
            "copay": check.copay_amount,
            "coinsurance_percent": check.coinsurance_percent,
        },
        "mental_health": {
            "copay": check.mh_copay,
            "coinsurance_percent": check.mh_coinsurance_percent,
            "inpatient_days": {
                "allowed": check.mh_inpatient_days_allowed,
                "used": check.mh_inpatient_days_used,
                "remaining": check.mh_inpatient_days_remaining,
            },
            "outpatient_visits": {
                "allowed": check.mh_outpatient_visits_allowed,
                "used": check.mh_outpatient_visits_used,
                "remaining": check.mh_outpatient_visits_remaining,
            },
        },
        "substance_abuse": {
            "copay": check.sa_copay,
            "coinsurance_percent": check.sa_coinsurance_percent,
            "inpatient_days": {
                "allowed": check.sa_inpatient_days_allowed,
                "used": check.sa_inpatient_days_used,
                "remaining": check.sa_inpatient_days_remaining,
            },
            "detox_days": {
                "allowed": check.sa_detox_days_allowed,
                "used": check.sa_detox_days_used,
                "remaining": check.sa_detox_days_remaining,
            },
        },
        "residential_php_iop": {
            "residential": {
                "days_allowed": check.residential_days_allowed,
                "days_remaining": check.residential_days_remaining,
                "copay": check.residential_copay,
            },
            "php": {
                "days_allowed": check.php_days_allowed,
                "days_remaining": check.php_days_remaining,
                "copay": check.php_copay,
            },
            "iop": {
                "days_allowed": check.iop_days_allowed,
                "days_remaining": check.iop_days_remaining,
                "copay": check.iop_copay,
            },
        },
        "authorization": {
            "prior_auth_required": check.prior_auth_required,
            "prior_auth_phone": check.prior_auth_phone,
            "referral_required": check.referral_required,
        },
        "carveouts": {
            "mental_health": {
                "name": check.mh_carveout_name,
                "phone": check.mh_carveout_phone,
            },
            "substance_abuse": {
                "name": check.sa_carveout_name,
                "phone": check.sa_carveout_phone,
            },
        },
        "notes": check.payer_notes,
    }

    return export_data


@router.get("/eligibility/checks/{check_id}/export/csv")
async def export_check_csv(
    check_id: str,
    db: Session = Depends(get_marketing_db),
):
    """
    Export eligibility check as CSV.

    Returns a CSV file suitable for Excel or other spreadsheet applications.
    """
    from fastapi.responses import StreamingResponse
    import io
    import csv

    check = db.query(BenEligibilityCheck).filter(BenEligibilityCheck.id == check_id).first()
    if not check:
        raise HTTPException(status_code=404, detail=f"Eligibility check {check_id} not found")

    patient = check.patient
    policy = check.policy

    # Create CSV in memory
    output = io.StringIO()
    writer = csv.writer(output)

    # Header row
    writer.writerow(["Field", "Value"])

    # Patient info
    writer.writerow(["PATIENT INFORMATION", ""])
    writer.writerow(["Patient Name", f"{patient.last_name}, {patient.first_name}"])
    writer.writerow(["Date of Birth", patient.date_of_birth.strftime("%m/%d/%Y") if patient.date_of_birth else ""])
    writer.writerow(["Gender", patient.gender or ""])

    # Insurance info
    writer.writerow(["", ""])
    writer.writerow(["INSURANCE INFORMATION", ""])
    writer.writerow(["Payer", policy.payer_name])
    writer.writerow(["Member ID", policy.member_id])
    writer.writerow(["Group Number", policy.group_number or ""])
    writer.writerow(["Plan Name", check.plan_name or ""])
    writer.writerow(["Plan Type", check.plan_type or ""])

    # Coverage status
    writer.writerow(["", ""])
    writer.writerow(["COVERAGE STATUS", ""])
    writer.writerow(["Check Date", check.created_at.strftime("%m/%d/%Y %H:%M")])
    writer.writerow(["Active", "Yes" if check.is_active else "No"])
    writer.writerow(["Status", check.coverage_status or ""])
    writer.writerow(["Plan Begin Date", check.plan_begin_date.strftime("%m/%d/%Y") if check.plan_begin_date else ""])
    writer.writerow(["Plan End Date", check.plan_end_date.strftime("%m/%d/%Y") if check.plan_end_date else ""])

    # Deductibles
    writer.writerow(["", ""])
    writer.writerow(["DEDUCTIBLES (In-Network)", ""])
    writer.writerow(["Individual Total", f"${check.ind_deductible_total or 0:,.2f}"])
    writer.writerow(["Individual Met", f"${check.ind_deductible_met or 0:,.2f}"])
    writer.writerow(["Individual Remaining", f"${check.ind_deductible_remaining or 0:,.2f}"])
    writer.writerow(["Family Total", f"${check.fam_deductible_total or 0:,.2f}"])
    writer.writerow(["Family Met", f"${check.fam_deductible_met or 0:,.2f}"])
    writer.writerow(["Family Remaining", f"${check.fam_deductible_remaining or 0:,.2f}"])

    # Out-of-pocket
    writer.writerow(["", ""])
    writer.writerow(["OUT-OF-POCKET (In-Network)", ""])
    writer.writerow(["Individual Max", f"${check.ind_oop_max or 0:,.2f}"])
    writer.writerow(["Individual Met", f"${check.ind_oop_met or 0:,.2f}"])
    writer.writerow(["Individual Remaining", f"${check.ind_oop_remaining or 0:,.2f}"])
    writer.writerow(["Family Max", f"${check.fam_oop_max or 0:,.2f}"])
    writer.writerow(["Family Met", f"${check.fam_oop_met or 0:,.2f}"])
    writer.writerow(["Family Remaining", f"${check.fam_oop_remaining or 0:,.2f}"])

    # Copay/coinsurance
    writer.writerow(["", ""])
    writer.writerow(["COPAY / COINSURANCE", ""])
    writer.writerow(["General Copay", f"${check.copay_amount or 0:,.2f}"])
    writer.writerow(["General Coinsurance", f"{check.coinsurance_percent or 0}%"])

    # Mental health
    writer.writerow(["", ""])
    writer.writerow(["MENTAL HEALTH BENEFITS", ""])
    writer.writerow(["MH Copay", f"${check.mh_copay or 0:,.2f}"])
    writer.writerow(["MH Coinsurance", f"{check.mh_coinsurance_percent or 0}%"])
    writer.writerow(["Inpatient Days Allowed", check.mh_inpatient_days_allowed or "Unlimited"])
    writer.writerow(["Inpatient Days Used", check.mh_inpatient_days_used or 0])
    writer.writerow(["Inpatient Days Remaining", check.mh_inpatient_days_remaining or "N/A"])
    writer.writerow(["Outpatient Visits Allowed", check.mh_outpatient_visits_allowed or "Unlimited"])
    writer.writerow(["Outpatient Visits Used", check.mh_outpatient_visits_used or 0])
    writer.writerow(["Outpatient Visits Remaining", check.mh_outpatient_visits_remaining or "N/A"])

    # Substance abuse
    writer.writerow(["", ""])
    writer.writerow(["SUBSTANCE ABUSE BENEFITS", ""])
    writer.writerow(["SA Copay", f"${check.sa_copay or 0:,.2f}"])
    writer.writerow(["SA Coinsurance", f"{check.sa_coinsurance_percent or 0}%"])
    writer.writerow(["Inpatient Days Allowed", check.sa_inpatient_days_allowed or "Unlimited"])
    writer.writerow(["Inpatient Days Used", check.sa_inpatient_days_used or 0])
    writer.writerow(["Inpatient Days Remaining", check.sa_inpatient_days_remaining or "N/A"])
    writer.writerow(["Detox Days Allowed", check.sa_detox_days_allowed or "Unlimited"])
    writer.writerow(["Detox Days Used", check.sa_detox_days_used or 0])
    writer.writerow(["Detox Days Remaining", check.sa_detox_days_remaining or "N/A"])

    # Residential/PHP/IOP
    writer.writerow(["", ""])
    writer.writerow(["RESIDENTIAL / PHP / IOP", ""])
    writer.writerow(["Residential Days Allowed", check.residential_days_allowed or "N/A"])
    writer.writerow(["Residential Days Remaining", check.residential_days_remaining or "N/A"])
    writer.writerow(["PHP Days Allowed", check.php_days_allowed or "N/A"])
    writer.writerow(["PHP Days Remaining", check.php_days_remaining or "N/A"])
    writer.writerow(["IOP Days Allowed", check.iop_days_allowed or "N/A"])
    writer.writerow(["IOP Days Remaining", check.iop_days_remaining or "N/A"])

    # Authorization
    writer.writerow(["", ""])
    writer.writerow(["AUTHORIZATION", ""])
    writer.writerow(["Prior Auth Required", "Yes" if check.prior_auth_required else "No"])
    writer.writerow(["Prior Auth Phone", check.prior_auth_phone or ""])
    writer.writerow(["Referral Required", "Yes" if check.referral_required else "No"])

    # Carveouts
    if check.mh_carveout_name or check.sa_carveout_name:
        writer.writerow(["", ""])
        writer.writerow(["CARVE-OUTS", ""])
        if check.mh_carveout_name:
            writer.writerow(["MH Carveout", check.mh_carveout_name])
            writer.writerow(["MH Carveout Phone", check.mh_carveout_phone or ""])
        if check.sa_carveout_name:
            writer.writerow(["SA Carveout", check.sa_carveout_name])
            writer.writerow(["SA Carveout Phone", check.sa_carveout_phone or ""])

    output.seek(0)

    filename = f"VOB_{patient.last_name}_{patient.first_name}_{check.created_at.strftime('%Y%m%d')}.csv"

    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


@router.get("/eligibility/checks/{check_id}/export/pdf")
async def export_check_pdf(
    check_id: str,
    db: Session = Depends(get_marketing_db),
):
    """
    Export eligibility check as a professional PDF VOB report.

    Returns a formatted PDF suitable for printing or sharing with billing teams.
    """
    from fastapi.responses import Response
    from app.services.vob_pdf_service import vob_pdf_service
    import os

    check = db.query(BenEligibilityCheck).filter(BenEligibilityCheck.id == check_id).first()
    if not check:
        raise HTTPException(status_code=404, detail=f"Eligibility check {check_id} not found")

    patient = check.patient
    policy = check.policy

    # Get facility name from env or default
    facility_name = os.getenv("DEFAULT_FACILITY_NAME", "B.E.N. Benefits Verification")

    try:
        pdf_bytes = vob_pdf_service.generate_vob_pdf(
            check=check,
            patient=patient,
            policy=policy,
            facility_name=facility_name,
        )

        filename = f"VOB_{patient.last_name}_{patient.first_name}_{check.created_at.strftime('%Y%m%d')}.pdf"

        # Log export
        db_history = BenCheckHistory(
            id=str(uuid.uuid4()),
            check_id=check_id,
            action="exported_pdf",
        )
        db.add(db_history)
        db.commit()

        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename={filename}"}
        )

    except Exception as e:
        logger.error(f"Error generating PDF: {e}")
        raise HTTPException(status_code=500, detail=f"Error generating PDF: {str(e)}")


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

def _build_check_response(check: BenEligibilityCheck, db: Session) -> EligibilityCheckResponse:
    """Build EligibilityCheckResponse from database model"""

    # Build summary
    summary = EligibilitySummary(
        is_active=check.is_active or False,
        coverage_status=check.coverage_status or "Unknown",
        plan_name=check.plan_name,
        plan_type=check.plan_type,
        ind_deductible_remaining=check.ind_deductible_remaining,
        ind_oop_remaining=check.ind_oop_remaining,
        copay_amount=check.copay_amount,
        coinsurance_percent=check.coinsurance_percent,
        mh_copay=check.mh_copay,
        mh_coinsurance_percent=check.mh_coinsurance_percent,
        mh_inpatient_days_remaining=check.mh_inpatient_days_remaining,
        mh_outpatient_visits_remaining=check.mh_outpatient_visits_remaining,
        sa_copay=check.sa_copay,
        sa_coinsurance_percent=check.sa_coinsurance_percent,
        sa_inpatient_days_remaining=check.sa_inpatient_days_remaining,
        sa_detox_days_remaining=check.sa_detox_days_remaining,
        prior_auth_required=check.prior_auth_required,
        referral_required=check.referral_required,
    )

    # Get benefits
    benefits = [BenefitDetail.model_validate(b) for b in check.benefits]

    return EligibilityCheckResponse(
        id=check.id,
        patient_id=check.patient_id,
        policy_id=check.policy_id,
        status=check.status,
        error_code=check.error_code,
        error_message=check.error_message,

        # Provider info used (for network determination accuracy)
        provider_npi_used=check.provider_npi_used,
        provider_name_used=check.provider_name_used,
        provider_taxonomy_used=check.provider_taxonomy_used,
        service_codes_used=check.service_type_codes,

        summary=summary,
        is_active=check.is_active,
        coverage_status=check.coverage_status,
        plan_name=check.plan_name,
        plan_type=check.plan_type,
        plan_begin_date=check.plan_begin_date,
        plan_end_date=check.plan_end_date,

        # Subscriber info from response
        subscriber_name=check.subscriber_name,
        subscriber_member_id=check.subscriber_member_id,
        subscriber_group_number=check.subscriber_group_number,
        subscriber_address=check.subscriber_address,
        subscriber_dob_from_response=check.subscriber_dob_from_response,
        subscriber_gender_from_response=check.subscriber_gender_from_response,

        # Dependent info
        dependent_name=check.dependent_name,
        dependent_relationship=check.dependent_relationship,
        dependent_dob_from_response=check.dependent_dob_from_response,

        # Payer info from response
        payer_name_from_response=check.payer_name_from_response,
        payer_id_from_response=check.payer_id_from_response,
        payer_contact_info=check.payer_contact_info,

        # Additional plan details
        plan_number=check.plan_number,
        group_number_from_response=check.group_number_from_response,
        group_name=check.group_name,
        plan_description=check.plan_description,
        plan_network_id=check.plan_network_id,
        plan_network_description=check.plan_network_description,
        eligibility_begin_date=check.eligibility_begin_date,
        eligibility_end_date=check.eligibility_end_date,

        # Deductibles (in-network)
        ind_deductible_total=check.ind_deductible_total,
        ind_deductible_met=check.ind_deductible_met,
        ind_deductible_remaining=check.ind_deductible_remaining,
        fam_deductible_total=check.fam_deductible_total,
        fam_deductible_met=check.fam_deductible_met,
        fam_deductible_remaining=check.fam_deductible_remaining,

        # Deductibles (out-of-network)
        ind_deductible_oon_total=check.ind_deductible_oon_total,
        ind_deductible_oon_met=check.ind_deductible_oon_met,
        ind_deductible_oon_remaining=check.ind_deductible_oon_remaining,
        fam_deductible_oon_total=check.fam_deductible_oon_total,
        fam_deductible_oon_met=check.fam_deductible_oon_met,
        fam_deductible_oon_remaining=check.fam_deductible_oon_remaining,

        # Out-of-pocket (in-network)
        ind_oop_max=check.ind_oop_max,
        ind_oop_met=check.ind_oop_met,
        ind_oop_remaining=check.ind_oop_remaining,
        fam_oop_max=check.fam_oop_max,
        fam_oop_met=check.fam_oop_met,
        fam_oop_remaining=check.fam_oop_remaining,

        # Out-of-pocket (out-of-network)
        ind_oop_oon_max=check.ind_oop_oon_max,
        ind_oop_oon_met=check.ind_oop_oon_met,
        ind_oop_oon_remaining=check.ind_oop_oon_remaining,
        fam_oop_oon_max=check.fam_oop_oon_max,
        fam_oop_oon_met=check.fam_oop_oon_met,
        fam_oop_oon_remaining=check.fam_oop_oon_remaining,

        # Copay/coinsurance
        copay_amount=check.copay_amount,
        coinsurance_percent=check.coinsurance_percent,
        copay_oon_amount=check.copay_oon_amount,
        coinsurance_oon_percent=check.coinsurance_oon_percent,

        # Mental health (in-network)
        mh_copay=check.mh_copay,
        mh_coinsurance_percent=check.mh_coinsurance_percent,
        mh_inpatient_days_allowed=check.mh_inpatient_days_allowed,
        mh_inpatient_days_used=check.mh_inpatient_days_used,
        mh_inpatient_days_remaining=check.mh_inpatient_days_remaining,
        mh_outpatient_visits_allowed=check.mh_outpatient_visits_allowed,
        mh_outpatient_visits_used=check.mh_outpatient_visits_used,
        mh_outpatient_visits_remaining=check.mh_outpatient_visits_remaining,

        # Mental health (out-of-network)
        mh_copay_oon=check.mh_copay_oon,
        mh_coinsurance_oon_percent=check.mh_coinsurance_oon_percent,
        mh_inpatient_days_oon_allowed=check.mh_inpatient_days_oon_allowed,
        mh_inpatient_days_oon_remaining=check.mh_inpatient_days_oon_remaining,
        mh_outpatient_visits_oon_allowed=check.mh_outpatient_visits_oon_allowed,
        mh_outpatient_visits_oon_remaining=check.mh_outpatient_visits_oon_remaining,

        # Substance abuse (in-network)
        sa_copay=check.sa_copay,
        sa_coinsurance_percent=check.sa_coinsurance_percent,
        sa_inpatient_days_allowed=check.sa_inpatient_days_allowed,
        sa_inpatient_days_used=check.sa_inpatient_days_used,
        sa_inpatient_days_remaining=check.sa_inpatient_days_remaining,
        sa_detox_days_allowed=check.sa_detox_days_allowed,
        sa_detox_days_used=check.sa_detox_days_used,
        sa_detox_days_remaining=check.sa_detox_days_remaining,

        # Substance abuse (out-of-network)
        sa_copay_oon=check.sa_copay_oon,
        sa_coinsurance_oon_percent=check.sa_coinsurance_oon_percent,
        sa_inpatient_days_oon_allowed=check.sa_inpatient_days_oon_allowed,
        sa_inpatient_days_oon_remaining=check.sa_inpatient_days_oon_remaining,
        sa_detox_days_oon_allowed=check.sa_detox_days_oon_allowed,
        sa_detox_days_oon_remaining=check.sa_detox_days_oon_remaining,

        # Hospital/facility
        hospital_inpatient_copay=check.hospital_inpatient_copay,
        hospital_inpatient_coinsurance=check.hospital_inpatient_coinsurance,
        hospital_outpatient_copay=check.hospital_outpatient_copay,
        hospital_outpatient_coinsurance=check.hospital_outpatient_coinsurance,
        urgent_care_copay=check.urgent_care_copay,
        er_copay=check.er_copay,

        # Pharmacy
        pharmacy_deductible=check.pharmacy_deductible,
        pharmacy_deductible_remaining=check.pharmacy_deductible_remaining,
        rx_generic_copay=check.rx_generic_copay,
        rx_brand_copay=check.rx_brand_copay,
        rx_specialty_copay=check.rx_specialty_copay,
        rx_mail_order_copay=check.rx_mail_order_copay,
        pbm_name=check.pbm_name,
        pbm_phone=check.pbm_phone,
        pbm_member_id=check.pbm_member_id,
        drug_formulary_number=check.drug_formulary_number,

        # Carve-outs
        mh_carveout_name=check.mh_carveout_name,
        mh_carveout_phone=check.mh_carveout_phone,
        mh_carveout_member_id=check.mh_carveout_member_id,
        sa_carveout_name=check.sa_carveout_name,
        sa_carveout_phone=check.sa_carveout_phone,
        sa_carveout_member_id=check.sa_carveout_member_id,

        # Lifetime/annual limits
        lifetime_max=check.lifetime_max,
        lifetime_remaining=check.lifetime_remaining,
        annual_benefit_max=check.annual_benefit_max,
        annual_benefit_remaining=check.annual_benefit_remaining,

        # Residential/PHP/IOP
        residential_days_allowed=check.residential_days_allowed,
        residential_days_used=check.residential_days_used,
        residential_days_remaining=check.residential_days_remaining,
        residential_copay=check.residential_copay,
        residential_coinsurance=check.residential_coinsurance,
        php_days_allowed=check.php_days_allowed,
        php_days_remaining=check.php_days_remaining,
        php_copay=check.php_copay,
        iop_days_allowed=check.iop_days_allowed,
        iop_days_remaining=check.iop_days_remaining,
        iop_copay=check.iop_copay,

        # Medicare/Medicaid
        medicare_part=check.medicare_part,
        medicare_mbi=check.medicare_mbi,
        medicaid_recipient_id=check.medicaid_recipient_id,
        is_medicare=check.is_medicare,
        is_medicaid=check.is_medicaid,
        is_managed_care=check.is_managed_care,

        # COB
        cob_indicator=check.cob_indicator,
        other_insurance_info=check.other_insurance_info,

        # Authorization
        prior_auth_required=check.prior_auth_required,
        prior_auth_phone=check.prior_auth_phone,
        referral_required=check.referral_required,

        # Notes
        payer_notes=check.payer_notes,

        # Benefits and timestamps
        benefits=benefits,
        created_at=check.created_at,
        response_received_at=check.response_received_at,
        stedi_eligibility_search_id=check.stedi_eligibility_search_id,
    )


# =============================================================================
# TEAM FEATURE ENDPOINTS
# =============================================================================

@router.get("/team/members", response_model=List[TeamMemberInfo])
async def get_team_members(
    db: Session = Depends(get_marketing_db),
):
    """Get list of team members for assignment dropdowns."""
    users = db.query(User).filter(User.is_active == True).all()
    return [
        TeamMemberInfo(
            id=str(user.id),
            full_name=user.full_name,
            email=user.email,
        )
        for user in users
    ]


@router.get("/eligibility/checks/{check_id}/team", response_model=CheckTeamInfo)
async def get_check_team_info(
    check_id: str,
    db: Session = Depends(get_marketing_db),
):
    """Get team-related info for an eligibility check."""
    check = db.query(BenEligibilityCheck).filter(BenEligibilityCheck.id == check_id).first()
    if not check:
        raise HTTPException(status_code=404, detail=f"Check {check_id} not found")

    notes_count = db.query(BenCheckNote).filter(BenCheckNote.check_id == check_id).count()
    assignee_name = None
    if check.assigned_to:
        assignee = db.query(User).filter(User.id == check.assigned_to).first()
        if assignee:
            assignee_name = assignee.full_name or assignee.email

    return CheckTeamInfo(
        assigned_to=check.assigned_to,
        assignee_name=assignee_name,
        priority=check.priority or "normal",
        workflow_status=check.workflow_status or "new",
        tags=check.tags or [],
        due_date=check.due_date,
        internal_notes=check.internal_notes,
        notes_count=notes_count,
        last_activity_at=check.last_activity_at,
    )


@router.patch("/eligibility/checks/{check_id}/team", response_model=CheckTeamInfo)
async def update_check_team_info(
    check_id: str,
    update: CheckAssignmentUpdate,
    db: Session = Depends(get_marketing_db),
):
    """Update team assignment and workflow status for an eligibility check."""
    check = db.query(BenEligibilityCheck).filter(BenEligibilityCheck.id == check_id).first()
    if not check:
        raise HTTPException(status_code=404, detail=f"Check {check_id} not found")

    # Update fields if provided
    if update.assigned_to is not None:
        check.assigned_to = update.assigned_to if update.assigned_to else None
    if update.priority is not None:
        if update.priority not in ["urgent", "high", "normal", "low"]:
            raise HTTPException(status_code=400, detail="Invalid priority value")
        check.priority = update.priority
    if update.workflow_status is not None:
        valid_statuses = ["new", "in_review", "pending_auth", "approved", "denied", "completed"]
        if update.workflow_status not in valid_statuses:
            raise HTTPException(status_code=400, detail="Invalid workflow status")
        check.workflow_status = update.workflow_status
    if update.tags is not None:
        check.tags = update.tags
    if update.due_date is not None:
        check.due_date = update.due_date
    if update.internal_notes is not None:
        check.internal_notes = update.internal_notes

    check.last_activity_at = datetime.utcnow()

    # Add history entry
    history = BenCheckHistory(
        id=str(uuid.uuid4()),
        check_id=check_id,
        action="team_updated",
        details=update.model_dump(exclude_none=True),
    )
    db.add(history)
    db.commit()

    return await get_check_team_info(check_id, db)


@router.get("/eligibility/checks/{check_id}/notes", response_model=List[CheckNoteResponse])
async def get_check_notes(
    check_id: str,
    db: Session = Depends(get_marketing_db),
):
    """Get all notes for an eligibility check."""
    check = db.query(BenEligibilityCheck).filter(BenEligibilityCheck.id == check_id).first()
    if not check:
        raise HTTPException(status_code=404, detail=f"Check {check_id} not found")

    notes = db.query(BenCheckNote).filter(
        BenCheckNote.check_id == check_id
    ).order_by(
        BenCheckNote.is_pinned.desc(),
        BenCheckNote.created_at.desc()
    ).all()

    result = []
    for note in notes:
        user_name = None
        if note.user_id:
            user = db.query(User).filter(User.id == note.user_id).first()
            if user:
                user_name = user.full_name or user.email

        result.append(CheckNoteResponse(
            id=note.id,
            check_id=note.check_id,
            user_id=note.user_id,
            user_name=user_name,
            content=note.content,
            note_type=note.note_type,
            is_pinned=note.is_pinned,
            parent_note_id=note.parent_note_id,
            created_at=note.created_at,
            updated_at=note.updated_at,
        ))

    return result


@router.post("/eligibility/checks/{check_id}/notes", response_model=CheckNoteResponse)
async def add_check_note(
    check_id: str,
    note: CheckNoteCreate,
    org: OrganizationContext = Depends(get_current_organization),
    db: Session = Depends(get_marketing_db),
    current_user = Depends(get_current_user_optional),
):
    """Add a note to an eligibility check."""
    set_rls_context(db, org.organization_id, org.is_platform_superadmin)
    check = db.query(BenEligibilityCheck).filter(BenEligibilityCheck.id == check_id).first()
    if not check:
        raise HTTPException(status_code=404, detail=f"Check {check_id} not found")

    user_id = str(current_user.id) if current_user else None

    new_note = BenCheckNote(
        id=str(uuid.uuid4()),
        check_id=check_id,
        user_id=user_id,
        content=note.content,
        note_type=note.note_type,
        is_pinned=note.is_pinned,
        parent_note_id=note.parent_note_id,
    )
    db.add(new_note)

    # Update last activity
    check.last_activity_at = datetime.utcnow()

    # Add history entry
    history = BenCheckHistory(
        id=str(uuid.uuid4()),
        check_id=check_id,
        action="note_added",
        performed_by=user_id,
    )
    db.add(history)
    db.commit()

    user_name = None
    if current_user:
        user_name = current_user.full_name or current_user.email

    return CheckNoteResponse(
        id=new_note.id,
        check_id=new_note.check_id,
        user_id=new_note.user_id,
        user_name=user_name,
        content=new_note.content,
        note_type=new_note.note_type,
        is_pinned=new_note.is_pinned,
        parent_note_id=new_note.parent_note_id,
        created_at=new_note.created_at,
        updated_at=new_note.updated_at,
    )


@router.patch("/eligibility/checks/{check_id}/notes/{note_id}", response_model=CheckNoteResponse)
async def update_check_note(
    check_id: str,
    note_id: str,
    update: CheckNoteUpdate,
    db: Session = Depends(get_marketing_db),
):
    """Update a note on an eligibility check."""
    note = db.query(BenCheckNote).filter(
        BenCheckNote.id == note_id,
        BenCheckNote.check_id == check_id
    ).first()
    if not note:
        raise HTTPException(status_code=404, detail=f"Note {note_id} not found")

    if update.content is not None:
        note.content = update.content
    if update.is_pinned is not None:
        note.is_pinned = update.is_pinned

    note.updated_at = datetime.utcnow()
    db.commit()

    user_name = None
    if note.user_id:
        user = db.query(User).filter(User.id == note.user_id).first()
        if user:
            user_name = user.full_name or user.email

    return CheckNoteResponse(
        id=note.id,
        check_id=note.check_id,
        user_id=note.user_id,
        user_name=user_name,
        content=note.content,
        note_type=note.note_type,
        is_pinned=note.is_pinned,
        parent_note_id=note.parent_note_id,
        created_at=note.created_at,
        updated_at=note.updated_at,
    )


@router.delete("/eligibility/checks/{check_id}/notes/{note_id}")
async def delete_check_note(
    check_id: str,
    note_id: str,
    db: Session = Depends(get_marketing_db),
):
    """Delete a note from an eligibility check."""
    note = db.query(BenCheckNote).filter(
        BenCheckNote.id == note_id,
        BenCheckNote.check_id == check_id
    ).first()
    if not note:
        raise HTTPException(status_code=404, detail=f"Note {note_id} not found")

    db.delete(note)
    db.commit()

    return {"status": "deleted", "note_id": note_id}


# =============================================================================
# DASHBOARD ANALYTICS ENDPOINTS
# =============================================================================

from sqlalchemy import func, cast, Date, extract, Integer
from datetime import timedelta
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


@router.get("/eligibility/filter-options")
async def get_eligibility_filter_options(
    db: Session = Depends(get_marketing_db),
):
    """
    Get available filter options for the eligibility checks list.
    Returns unique values for payers, facilities, plan types, and users.
    """
    from sqlalchemy import distinct

    # Get unique payer names
    payers = db.query(distinct(BenInsurancePolicy.payer_name)).filter(
        BenInsurancePolicy.payer_name.isnot(None)
    ).order_by(BenInsurancePolicy.payer_name).all()
    payer_names = [p[0] for p in payers if p[0]]

    # Get unique facilities (provider_name_used)
    facilities = db.query(distinct(BenEligibilityCheck.provider_name_used)).filter(
        BenEligibilityCheck.provider_name_used.isnot(None)
    ).order_by(BenEligibilityCheck.provider_name_used).all()
    facility_names = [f[0] for f in facilities if f[0]]

    # Get unique plan types
    plan_types_query = db.query(distinct(BenEligibilityCheck.plan_type)).filter(
        BenEligibilityCheck.plan_type.isnot(None)
    ).order_by(BenEligibilityCheck.plan_type).all()
    plan_types = [p[0] for p in plan_types_query if p[0]]

    # Get users who have run checks
    user_ids = db.query(distinct(BenEligibilityCheck.requested_by)).filter(
        BenEligibilityCheck.requested_by.isnot(None)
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


@router.get("/analytics/dashboard", response_model=BENDashboardResponse)
async def get_dashboard_analytics(
    start_date: Optional[date] = Query(None, description="Start date for filtering (default: 7 days ago)"),
    end_date: Optional[date] = Query(None, description="End date for filtering (default: today)"),
    db: Session = Depends(get_marketing_db),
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
    total_patients = db.query(func.count(BenPatient.id)).scalar() or 0

    # Total VOBs (all time)
    total_vobs = db.query(func.count(BenEligibilityCheck.id)).scalar() or 0

    # Total VOBs in period
    total_vobs_period = db.query(func.count(BenEligibilityCheck.id)).filter(
        BenEligibilityCheck.created_at >= start_datetime,
        BenEligibilityCheck.created_at <= end_datetime
    ).scalar() or 0

    # VOBs in previous period (for comparison)
    vobs_previous_period = db.query(func.count(BenEligibilityCheck.id)).filter(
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
        BenPatient.created_at >= start_datetime,
        BenPatient.created_at <= end_datetime
    ).scalar() or 0

    # New patients in previous period
    patients_previous_period = db.query(func.count(BenPatient.id)).filter(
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
        BenEligibilityCheck.provider_name_used.isnot(None)
    ).scalar() or 0
    if total_facilities == 0:
        total_facilities = 1  # Default to 1 facility if none tracked

    # Active coverage rate
    active_count = db.query(func.count(BenEligibilityCheck.id)).filter(
        BenEligibilityCheck.is_active == True
    ).scalar() or 0
    active_coverage_rate = (active_count / total_vobs * 100) if total_vobs > 0 else 0.0

    # ==========================================================================
    # SUCCESS/ERROR METRICS
    # ==========================================================================

    success_count = db.query(func.count(BenEligibilityCheck.id)).filter(
        BenEligibilityCheck.created_at >= start_datetime,
        BenEligibilityCheck.created_at <= end_datetime,
        BenEligibilityCheck.status == 'success'
    ).scalar() or 0

    error_count = db.query(func.count(BenEligibilityCheck.id)).filter(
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
        BenEligibilityCheck.created_at >= start_datetime,
        BenEligibilityCheck.created_at <= end_datetime,
        BenEligibilityCheck.is_medicare == True
    ).scalar() or 0

    medicaid_count = db.query(func.count(BenEligibilityCheck.id)).filter(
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


# =============================================================================
# WIDGET ENDPOINTS (for external website embedding)
# =============================================================================

from pydantic import BaseModel as PydanticBaseModel

class WidgetVerifyRequest(PydanticBaseModel):
    """Request schema for widget verification"""
    first_name: str
    last_name: str
    date_of_birth: str  # YYYY-MM-DD format
    payer_name: str
    member_id: str
    phone: Optional[str] = None
    source: Optional[str] = "widget"
    source_url: Optional[str] = None


class WidgetVerifyResponse(PydanticBaseModel):
    """Response schema for widget verification"""
    is_active: bool
    plan_name: Optional[str] = None
    plan_type: Optional[str] = None
    network_status: Optional[str] = None
    deductible_remaining: Optional[float] = None
    reason: Optional[str] = None
    check_id: Optional[str] = None


@router.post("/widget/verify", response_model=WidgetVerifyResponse)
async def widget_verify_eligibility(
    request: WidgetVerifyRequest,
    db: Session = Depends(get_marketing_db),
):
    """
    Quick eligibility verification endpoint for embedded widget.

    This endpoint is designed for external website embedding and provides
    a simplified verification flow that:
    1. Creates a temporary patient record (or finds existing)
    2. Creates a policy with the provided info
    3. Runs an eligibility check
    4. Returns a simplified response suitable for display

    The widget endpoint can be accessed without authentication but
    should be protected by API key in production.
    """
    import os

    try:
        # Parse date of birth
        try:
            dob = datetime.strptime(request.date_of_birth, "%Y-%m-%d").date()
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid date format. Use YYYY-MM-DD")

        # Look for existing patient by name + DOB
        existing_patient = db.query(BenPatient).filter(
            BenPatient.first_name.ilike(request.first_name.strip()),
            BenPatient.last_name.ilike(request.last_name.strip()),
            BenPatient.date_of_birth == dob,
        ).first()

        if existing_patient:
            patient = existing_patient
            logger.info(f"Widget: Found existing patient {patient.id}")
        else:
            # Create new patient record
            patient = BenPatient(
                id=str(uuid.uuid4()),
                first_name=request.first_name.strip().title(),
                last_name=request.last_name.strip().title(),
                date_of_birth=dob,
                phone=request.phone,
                source=request.source or "widget",
                source_url=request.source_url,
            )
            db.add(patient)
            db.flush()
            logger.info(f"Widget: Created new patient {patient.id}")

        # Look for existing policy with same payer + member ID
        existing_policy = db.query(BenInsurancePolicy).filter(
            BenInsurancePolicy.patient_id == patient.id,
            BenInsurancePolicy.member_id == request.member_id,
        ).first()

        if existing_policy:
            policy = existing_policy
            logger.info(f"Widget: Found existing policy {policy.id}")
        else:
            # Find or create payer
            payer = db.query(BenPayer).filter(
                BenPayer.name.ilike(f"%{request.payer_name}%")
            ).first()

            payer_id = payer.id if payer else None

            # Create policy
            policy = BenInsurancePolicy(
                id=str(uuid.uuid4()),
                patient_id=patient.id,
                payer_id=payer_id,
                payer_name=request.payer_name,
                member_id=request.member_id,
                is_primary=True,
            )
            db.add(policy)
            db.flush()
            logger.info(f"Widget: Created new policy {policy.id}")

        # Run eligibility check
        npi = os.getenv("DEFAULT_FACILITY_NPI", "1234567893")
        facility_name = os.getenv("DEFAULT_FACILITY_NAME", "ClearPath Treatment Center")

        # Call Stedi service
        response = await stedi_service.check_eligibility(
            patient=patient,
            policy=policy,
            provider_npi=npi,
            provider_name=facility_name,
        )

        # Create check record
        check = BenEligibilityCheck(
            id=str(uuid.uuid4()),
            patient_id=patient.id,
            policy_id=policy.id,
            status="pending",
            provider_npi_used=npi,
            provider_name_used=facility_name,
        )

        if response.get("success"):
            parsed = stedi_service.parse_eligibility_response(response.get("data", {}))

            check.status = "completed"
            check.is_active = parsed.get("is_active", False)
            check.coverage_status = parsed.get("coverage_status")
            check.plan_name = parsed.get("plan_name")
            check.plan_type = parsed.get("plan_type")
            check.ind_deductible_remaining = parsed.get("ind_deductible_remaining")
            check.response_received_at = datetime.utcnow()
            check.stedi_eligibility_search_id = response.get("search_id")

            db.add(check)
            db.commit()

            return WidgetVerifyResponse(
                is_active=check.is_active,
                plan_name=check.plan_name,
                plan_type=check.plan_type,
                network_status=parsed.get("network_status"),
                deductible_remaining=check.ind_deductible_remaining,
                check_id=check.id,
            )
        else:
            check.status = "error"
            check.error_message = response.get("error", "Verification failed")
            db.add(check)
            db.commit()

            return WidgetVerifyResponse(
                is_active=False,
                reason=response.get("error", "Unable to verify coverage"),
                check_id=check.id,
            )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Widget verification error: {e}")
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))


# =============================================================================
# BACKFILL ENDPOINTS (data migration helpers)
# =============================================================================

@router.post("/analytics/backfill-plan-types")
async def backfill_plan_types(
    db: Session = Depends(get_marketing_db),
):
    """
    Backfill plan_type field from stored response_payload JSONB for existing VOBs.

    This extracts the insuranceTypeCode from the raw 271 response and maps it
    to a human-readable plan type (PPO, HMO, EPO, etc.).
    """
    # Plan type mapping (same as in stedi_service.py)
    plan_type_mapping = {
        "HM": "HMO",      # Health Maintenance Organization
        "PP": "PPO",      # Preferred Provider Organization
        "PR": "PPO",      # Preferred Provider Organization (alternate code)
        "EP": "EPO",      # Exclusive Provider Organization
        "PS": "POS",      # Point of Service
        "IN": "Indemnity", # Indemnity
        "HN": "HMO",      # HMO Medicare Risk
        "TV": "Traditional", # Traditional
        "VA": "Veterans",  # Veterans Affairs
        "CH": "CHAMPUS",  # CHAMPUS/TRICARE
        "CI": "Commercial", # Commercial Insurance
        "DS": "Disability", # Disability
        "OF": "Other Federal", # Other Federal Program
        "WC": "Workers Comp", # Workers' Compensation
        # Medicare types
        "MA": "Medicare Part A",
        "MB": "Medicare Part B",
        "MC": "Medicaid",
        "MD": "Medicare Part D",
    }

    # Find all eligibility checks without plan_type but with response_payload
    checks_to_update = db.query(BenEligibilityCheck).filter(
        BenEligibilityCheck.plan_type.is_(None),
        BenEligibilityCheck.response_payload.isnot(None),
        BenEligibilityCheck.status == 'success'
    ).all()

    updated_count = 0
    skipped_count = 0

    for check in checks_to_update:
        try:
            response_payload = check.response_payload
            if not response_payload:
                skipped_count += 1
                continue

            # Try to find insuranceTypeCode in planStatus
            plan_status = response_payload.get("planStatus", [])
            insurance_type_code = None

            for plan_info in plan_status:
                code = plan_info.get("insuranceTypeCode")
                if code:
                    insurance_type_code = code
                    break

            # If not in planStatus, check benefitsInformation
            if not insurance_type_code:
                benefits_info = response_payload.get("benefitsInformation", [])
                for benefit in benefits_info:
                    code = benefit.get("insuranceTypeCode")
                    if code:
                        insurance_type_code = code
                        break

            # Map the code to plan type
            if insurance_type_code:
                plan_type = plan_type_mapping.get(insurance_type_code)
                if plan_type:
                    check.plan_type = plan_type
                    updated_count += 1
                else:
                    skipped_count += 1
            else:
                skipped_count += 1

        except Exception as e:
            logger.warning(f"Error processing check {check.id}: {e}")
            skipped_count += 1

    db.commit()

    return {
        "status": "success",
        "updated": updated_count,
        "skipped": skipped_count,
        "message": f"Backfilled plan_type for {updated_count} eligibility checks"
    }
