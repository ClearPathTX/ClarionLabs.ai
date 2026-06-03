"""
B.E.N. Patients API - Patient and Insurance Policy CRUD

Endpoints for managing patient records and their insurance policies.
"""
import uuid
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, HTTPException, status, Depends, Query, Request
from loguru import logger
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
from app.services.audit_service import log_audit, compute_changes, get_client_ip, ACTION_CREATE, ACTION_UPDATE, ACTION_DELETE
from app.models.sqlalchemy_models import BenPatient, BenInsurancePolicy
from app.services.ben_eligibility_routing import _ensure_ben_payer
from app.core.pii_encryption import compute_pii_hash
from app.core.pii_masking import mask_name
from app.models.ben_schemas import (
    PatientCreate,
    PatientUpdate,
    PatientResponse,
    PatientWithPolicies,
    InsurancePolicyCreate,
    InsurancePolicyUpdate,
    InsurancePolicyResponse,
)

router = APIRouter(tags=["B.E.N. - Patients"])


# =============================================================================
# PATIENT ENDPOINTS
# =============================================================================

@router.post("/patients", response_model=PatientResponse, status_code=status.HTTP_201_CREATED)
async def create_patient(
    patient: PatientCreate,
    request: Request,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Create a new patient record.
    """
    try:
        db_patient = BenPatient(
            id=str(uuid.uuid4()),
            organization_id=ctx.org_id,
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
            # PII hash columns for searchability
            first_name_hash=compute_pii_hash(patient.first_name, "name"),
            last_name_hash=compute_pii_hash(patient.last_name, "name"),
            dob_hash=compute_pii_hash(str(patient.date_of_birth), "default"),
            phone_hash=compute_pii_hash(patient.phone, "phone") if patient.phone else None,
            email_hash=compute_pii_hash(patient.email, "email") if patient.email else None,
            ssn_last_four_hash=compute_pii_hash(patient.ssn_last_four, "default") if patient.ssn_last_four else None,
        )

        db.add(db_patient)
        log_audit(db, ctx.org_id, ctx.user.id, ACTION_CREATE, "BenPatient",
                  resource_id=db_patient.id, ip_address=get_client_ip(request))
        db.commit()
        db.refresh(db_patient)
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Failed to create patient for org {ctx.org_id}: {e}")
        raise HTTPException(status_code=400, detail=f"Failed to create patient: {e}")

    logger.info(f"Created patient: {db_patient.id} - {mask_name(db_patient.last_name)}")

    return PatientResponse.model_validate(db_patient)


@router.get("/patients", response_model=List[PatientResponse])
async def list_patients(
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
    search: Optional[str] = Query(None, description="Search by name"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    """
    List patients with optional search.
    """
    query = org_query(db, BenPatient, ctx.org_id)

    if search:
        # Try exact-match via hash first (e.g. full last name)
        name_hash = compute_pii_hash(search.strip(), "name")
        if name_hash:
            hash_matches = query.filter(
                (BenPatient.first_name_hash == name_hash) |
                (BenPatient.last_name_hash == name_hash)
            ).all()
            if hash_matches:
                return [PatientResponse.model_validate(p) for p in hash_matches]

        # Fallback: decrypt-and-filter (org-scoped, capped to prevent timeout)
        all_patients = query.limit(500).all()
        search_lower = search.strip().lower()
        patients = [
            p for p in all_patients
            if (p.first_name and search_lower in p.first_name.lower())
            or (p.last_name and search_lower in p.last_name.lower())
        ]
        patients = patients[offset:offset + limit]
    else:
        patients = query.offset(offset).limit(limit).all()

    return [PatientResponse.model_validate(p) for p in patients]


@router.get("/patients/{patient_id}", response_model=PatientWithPolicies)
async def get_patient(
    patient_id: str,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get a patient with their insurance policies.
    """
    patient = db.query(BenPatient).filter(
        BenPatient.id == patient_id,
        BenPatient.organization_id == ctx.org_id,
    ).first()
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
    request: Request,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Update a patient record.
    """
    patient = db.query(BenPatient).filter(
        BenPatient.id == patient_id,
        BenPatient.organization_id == ctx.org_id,
    ).first()
    if not patient:
        raise HTTPException(status_code=404, detail=f"Patient {patient_id} not found")

    update_data = patient_update.model_dump(exclude_unset=True)
    original = {k: getattr(patient, k) for k in update_data}
    for field, value in update_data.items():
        setattr(patient, field, value)

    # Recompute PII hashes for changed fields
    _hash_map = {
        "first_name": ("first_name_hash", "name"),
        "last_name": ("last_name_hash", "name"),
        "date_of_birth": ("dob_hash", "default"),
        "phone": ("phone_hash", "phone"),
        "email": ("email_hash", "email"),
        "ssn_last_four": ("ssn_last_four_hash", "default"),
    }
    for field, (hash_col, hash_type) in _hash_map.items():
        if field in update_data:
            val = update_data[field]
            setattr(patient, hash_col,
                    compute_pii_hash(str(val) if val else None, hash_type))

    patient.updated_at = datetime.utcnow()
    log_audit(db, ctx.org_id, ctx.user.id, ACTION_UPDATE, "BenPatient",
              resource_id=patient_id, ip_address=get_client_ip(request),
              changes=compute_changes(original, update_data))
    db.commit()
    db.refresh(patient)

    return PatientResponse.model_validate(patient)


@router.delete("/patients/{patient_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_patient(
    patient_id: str,
    request: Request,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Delete a patient and all associated records.
    """
    patient = db.query(BenPatient).filter(
        BenPatient.id == patient_id,
        BenPatient.organization_id == ctx.org_id,
    ).first()
    if not patient:
        raise HTTPException(status_code=404, detail=f"Patient {patient_id} not found")

    db.delete(patient)
    log_audit(db, ctx.org_id, ctx.user.id, ACTION_DELETE, "BenPatient",
              resource_id=patient_id, ip_address=get_client_ip(request))
    db.commit()

    logger.info(f"Deleted patient: {patient_id}")


# =============================================================================
# INSURANCE POLICY ENDPOINTS
# =============================================================================

@router.post("/policies", response_model=InsurancePolicyResponse, status_code=status.HTTP_201_CREATED)
async def create_policy(
    policy: InsurancePolicyCreate,
    request: Request,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Add an insurance policy to a patient.
    """
    # Verify patient exists and belongs to this org
    patient = db.query(BenPatient).filter(
        BenPatient.id == policy.patient_id,
        BenPatient.organization_id == ctx.org_id,
    ).first()
    if not patient:
        raise HTTPException(status_code=404, detail=f"Patient {policy.patient_id} not found")

    # Guard the payer FK: ben_payers mirrors the Stedi directory (synced
    # separately) — complete in prod, but a partial subset in fresh/local DBs. A
    # payer_id not present there would FK-violate this insert and 500 the request
    # (surfacing as "failed to fetch" in the UI). Idempotent stub insert; no-op
    # when the row already exists. Same guard the eligibility/CRM-VOB paths use.
    _ensure_ben_payer(db, policy.payer_id, policy.payer_name)

    db_policy = BenInsurancePolicy(
        id=str(uuid.uuid4()),
        organization_id=ctx.org_id,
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
        member_id_hash=compute_pii_hash(policy.member_id, "default"),
    )

    db.add(db_policy)
    log_audit(db, ctx.org_id, ctx.user.id, ACTION_CREATE, "BenInsurancePolicy",
              resource_id=db_policy.id, ip_address=get_client_ip(request))
    db.commit()
    db.refresh(db_policy)

    logger.info(f"Created policy: {db_policy.id} for patient {policy.patient_id}")

    return InsurancePolicyResponse.model_validate(db_policy)


@router.get("/policies/{policy_id}", response_model=InsurancePolicyResponse)
async def get_policy(
    policy_id: str,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Get a specific insurance policy.
    """
    # Join through patient to verify org ownership
    policy = db.query(BenInsurancePolicy).join(
        BenPatient, BenInsurancePolicy.patient_id == BenPatient.id
    ).filter(
        BenInsurancePolicy.id == policy_id,
        BenPatient.organization_id == ctx.org_id,
    ).first()
    if not policy:
        raise HTTPException(status_code=404, detail=f"Policy {policy_id} not found")

    return InsurancePolicyResponse.model_validate(policy)


@router.patch("/policies/{policy_id}", response_model=InsurancePolicyResponse)
async def update_policy(
    policy_id: str,
    policy_update: InsurancePolicyUpdate,
    request: Request,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Update an insurance policy.
    """
    # Join through patient to verify org ownership
    policy = db.query(BenInsurancePolicy).join(
        BenPatient, BenInsurancePolicy.patient_id == BenPatient.id
    ).filter(
        BenInsurancePolicy.id == policy_id,
        BenPatient.organization_id == ctx.org_id,
    ).first()
    if not policy:
        raise HTTPException(status_code=404, detail=f"Policy {policy_id} not found")

    update_data = policy_update.model_dump(exclude_unset=True)
    original = {k: getattr(policy, k) for k in update_data}
    for field, value in update_data.items():
        setattr(policy, field, value)

    # Recompute member_id hash if changed
    if "member_id" in update_data:
        policy.member_id_hash = compute_pii_hash(update_data["member_id"], "default")

    # Guard the payer FK when the payer is being changed (see create_policy).
    if "payer_id" in update_data:
        _ensure_ben_payer(db, policy.payer_id, policy.payer_name)

    policy.updated_at = datetime.utcnow()
    log_audit(db, ctx.org_id, ctx.user.id, ACTION_UPDATE, "BenInsurancePolicy",
              resource_id=policy_id, ip_address=get_client_ip(request),
              changes=compute_changes(original, update_data))
    db.commit()
    db.refresh(policy)

    return InsurancePolicyResponse.model_validate(policy)


@router.delete("/policies/{policy_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_policy(
    policy_id: str,
    request: Request,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Delete an insurance policy.
    """
    # Join through patient to verify org ownership
    policy = db.query(BenInsurancePolicy).join(
        BenPatient, BenInsurancePolicy.patient_id == BenPatient.id
    ).filter(
        BenInsurancePolicy.id == policy_id,
        BenPatient.organization_id == ctx.org_id,
    ).first()
    if not policy:
        raise HTTPException(status_code=404, detail=f"Policy {policy_id} not found")

    db.delete(policy)
    log_audit(db, ctx.org_id, ctx.user.id, ACTION_DELETE, "BenInsurancePolicy",
              resource_id=policy_id, ip_address=get_client_ip(request))
    db.commit()

    logger.info(f"Deleted policy: {policy_id}")
