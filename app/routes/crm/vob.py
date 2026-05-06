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
from app.models.crm_models import CRMLead
from app.models.sqlalchemy_models import (
    User,
    BenPatient,
    BenInsurancePolicy,
    BenEligibilityCheck,
)
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter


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
        HTTPException 404: If the lead is not found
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
        HTTPException 404: If the lead is not found
        HTTPException 400: If the date_of_birth format is invalid
        HTTPException 500: If there's an error running the VOB check
    """
    from app.services.stedi_service import stedi_service

    try:
        org_id = get_org_id_for_user(user, app_db)

        # Get the lead
        query = db.query(CRMLead).filter(CRMLead.id == lead_id)
        if org_id:
            query = query.filter(CRMLead.organization_id == org_id)
        lead = query.first()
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
                lead_id=str(lead.id),  # Integer PK → string (ben_patients.lead_id is String(36))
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

            # Parse response. Thread policy_context so the matcher can resolve
            # the entered policy's honest status when Stedi returns multiple
            # planStatus[] entries. ClickUp 86e12jq67.
            parsed = stedi_service.parse_response(
                response_payload,
                policy_context={
                    "group_number": policy.group_number,
                    "plan_name": policy.plan_name,
                    "payer_name": policy.payer_name,
                },
            )

            # Update check record with results
            db_check.request_payload = request_payload
            db_check.response_payload = response_payload
            db_check.status = "success" if parsed.get("status") == "success" else "error"
            db_check.response_received_at = datetime.utcnow()
            db_check.is_active = parsed.get("is_active")
            db_check.coverage_status = parsed.get("coverage_status")
            db_check.matched_plan_status = parsed.get("matched_plan_status")
            db_check.matched_plan_details = parsed.get("matched_plan_details")
            db_check.other_active_plans = parsed.get("other_active_plans")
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
