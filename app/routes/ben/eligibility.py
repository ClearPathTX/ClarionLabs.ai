"""
B.E.N. Eligibility API - Core eligibility checking endpoints

Contains endpoints for:
- POST /eligibility/check - Perform eligibility check
- GET /eligibility/checks - List eligibility checks
- GET /eligibility/checks/{check_id} - Get specific check
- GET /eligibility/checks/{check_id}/history - Get check history
- Batch eligibility endpoints
- Insurance discovery endpoints
- Code reference endpoints
- Caching/refresh endpoints
"""
import uuid
from datetime import datetime, date, timedelta
from typing import List, Optional

from fastapi import APIRouter, HTTPException, Depends, Query, Request
from loguru import logger
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services.audit_service import log_audit, get_client_ip, ACTION_CREATE, ACTION_VIEW
from app.models.sqlalchemy_models import (
    BenPatient,
    BenInsurancePolicy,
    BenEligibilityCheck,
    BenBenefit,
    BenCheckHistory,
    User,
    CRMEnhancement,
)
from app.models.ben_schemas import (
    EligibilityCheckRequest,
    EligibilityCheckResponse,
    EligibilityCheckListItem,
    EligibilityCheckListResponse,
    CheckHistoryItem,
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
)
from app.services.stedi_service import stedi_service
from app.routes.ben.helpers import build_check_response
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter

router = APIRouter(tags=["B.E.N. - Eligibility"])


# =============================================================================
# ELIGIBILITY CHECK ENDPOINTS
# =============================================================================

@router.post("/eligibility/check", response_model=EligibilityCheckResponse)
async def check_eligibility(
    request: EligibilityCheckRequest,
    http_request: Request,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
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
    # Get patient
    patient = db.query(BenPatient).filter(BenPatient.id == request.patient_id, BenPatient.organization_id == ctx.org_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail=f"Patient {request.patient_id} not found")

    # Get policy
    policy = db.query(BenInsurancePolicy).filter(BenInsurancePolicy.id == request.policy_id, BenInsurancePolicy.organization_id == ctx.org_id).first()
    if not policy:
        raise HTTPException(status_code=404, detail=f"Policy {request.policy_id} not found")

    # Verify policy belongs to patient
    if policy.patient_id != patient.id:
        raise HTTPException(status_code=400, detail="Policy does not belong to this patient")

    # Get user's facility info if available (before creating check record)
    provider_name = None
    provider_npi = None
    provider_taxonomy = None
    facility_service_codes = None
    if ctx.user:
        provider_name = ctx.user.facility_name
        provider_npi = ctx.user.facility_npi
        provider_taxonomy = ctx.user.facility_taxonomy
        facility_service_codes = ctx.user.facility_service_codes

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
        organization_id=ctx.org_id,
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
                organization_id=ctx.org_id,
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
            organization_id=ctx.org_id,
        )
        db.add(db_history)

        log_audit(db, ctx.org_id, ctx.user.id if ctx.user else None, ACTION_CREATE,
                  "BenEligibilityCheck", resource_id=check_id,
                  ip_address=get_client_ip(http_request))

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
    return build_check_response(db_check, db)


@router.get("/eligibility/checks", response_model=EligibilityCheckListResponse)
async def list_eligibility_checks(
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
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
    query = apply_org_filter(query, BenEligibilityCheck, ctx.org_id)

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
    http_request: Request,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get a specific eligibility check with full details.
    """
    check = db.query(BenEligibilityCheck).filter(BenEligibilityCheck.id == check_id, BenEligibilityCheck.organization_id == ctx.org_id).first()
    if not check:
        raise HTTPException(status_code=404, detail=f"Eligibility check {check_id} not found")

    # Add view history
    db_history = BenCheckHistory(
        id=str(uuid.uuid4()),
        check_id=check_id,
        action="viewed",
        organization_id=ctx.org_id,
    )
    db.add(db_history)
    log_audit(db, ctx.org_id, ctx.user.id if ctx.user else None, ACTION_VIEW,
              "BenEligibilityCheck", resource_id=check_id,
              ip_address=get_client_ip(http_request))
    db.commit()

    return build_check_response(check, db)


@router.get("/eligibility/checks/{check_id}/history", response_model=List[CheckHistoryItem])
async def get_check_history(
    check_id: str,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get history/audit log for an eligibility check.
    """
    check = db.query(BenEligibilityCheck).filter(BenEligibilityCheck.id == check_id, BenEligibilityCheck.organization_id == ctx.org_id).first()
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
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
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
    # Get user's facility info
    provider_name = ctx.user.facility_name if ctx.user else None
    provider_npi = ctx.user.facility_npi if ctx.user else None
    provider_taxonomy = ctx.user.facility_taxonomy if ctx.user else None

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
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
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
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Discover a patient's insurance coverage without their member ID.

    This is useful when:
    - Patient doesn't have their insurance card
    - Verifying coverage exists before intake
    - Finding all active coverages for a patient
    """
    # Get patient info
    patient_name = None
    if request.patient_id:
        patient = db.query(BenPatient).filter(BenPatient.id == request.patient_id, BenPatient.organization_id == ctx.org_id).first()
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

    # Get facility info
    provider_name = ctx.user.facility_name if ctx.user else None
    provider_npi = ctx.user.facility_npi if ctx.user else None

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
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get the most recent eligibility check for a patient if within cache age.

    Returns the latest eligibility check if it's newer than max_age_hours,
    otherwise returns null with a flag indicating a refresh is needed.
    """
    patient = db.query(BenPatient).filter(BenPatient.id == patient_id, BenPatient.organization_id == ctx.org_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail=f"Patient {patient_id} not found")

    # Get most recent successful check
    cutoff = datetime.utcnow() - timedelta(hours=max_age_hours)

    latest_check = db.query(BenEligibilityCheck).filter(
        BenEligibilityCheck.patient_id == patient_id,
        BenEligibilityCheck.organization_id == ctx.org_id,
        BenEligibilityCheck.status == "success",
        BenEligibilityCheck.created_at >= cutoff,
    ).order_by(BenEligibilityCheck.created_at.desc()).first()

    if latest_check:
        return {
            "cached": True,
            "needs_refresh": False,
            "cache_age_hours": (datetime.utcnow() - latest_check.created_at).total_seconds() / 3600,
            "check": build_check_response(latest_check, db),
        }
    else:
        # Get last check regardless of age
        last_check = db.query(BenEligibilityCheck).filter(
            BenEligibilityCheck.patient_id == patient_id,
            BenEligibilityCheck.organization_id == ctx.org_id,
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
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Refresh eligibility for a patient using their primary policy.

    This is a convenience endpoint that:
    1. Finds the patient's primary policy
    2. Performs a new eligibility check
    3. Returns the updated result
    """
    patient = db.query(BenPatient).filter(BenPatient.id == patient_id, BenPatient.organization_id == ctx.org_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail=f"Patient {patient_id} not found")

    # Get primary policy
    policy = db.query(BenInsurancePolicy).filter(
        BenInsurancePolicy.patient_id == patient_id,
        BenInsurancePolicy.organization_id == ctx.org_id,
        BenInsurancePolicy.is_primary == True,
    ).first()

    if not policy:
        # Fall back to any policy
        policy = db.query(BenInsurancePolicy).filter(
            BenInsurancePolicy.patient_id == patient_id,
            BenInsurancePolicy.organization_id == ctx.org_id,
        ).first()

    if not policy:
        raise HTTPException(status_code=404, detail="No insurance policy found for patient")

    # Create eligibility request
    request = EligibilityCheckRequest(
        patient_id=patient_id,
        policy_id=policy.id,
    )

    # Perform check (reuse existing endpoint logic)
    return await check_eligibility(request, db, ctx)
