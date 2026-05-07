"""
B.E.N. Widget API - Widget and admin/backfill endpoints

Contains endpoints for:
- POST /widget/verify - Quick eligibility verification for embedded widget
- POST /analytics/backfill-plan-types - Backfill plan types from stored responses
"""
import os
import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, HTTPException, Depends
from loguru import logger
from pydantic import BaseModel as PydanticBaseModel
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.sqlalchemy_models import (
    BenPayer,
    BenPatient,
    BenInsurancePolicy,
    BenEligibilityCheck,
)
from app.services.stedi_service import stedi_service
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
from app.core.pii_encryption import compute_pii_hash

router = APIRouter(tags=["B.E.N. - Widget"])


# =============================================================================
# WIDGET SCHEMAS
# =============================================================================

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


# =============================================================================
# WIDGET ENDPOINTS
# =============================================================================

@router.post("/widget/verify", response_model=WidgetVerifyResponse)
async def widget_verify_eligibility(
    request: WidgetVerifyRequest,
    db: Session = Depends(get_db),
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
    try:
        # Parse date of birth
        try:
            dob = datetime.strptime(request.date_of_birth, "%Y-%m-%d").date()
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid date format. Use YYYY-MM-DD")

        # Look for existing patient by name hash + DOB hash
        fn_hash = compute_pii_hash(request.first_name.strip(), "name")
        ln_hash = compute_pii_hash(request.last_name.strip(), "name")
        dob_hash = compute_pii_hash(str(dob), "default")
        existing_patient = db.query(BenPatient).filter(
            BenPatient.first_name_hash == fn_hash,
            BenPatient.last_name_hash == ln_hash,
            BenPatient.dob_hash == dob_hash,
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
                first_name_hash=compute_pii_hash(request.first_name.strip(), "name"),
                last_name_hash=compute_pii_hash(request.last_name.strip(), "name"),
                dob_hash=compute_pii_hash(str(dob), "default"),
                phone_hash=compute_pii_hash(request.phone, "phone") if request.phone else None,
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
                member_id_hash=compute_pii_hash(request.member_id, "default"),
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
            # Sentinel — widget is unauthenticated, so there is no user.id.
            # Distinguishes widget-originated checks from authenticated ones
            # that legitimately failed to record a user.
            requested_by="widget",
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
    db: Session = Depends(get_db),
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
