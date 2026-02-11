"""
B.E.N. Patients API - Patient and Insurance Policy CRUD

Endpoints for managing patient records and their insurance policies.
"""
import uuid
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, HTTPException, status, Depends, Query
from loguru import logger
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
from app.models.sqlalchemy_models import BenPatient, BenInsurancePolicy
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
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """
    Create a new patient record.
    """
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
    )

    db.add(db_patient)
    db.commit()
    db.refresh(db_patient)

    logger.info(f"Created patient: {db_patient.id} - {db_patient.last_name}, {db_patient.first_name}")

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
    for field, value in update_data.items():
        setattr(patient, field, value)

    patient.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(patient)

    return PatientResponse.model_validate(patient)


@router.delete("/patients/{patient_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_patient(
    patient_id: str,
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
    db.commit()

    logger.info(f"Deleted patient: {patient_id}")


# =============================================================================
# INSURANCE POLICY ENDPOINTS
# =============================================================================

@router.post("/policies", response_model=InsurancePolicyResponse, status_code=status.HTTP_201_CREATED)
async def create_policy(
    policy: InsurancePolicyCreate,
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
    for field, value in update_data.items():
        setattr(policy, field, value)

    policy.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(policy)

    return InsurancePolicyResponse.model_validate(policy)


@router.delete("/policies/{policy_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_policy(
    policy_id: str,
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
    db.commit()

    logger.info(f"Deleted policy: {policy_id}")
