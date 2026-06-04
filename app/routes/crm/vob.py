"""
CRM VOB Integration API endpoints.

Provides endpoints for B.E.N. (Benefits Eligibility Network) and VOB
(Verification of Benefits) integration with CRM leads.
"""

import logging
import uuid
from datetime import datetime, date as date_type
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy.orm import Session

from .helpers import get_user_or_api_key, get_org_id_for_user
from .schemas import BenEligibilityData, RunVobCheckRequest, RunVobCheckResponse
from app.db.session import get_db  # BenPatient etc. stay in clarion_postgres
from app.models.crm_models import CRMLead, CRMVOBRecord
from app.models.sqlalchemy_models import (
    User,
    BenPatient,
    BenInsurancePolicy,
    BenEligibilityCheck,
    BenBenefit,
)
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
from app.services.ben_eligibility_routing import run_bcbs_routing, _ensure_ben_payer
from app.services.vob_status_service import (
    derive_vob_status_from_eligibility,
    sync_lead_from_vob_status,
    dispatch_vob_status_change_notifications,
)
from app.services.stedi_service import aaa_user_message
from .vob_records import VOBResponse, _to_response


logger = logging.getLogger(__name__)

router = APIRouter(tags=["CRM - VOB Integration"])


@router.get("/leads/{lead_id}/ben-eligibility", response_model=BenEligibilityData)
async def get_lead_ben_eligibility(
    lead_id: int = Path(..., description="Lead database ID"),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get B.E.N. eligibility data for a CRM lead.

    Returns the latest eligibility check info if the lead is linked to a B.E.N. patient.

    Args:
        lead_id: The database ID of the lead
        db: Database session
        user: Authenticated user or API key

    Returns:
        BenEligibilityData containing eligibility information if available

    Raises:
        HTTPException 404: If the prospect is not found
        HTTPException 500: If there's an error fetching eligibility data
    """
    try:
        org_id = get_org_id_for_user(user, app_db)

        # Get the lead
        query = db.query(CRMLead).filter(CRMLead.id == lead_id)
        if org_id:
            query = query.filter(CRMLead.organization_id == org_id)
        lead = query.first()

        if not lead:
            raise HTTPException(status_code=404, detail="Prospect not found")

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

        # Latest check of ANY status — error/AAA-rejected checks must surface
        # on the lead detail so the agent can see what just happened instead
        # of falling through to "No eligibility data available".
        latest_check = db.query(BenEligibilityCheck).filter(
            BenEligibilityCheck.patient_id == patient.id,
            BenEligibilityCheck.status != "pending",   # exclude in-flight rows
        ).order_by(BenEligibilityCheck.response_received_at.desc()).first()

        if not latest_check:
            return BenEligibilityData(
                has_eligibility=False,
                patient_id=patient.id,
                patient_name=f"{patient.first_name} {patient.last_name}",
                total_checks=0
            )

        # has_eligibility means "the latest check returned usable coverage
        # info". Errored/AAA-rejected checks still get surfaced via
        # latest_check_status + payer_error_* so the panel can render an
        # error banner without pretending coverage data exists.
        latest_is_usable = (
            (latest_check.status or "").lower() == "success"
            and not latest_check.payer_error_code
        )
        if not latest_is_usable:
            return BenEligibilityData(
                has_eligibility=False,
                patient_id=patient.id,
                patient_name=f"{patient.first_name} {patient.last_name}",
                latest_check_id=latest_check.id,
                latest_check_date=latest_check.response_received_at,
                coverage_status=latest_check.coverage_status,
                payer_name=latest_check.payer_name_from_response,
                latest_check_status=latest_check.status,
                payer_error_code=latest_check.payer_error_code,
                payer_error_description=latest_check.payer_error_description,
                payer_error_resolution=latest_check.payer_error_resolution,
                payer_error_user_message=aaa_user_message(
                    latest_check.payer_error_code, latest_check.payer_error_description
                ) if latest_check.payer_error_code else None,
                total_checks=db.query(BenEligibilityCheck)
                    .filter(BenEligibilityCheck.patient_id == patient.id).count(),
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
            latest_check_status=latest_check.status,
            total_checks=total_checks
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching B.E.N. eligibility for lead {lead_id}: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error fetching eligibility: {str(e)}")


@router.post("/leads/{lead_id}/run-vob-check", response_model=RunVobCheckResponse)
async def run_vob_check_from_lead(
    lead_id: int = Path(..., description="Lead database ID"),
    request: RunVobCheckRequest = ...,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Run a VOB check directly from a CRM lead.

    This endpoint:
    1. Creates or updates a B.E.N. patient linked to this lead
    2. Creates an insurance policy for the patient
    3. Runs the eligibility check via Stedi
    4. Auto-syncs results back to the CRM lead

    Args:
        lead_id: The database ID of the lead
        request: VOB check request containing patient and insurance info
        db: Database session
        user: Authenticated user or API key

    Returns:
        RunVobCheckResponse containing the check results

    Raises:
        HTTPException 404: If the prospect is not found
        HTTPException 400: If the date_of_birth format is invalid
        HTTPException 500: If there's an error running the VOB check
    """
    from app.services.stedi_service import stedi_service, aaa_user_message

    try:
        org_id = get_org_id_for_user(user, app_db)

        # Get the lead
        query = db.query(CRMLead).filter(CRMLead.id == lead_id)
        if org_id:
            query = query.filter(CRMLead.organization_id == org_id)
        lead = query.first()
        if not lead:
            raise HTTPException(status_code=404, detail="Prospect not found")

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
                lead_id=str(lead.id),  # Integer PK → string. Column is varchar(36) (migration 179) so both integer PKs and UUIDs fit.
                first_name=request.first_name,
                last_name=request.last_name,
                date_of_birth=dob,
                gender=request.gender,
                phone=lead.contact_phone,
                email=lead.contact_email,
                **({"organization_id": org_id} if org_id else {}),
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
                **({"organization_id": org_id} if org_id else {}),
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

        # Get user's facility info if available
        provider_name = user.facility_name if user else None
        provider_npi = user.facility_npi if user else None
        provider_taxonomy = user.facility_taxonomy if user else None

        db_check = BenEligibilityCheck(
            id=check_id,
            patient_id=patient.id,
            policy_id=policy.id,
            status="pending",
            provider_npi_used=provider_npi,
            provider_name_used=provider_name,
            provider_taxonomy_used=provider_taxonomy,
            requested_by=str(user.id) if user else None,
            **({"organization_id": org_id} if org_id else {}),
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

            # Empty response short-circuit — record as error rather than silently
            # storing a stub with status='success' / coverage_status='Unknown'.
            if not response_payload:
                logger.warning(f"VOB check {check_id}: Stedi returned empty response_payload — marking status=error")
                db_check.request_payload = request_payload
                db_check.response_payload = response_payload or {}
                db_check.status = "error"
                db_check.coverage_status = None
                db_check.is_active = None
                db_check.response_received_at = datetime.utcnow()
                db.commit()
                db.refresh(db_check)
                return RunVobCheckResponse(
                    success=False,
                    patient_id=patient.id,
                    check_id=check_id,
                    is_active=None,
                    coverage_status=None,
                    error_message="Eligibility check returned no data from the payer. Please retry.",
                )

            # Parse response. Thread policy_context so the matcher can resolve
            # the entered policy's honest status when Stedi returns multiple
            # planStatus[] entries. ClickUp 86e12jq67.
            # `requested_service_type_codes=None` — RunVobCheckRequest carries
            # no STC field, so CRM-VOB opts out of the matcher's STC pre-filter.
            # Refinements 2 (ditto-strip) and 3 (lone-Active fallback) still apply.
            parsed = stedi_service.parse_response(
                response_payload,
                policy_context={
                    "group_number": policy.group_number,
                    "plan_name": policy.plan_name,
                    "payer_name": policy.payer_name,
                },
                requested_service_type_codes=None,
                member_id=policy.member_id,
            )

            # Apply the shared BCBS routing pipeline — the same brain smart_verify
            # and check_eligibility use: hub fallback / wrong-route self-heal,
            # administered_by promotion + prefix learning, the in-request thin→direct
            # upgrade, and the FEP / BH-carve-out retries. Without this the CRM VOB
            # returned thin BlueCard-hub benefits for BlueCard members and never
            # learned/converged the home plan. route_was_prefix_resolved=False: the
            # payer was user-picked, so a member-not-found is a data issue we surface
            # (the provider-AAA 43/50/51/52 hub fallback still fires).
            _routing = await run_bcbs_routing(
                db=db,
                parsed=parsed,
                response_payload=response_payload,
                request_payload=request_payload,
                check_label=f"CRM VOB {check_id}",
                routed_payer_id=request.payer_id,
                member_id=policy.member_id,
                first_name=request.first_name,
                last_name=request.last_name,
                date_of_birth=dob,
                gender=request.gender,
                service_type_codes=None,
                route_was_prefix_resolved=False,
                subscriber_first_name=request.subscriber_first_name,
                subscriber_last_name=request.subscriber_last_name,
                subscriber_dob=date_type.fromisoformat(request.subscriber_dob) if request.subscriber_dob else None,
                subscriber_relationship=request.subscriber_relationship or "self",
                provider_name=provider_name,
                provider_npi=provider_npi,
                provider_taxonomy=provider_taxonomy,
                policy_context={
                    "group_number": policy.group_number,
                    "plan_name": policy.plan_name,
                    "payer_name": policy.payer_name,
                },
            )
            parsed = _routing.parsed
            response_payload = _routing.response_payload
            request_payload = _routing.request_payload
            # Persist the resolved home-plan routing on the policy so the saved
            # record + future checks reflect the actual payer. FK-guarded for a
            # freshly-learned home plan not yet in this env's ben_payers directory.
            if _routing.resolved_payer_id and _routing.resolved_payer_id != policy.payer_id:
                _ensure_ben_payer(
                    db, _routing.resolved_payer_id,
                    parsed.get("payer_name_from_response") or policy.payer_name,
                )
                policy.payer_id = _routing.resolved_payer_id

            # Update check record with results — mirror the field set written by
            # POST /ben/eligibility/check so the CRM-launched flow surfaces OON,
            # family, MH/SA, subscriber, and dependent data instead of silently
            # dropping it. Previously this block only persisted in-network
            # remaining/copay/coinsurance, which is why OON tabs and "policy is
            # in subscriber X's name" warnings never lit up for CRM checks.
            db_check.request_payload = request_payload
            db_check.response_payload = response_payload
            db_check.status = "success" if parsed.get("status") == "success" else "error"
            db_check.response_received_at = datetime.utcnow()

            db_check.stedi_eligibility_search_id = parsed.get("stedi_eligibility_search_id")
            db_check.stedi_trace_id = parsed.get("stedi_trace_id")

            # Coverage status
            db_check.is_active = parsed.get("is_active")
            db_check.coverage_status = parsed.get("coverage_status")
            db_check.matched_plan_status = parsed.get("matched_plan_status")
            db_check.matched_plan_details = parsed.get("matched_plan_details")
            db_check.other_active_plans = parsed.get("other_active_plans")
            db_check.payer_error_code = parsed.get("payer_error_code")
            db_check.payer_error_description = parsed.get("payer_error_description")
            db_check.payer_error_resolution = parsed.get("payer_error_resolution")
            db_check.payer_error_location = parsed.get("payer_error_location")
            db_check.plan_name = parsed.get("plan_name")
            db_check.plan_type = parsed.get("plan_type")
            db_check.plan_begin_date = parsed.get("plan_begin_date")
            db_check.plan_end_date = parsed.get("plan_end_date")

            # Subscriber / dependent — capturing this is what makes the
            # patient-vs-policyholder mismatch detectable downstream.
            db_check.subscriber_name = parsed.get("subscriber_name")
            db_check.subscriber_member_id = parsed.get("subscriber_member_id")
            db_check.subscriber_group_number = parsed.get("subscriber_group_number")
            db_check.subscriber_address = parsed.get("subscriber_address")
            db_check.subscriber_dob_from_response = parsed.get("subscriber_dob_from_response")
            db_check.subscriber_gender_from_response = parsed.get("subscriber_gender_from_response")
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

            # In-network deductible / OOP — totals + met + remaining, individual + family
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

            # Copay / coinsurance
            db_check.copay_amount = parsed.get("copay_amount")
            db_check.coinsurance_percent = parsed.get("coinsurance_percent")

            # MH / SA specific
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

            # Out-of-network — the reason this fix exists. Aetna POS plans
            # routinely return distinct OON benefits; previously the CRM route
            # ran the parser, extracted these correctly, and then threw them
            # away.
            db_check.ind_deductible_oon_total = parsed.get("ind_deductible_oon_total")
            db_check.ind_deductible_oon_met = parsed.get("ind_deductible_oon_met")
            db_check.ind_deductible_oon_remaining = parsed.get("ind_deductible_oon_remaining")
            db_check.fam_deductible_oon_total = parsed.get("fam_deductible_oon_total")
            db_check.fam_deductible_oon_met = parsed.get("fam_deductible_oon_met")
            db_check.fam_deductible_oon_remaining = parsed.get("fam_deductible_oon_remaining")
            db_check.ind_oop_oon_max = parsed.get("ind_oop_oon_max")
            db_check.ind_oop_oon_met = parsed.get("ind_oop_oon_met")
            db_check.ind_oop_oon_remaining = parsed.get("ind_oop_oon_remaining")
            db_check.fam_oop_oon_max = parsed.get("fam_oop_oon_max")
            db_check.fam_oop_oon_met = parsed.get("fam_oop_oon_met")
            db_check.fam_oop_oon_remaining = parsed.get("fam_oop_oon_remaining")
            db_check.copay_oon_amount = parsed.get("copay_oon_amount")
            db_check.coinsurance_oon_percent = parsed.get("coinsurance_oon_percent")
            db_check.mh_copay_oon = parsed.get("mh_copay_oon")
            db_check.mh_coinsurance_oon_percent = parsed.get("mh_coinsurance_oon_percent")
            db_check.sa_copay_oon = parsed.get("sa_copay_oon")
            db_check.sa_coinsurance_oon_percent = parsed.get("sa_coinsurance_oon_percent")
            db_check.mh_inpatient_days_oon_allowed = parsed.get("mh_inpatient_days_oon_allowed")
            db_check.mh_inpatient_days_oon_remaining = parsed.get("mh_inpatient_days_oon_remaining")
            db_check.mh_outpatient_visits_oon_allowed = parsed.get("mh_outpatient_visits_oon_allowed")
            db_check.mh_outpatient_visits_oon_remaining = parsed.get("mh_outpatient_visits_oon_remaining")
            db_check.sa_inpatient_days_oon_allowed = parsed.get("sa_inpatient_days_oon_allowed")
            db_check.sa_inpatient_days_oon_remaining = parsed.get("sa_inpatient_days_oon_remaining")
            db_check.sa_detox_days_oon_allowed = parsed.get("sa_detox_days_oon_allowed")
            db_check.sa_detox_days_oon_remaining = parsed.get("sa_detox_days_oon_remaining")

            # Hospital / urgent care / ER / pharmacy
            db_check.hospital_inpatient_copay = parsed.get("hospital_inpatient_copay")
            db_check.hospital_inpatient_coinsurance = parsed.get("hospital_inpatient_coinsurance")
            db_check.hospital_outpatient_copay = parsed.get("hospital_outpatient_copay")
            db_check.hospital_outpatient_coinsurance = parsed.get("hospital_outpatient_coinsurance")
            db_check.urgent_care_copay = parsed.get("urgent_care_copay")
            db_check.er_copay = parsed.get("er_copay")
            db_check.pharmacy_deductible = parsed.get("pharmacy_deductible")
            db_check.pharmacy_deductible_remaining = parsed.get("pharmacy_deductible_remaining")

            # Carve-outs and delegated administrators
            db_check.administered_by_name = parsed.get("administered_by_name")
            db_check.administered_by_id = parsed.get("administered_by_id")

            db_check.prior_auth_required = parsed.get("prior_auth_required")
            db_check.prior_auth_phone = parsed.get("prior_auth_phone")
            db_check.payer_notes = parsed.get("payer_notes")

            # Persist per-benefit detail rows so In-Network and Out-of-Network
            # tabs render data after a CRM-launched check (was previously only
            # saved by /ben/eligibility/check and Smart Verify).
            try:
                for benefit_data in stedi_service.extract_benefits(response_payload):
                    db.add(BenBenefit(
                        id=benefit_data.get("id") or str(uuid.uuid4()),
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
                        plan_coverage=benefit_data.get("plan_coverage"),
                        insurance_type_code=benefit_data.get("insurance_type_code"),
                        insurance_type=benefit_data.get("insurance_type"),
                        description=benefit_data.get("description"),
                        message_text=benefit_data.get("message_text"),
                        benefits_date_info=benefit_data.get("benefits_date_info"),
                        place_of_service=benefit_data.get("place_of_service"),
                        place_of_service_code=benefit_data.get("place_of_service_code"),
                        **({"organization_id": org_id} if org_id else {}),
                    ))
            except Exception as benefit_err:
                logger.warning(
                    f"VOB check {check_id}: benefit extraction failed (check still saved): {benefit_err}"
                )

            # Sync the lead's B.E.N. eligibility snapshot. lead.vob_status /
            # vob_verified are NOT touched here — those reflect the workflow
            # status of a CRMVOBRecord, which is only created when the user
            # explicitly clicks "Add to VOB Queue" (POST .../vobs/from-check).
            lead.vob_checked_at = datetime.utcnow()
            lead.ben_patient_id = patient.id
            lead.ben_eligibility_check_id = check_id
            lead.ben_payer_name = db_check.payer_name_from_response or request.payer_name
            lead.ben_plan_name = db_check.plan_name
            lead.ben_coverage_status = db_check.coverage_status
            lead.ben_is_active = db_check.is_active
            lead.ben_deductible_remaining = db_check.ind_deductible_remaining
            lead.ben_oop_remaining = db_check.ind_oop_remaining
            lead.ben_copay_amount = db_check.copay_amount
            lead.ben_coinsurance_percent = db_check.coinsurance_percent
            lead.ben_prior_auth_required = db_check.prior_auth_required
            lead.ben_last_sync_at = datetime.utcnow()

            # Autofill the primary Insurance Information section from the
            # VOB inputs so the rep doesn't have to type the same payer +
            # member ID + subscriber details twice. We ONLY fill blanks —
            # never overwrite a value the rep already entered, since they
            # may have made manual corrections (e.g. canonical payer name
            # vs the Stedi-returned alias) we shouldn't stomp on.
            def _fill_blank(attr: str, value):
                if value in (None, ""):
                    return
                current = getattr(lead, attr, None)
                if current in (None, ""):
                    setattr(lead, attr, value)

            _fill_blank("insurance_name", request.payer_name)
            _fill_blank("member_id", request.member_id)
            _fill_blank("group_id", request.group_number)
            _fill_blank("plan_type", db_check.plan_type)

            # Subscriber details: if the modal submitted the patient AS the
            # subscriber (subscriber_first_name None → relationship='self'),
            # use the patient name. Otherwise use the separately-entered
            # subscriber fields.
            sub_first = request.subscriber_first_name or request.first_name
            sub_last = request.subscriber_last_name or request.last_name
            sub_name = f"{sub_first} {sub_last}".strip() if (sub_first or sub_last) else None
            _fill_blank("subscriber_name", sub_name)
            _fill_blank(
                "subscriber_relationship",
                request.subscriber_relationship or ("self" if not request.subscriber_first_name else None),
            )
            _fill_blank("subscriber_dob", request.subscriber_dob)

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
                plan_type=db_check.plan_type,
                subscriber_name=db_check.subscriber_name,
                ind_deductible_remaining=float(db_check.ind_deductible_remaining) if db_check.ind_deductible_remaining else None,
                ind_oop_remaining=float(db_check.ind_oop_remaining) if db_check.ind_oop_remaining else None,
                copay_amount=float(db_check.copay_amount) if db_check.copay_amount else None,
                coinsurance_percent=float(db_check.coinsurance_percent) if db_check.coinsurance_percent else None,
                ind_deductible_oon_remaining=float(db_check.ind_deductible_oon_remaining) if db_check.ind_deductible_oon_remaining else None,
                ind_oop_oon_remaining=float(db_check.ind_oop_oon_remaining) if db_check.ind_oop_oon_remaining else None,
                fam_deductible_oon_remaining=float(db_check.fam_deductible_oon_remaining) if db_check.fam_deductible_oon_remaining else None,
                fam_oop_oon_remaining=float(db_check.fam_oop_oon_remaining) if db_check.fam_oop_oon_remaining else None,
                copay_oon_amount=float(db_check.copay_oon_amount) if db_check.copay_oon_amount else None,
                coinsurance_oon_percent=float(db_check.coinsurance_oon_percent) if db_check.coinsurance_oon_percent else None,
                prior_auth_required=db_check.prior_auth_required,
                payer_error_code=db_check.payer_error_code,
                payer_error_description=db_check.payer_error_description,
                payer_error_resolution=db_check.payer_error_resolution,
                payer_error_location=db_check.payer_error_location,
                payer_error_user_message=aaa_user_message(
                    db_check.payer_error_code, db_check.payer_error_description
                ) if db_check.payer_error_code else None,
                vob_record_id=None,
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


@router.post("/leads/{lead_id}/vobs/from-check/{check_id}", response_model=VOBResponse)
async def create_vob_from_eligibility_check(
    lead_id: int = Path(..., description="Lead database ID"),
    check_id: str = Path(..., description="BenEligibilityCheck UUID"),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Promote a saved B.E.N. eligibility check into a CRMVOBRecord in the queue.

    Called from the Run VOB modal's "Add to VOB Queue" button after the user
    has reviewed the eligibility result. Replaces the previous behavior where
    every Stedi response auto-created a queue entry (including AAA-rejected
    and Mixed/Unknown responses that gave billers no actionable info).
    """
    from sqlalchemy.exc import IntegrityError

    org_id = get_org_id_for_user(user, app_db)

    lead_q = db.query(CRMLead).filter(CRMLead.id == lead_id)
    if org_id:
        lead_q = lead_q.filter(CRMLead.organization_id == org_id)
    lead = lead_q.first()
    if not lead:
        raise HTTPException(status_code=404, detail="Prospect not found")

    check = db.query(BenEligibilityCheck).filter(BenEligibilityCheck.id == check_id).first()
    if not check:
        raise HTTPException(status_code=404, detail="Eligibility check not found")
    if org_id and check.organization_id and check.organization_id != org_id:
        raise HTTPException(status_code=403, detail="Access denied")

    # Pre-check + partial unique index (migration 196) protects against the
    # race when two Add-to-Queue clicks fire simultaneously.
    existing = db.query(CRMVOBRecord).filter(
        CRMVOBRecord.ben_eligibility_check_id == check_id
    ).first()
    if existing:
        return _to_response(existing)

    derived_status, derived_verified = derive_vob_status_from_eligibility(check)

    policy = db.query(BenInsurancePolicy).filter(
        BenInsurancePolicy.id == check.policy_id
    ).first() if check.policy_id else None

    vob_record = CRMVOBRecord(
        id=str(uuid.uuid4()),
        organization_id=lead.organization_id,
        lead_id=lead_id,
        ben_eligibility_check_id=check_id,
        pulled_by_user_id=None,
        pulled_at=None,
        insurance_provider=check.payer_name_from_response or (policy.payer_name if policy else None),
        member_id=policy.member_id if policy else None,
        plan_type=check.plan_type,
        status=derived_status,
        deductible=float(check.ind_deductible_total) if check.ind_deductible_total else None,
        deductible_met=float(check.ind_deductible_met) if check.ind_deductible_met else None,
        out_of_pocket_max=float(check.ind_oop_max) if check.ind_oop_max else None,
        oop_met=float(check.ind_oop_met) if check.ind_oop_met else None,
        coinsurance_percent=int(check.coinsurance_percent) if check.coinsurance_percent else None,
        copay=float(check.copay_amount) if check.copay_amount else None,
        facility_name=lead.facility_name,
        notes=f"Added to queue by user from B.E.N. check {check_id[:8]}.",
    )
    db.add(vob_record)

    sync_lead_from_vob_status(lead, derived_status, set_checked_at=True)
    if derived_verified is False:
        lead.vob_verified = False

    # Auto-advance the lead's pipeline stage to "pending_vob" if it's still
    # at a pre-VOB stage. Mirrors the SF-parity workflow: once a VOB has
    # been submitted to the queue, the lead is no longer in early funnel.
    # Skip if the lead is already at or past pending_vob — we don't want
    # to downgrade leads that are already Approved/Admitted/Closed.
    # Stage labels follow the FALLBACK_STATUS_TO_LABEL mapping from
    # commit fd4101b2 (2026-05-28). Everything in the "Needs F/U" and
    # "Needs Assessment" buckets is pre-VOB.
    # Stages BEFORE Pending VOB in the canonical pipeline (mirrors
    # FALLBACK_STATUS_TO_LABEL in opportunities.py — keep these two
    # lists in sync). Match against `.strip().lower()` so picklist
    # casing variants and trailing whitespace don't escape the gate.
    # Includes the legacy "prospect" status from the pre-2026-05-29
    # intake funnel so older leads still auto-advance correctly.
    _PRE_VOB_STAGES = {
        # Needs F/U
        "new", "open", "needs_followup", "needs follow up",
        "attempted contact", "added to dialer", "missed call",
        # Needs Assessment
        "contacted", "needs_assessment", "needs assessment", "engaged",
        "working", "working - contacted", "in progress", "qualified",
        "needs follow up - insurance", "needs follow up - private pay",
        # Legacy intake status (retired 2026-05-29 — old leads may still have it)
        "prospect",
    }
    current_stage = (lead.status or "").strip().lower()
    if not current_stage or current_stage in _PRE_VOB_STAGES:
        lead.status = "pending_vob"

    try:
        db.commit()
    except IntegrityError:
        # Race lost — another request inserted first. Return whichever row won.
        db.rollback()
        existing = db.query(CRMVOBRecord).filter(
            CRMVOBRecord.ben_eligibility_check_id == check_id
        ).first()
        if existing:
            return _to_response(existing)
        raise

    db.refresh(vob_record)

    dispatch_vob_status_change_notifications(
        db, vob_record, lead, old_status=None,
        new_status=derived_status, org_id=lead.organization_id,
    )

    logger.info(
        f"User-promoted VOB {vob_record.id} for lead {lead_id} from check "
        f"{check_id[:8]} at status={derived_status}"
    )

    return _to_response(vob_record)
