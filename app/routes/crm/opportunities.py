"""CRM Opportunities API — native first-class Opportunity object.

Distinct from crm_enhancement (active leads) and from
organization_salesforce_opportunities (read-only SF sync mirror).
Records are created via the Import Wizard or manually by users.

Endpoints:
- GET    /crm/opportunities               list with filters + pagination
- POST   /crm/opportunities               create one manually
- GET    /crm/opportunities/{id}          detail
- PATCH  /crm/opportunities/{id}          update
- DELETE /crm/opportunities/{id}          soft delete
- POST   /crm/opportunities/{id}/restore  restore soft-deleted
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Path, Request
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy import desc, asc, or_, and_, func
from sqlalchemy.orm import Session

from .helpers import get_user_or_api_key, get_org_id_for_user
from app.db.session import get_db
from app.models.crm_models import CRMOpportunity
from app.models.sqlalchemy_models import CRMEnhancement
from app.services.audit_service import (
    log_audit, get_client_ip,
    ACTION_CREATE, ACTION_UPDATE, ACTION_DELETE,
)

router = APIRouter(tags=["CRM - Opportunities"])


# =============================================================================
# SCHEMAS
# =============================================================================

class OpportunityBase(BaseModel):
    name: str
    stage_name: Optional[str] = None
    amount: Optional[Decimal] = None
    probability: Optional[Decimal] = None
    expected_revenue: Optional[Decimal] = None
    close_date: Optional[datetime] = None
    is_closed: Optional[bool] = False
    is_won: Optional[bool] = False
    opportunity_type: Optional[str] = None
    lead_source: Optional[str] = None
    next_step: Optional[str] = None
    description: Optional[str] = None
    contact_name: Optional[str] = None
    contact_phone: Optional[str] = None
    contact_email: Optional[str] = None
    facility_name: Optional[str] = None
    gclid: Optional[str] = None
    utm_source: Optional[str] = None
    utm_medium: Optional[str] = None
    utm_campaign: Optional[str] = None
    lead_id: Optional[int] = None
    contact_id: Optional[str] = None
    account_id: Optional[str] = None
    owner_user_id: Optional[int] = None
    custom_fields: Optional[Dict[str, Any]] = None


class OpportunityCreate(OpportunityBase):
    pass


class OpportunityUpdate(BaseModel):
    name: Optional[str] = None
    stage_name: Optional[str] = None
    amount: Optional[Decimal] = None
    probability: Optional[Decimal] = None
    expected_revenue: Optional[Decimal] = None
    close_date: Optional[datetime] = None
    is_closed: Optional[bool] = None
    is_won: Optional[bool] = None
    opportunity_type: Optional[str] = None
    lead_source: Optional[str] = None
    next_step: Optional[str] = None
    description: Optional[str] = None
    contact_name: Optional[str] = None
    contact_phone: Optional[str] = None
    contact_email: Optional[str] = None
    facility_name: Optional[str] = None
    gclid: Optional[str] = None
    utm_source: Optional[str] = None
    utm_medium: Optional[str] = None
    utm_campaign: Optional[str] = None
    lead_id: Optional[int] = None
    contact_id: Optional[str] = None
    account_id: Optional[str] = None
    owner_user_id: Optional[int] = None
    custom_fields: Optional[Dict[str, Any]] = None


def _lead_to_opp_dict(lead: CRMEnhancement) -> dict:
    """Synthesize an opportunity-like response from a lead.

    The frontend uses OpportunityDetail as the lead detail view and navigates
    with lead IDs. When no linked opportunity exists, return the lead data in
    the same shape so the page renders correctly.  All lead-specific fields
    are included under a ``lead_data`` key so the frontend can render the
    full Salesforce-parity detail sections.
    """
    return {
        # --- standard opportunity shape ---
        "id": str(lead.id),
        "organization_id": lead.organization_id,
        "lead_id": lead.id,
        "contact_id": None,
        "account_id": None,
        "name": lead.contact_name or f"Lead #{lead.id}",
        "stage_name": lead.status or "new",
        "amount": None,
        "probability": None,
        "expected_revenue": None,
        "close_date": None,
        "is_closed": lead.status in ("admitted", "closed_lost", "disqualified"),
        "is_won": lead.status == "admitted",
        "opportunity_type": None,
        "lead_source": lead.lead_source,
        "next_step": None,
        "description": lead.notes,
        "contact_name": lead.contact_name,
        "contact_phone": lead.contact_phone,
        "contact_email": lead.contact_email,
        "facility_name": getattr(lead, "facility_name", None),
        "gclid": lead.gclid,
        "utm_source": None,
        "utm_medium": None,
        "utm_campaign": None,
        "salesforce_id": None,
        "source_crm": "lead",
        "custom_fields": getattr(lead, "custom_fields", None) or {},
        "owner_user_id": getattr(lead, "owner_user_id", None),
        "created_by_user_id": getattr(lead, "created_by_user_id", None),
        "is_deleted": False,
        "deleted_at": None,
        "created_at": lead.created_at.isoformat() if lead.created_at else None,
        "updated_at": lead.updated_at.isoformat() if lead.updated_at else None,
        # --- full lead fields (only present when source_crm == "lead") ---
        "lead_data": {
            "status": lead.status,
            "disposition": getattr(lead, "disposition", None),
            "facility_name": getattr(lead, "facility_name", None),
            "lead_status_flag": getattr(lead, "lead_status_flag", "none"),
            "lead_score": getattr(lead, "lead_score", 0),
            "vob_verified": lead.vob_verified,
            "vob_status": lead.vob_status,
            "admitted": lead.admitted,
            "rate": lead.rate,
            "call_note": getattr(lead, "call_note", None),
            "chat_id": getattr(lead, "chat_id", None),
            "contact_address": lead.contact_address,
            "contact_city": lead.contact_city,
            "contact_state": lead.contact_state,
            "contact_zip": lead.contact_zip,
            "campaign_id": lead.campaign_id,
            "campaign_name": lead.campaign_name,
            "ad_group_name": lead.ad_group_name,
            "assigned_to_user_id": getattr(lead, "assigned_to_user_id", None),
            "closer_user_id": getattr(lead, "closer_user_id", None),
            "lead_owner_user_id": getattr(lead, "lead_owner_user_id", None),
            "next_follow_up_at": lead.next_follow_up_at.isoformat() if lead.next_follow_up_at else None,
            "follow_up_notes": getattr(lead, "follow_up_notes", None),
            "last_activity_at": lead.last_activity_at.isoformat() if getattr(lead, "last_activity_at", None) else None,
            "ben_payer_name": getattr(lead, "ben_payer_name", None),
            "ben_plan_name": getattr(lead, "ben_plan_name", None),
            "ben_coverage_status": getattr(lead, "ben_coverage_status", None),
            "ben_is_active": getattr(lead, "ben_is_active", None),
            "ben_deductible_remaining": float(lead.ben_deductible_remaining) if getattr(lead, "ben_deductible_remaining", None) else None,
            "ben_oop_remaining": float(lead.ben_oop_remaining) if getattr(lead, "ben_oop_remaining", None) else None,
            "ben_copay_amount": float(lead.ben_copay_amount) if getattr(lead, "ben_copay_amount", None) else None,
            "ben_prior_auth_required": getattr(lead, "ben_prior_auth_required", None),
            "is_manual_entry": getattr(lead, "is_manual_entry", False),
            "match_method": lead.match_method,
            "attribution_channel": lead.attribution_channel,
        },
    }


def _opp_to_dict(opp: CRMOpportunity) -> dict:
    return {
        "id": opp.id,
        "organization_id": opp.organization_id,
        "lead_id": opp.lead_id,
        "contact_id": opp.contact_id,
        "account_id": opp.account_id,
        "name": opp.name,
        "stage_name": opp.stage_name,
        "amount": float(opp.amount) if opp.amount is not None else None,
        "probability": float(opp.probability) if opp.probability is not None else None,
        "expected_revenue": float(opp.expected_revenue) if opp.expected_revenue is not None else None,
        "close_date": opp.close_date.isoformat() if opp.close_date else None,
        "is_closed": opp.is_closed,
        "is_won": opp.is_won,
        "opportunity_type": opp.opportunity_type,
        "lead_source": opp.lead_source,
        "next_step": opp.next_step,
        "description": opp.description,
        "contact_name": opp.contact_name,
        "contact_phone": opp.contact_phone,
        "contact_email": opp.contact_email,
        "facility_name": opp.facility_name,
        "gclid": opp.gclid,
        "utm_source": opp.utm_source,
        "utm_medium": opp.utm_medium,
        "utm_campaign": opp.utm_campaign,
        "salesforce_id": opp.salesforce_id,
        "source_crm": opp.source_crm,
        "custom_fields": opp.custom_fields or {},
        "owner_user_id": opp.owner_user_id,
        "created_by_user_id": opp.created_by_user_id,
        "is_deleted": opp.is_deleted,
        "deleted_at": opp.deleted_at.isoformat() if opp.deleted_at else None,
        "created_at": opp.created_at.isoformat() if opp.created_at else None,
        "updated_at": opp.updated_at.isoformat() if opp.updated_at else None,
    }


# =============================================================================
# LIST
# =============================================================================

@router.get("/opportunities/")
async def list_opportunities(
    request: Request,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    search: Optional[str] = Query(None),
    stage_name: Optional[str] = Query(None),
    is_closed: Optional[bool] = Query(None),
    is_won: Optional[bool] = Query(None),
    lead_source: Optional[str] = Query(None),
    owner_user_id: Optional[int] = Query(None),
    sort_by: str = Query("created_at"),
    sort_order: str = Query("desc"),
    db: Session = Depends(get_db),
    auth=Depends(get_user_or_api_key),
):
    org_id = get_org_id_for_user(auth, db)

    q = db.query(CRMOpportunity).filter(
        CRMOpportunity.organization_id == org_id,
        CRMOpportunity.is_deleted == False,
    )

    if search:
        term = f"%{search}%"
        q = q.filter(or_(
            CRMOpportunity.name.ilike(term),
            CRMOpportunity.contact_name.ilike(term),
            CRMOpportunity.facility_name.ilike(term),
            CRMOpportunity.contact_email.ilike(term),
        ))
    if stage_name:
        q = q.filter(CRMOpportunity.stage_name == stage_name)
    if is_closed is not None:
        q = q.filter(CRMOpportunity.is_closed == is_closed)
    if is_won is not None:
        q = q.filter(CRMOpportunity.is_won == is_won)
    if lead_source:
        q = q.filter(CRMOpportunity.lead_source == lead_source)
    if owner_user_id is not None:
        q = q.filter(CRMOpportunity.owner_user_id == owner_user_id)

    total = q.count()

    sort_col = getattr(CRMOpportunity, sort_by, CRMOpportunity.created_at)
    q = q.order_by(desc(sort_col) if sort_order == "desc" else asc(sort_col))

    offset = (page - 1) * page_size
    opps = q.offset(offset).limit(page_size).all()

    return {
        "opportunities": [_opp_to_dict(o) for o in opps],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": max(1, (total + page_size - 1) // page_size),
    }


# =============================================================================
# CREATE
# =============================================================================

@router.post("/opportunities/")
async def create_opportunity(
    request: Request,
    body: OpportunityCreate,
    db: Session = Depends(get_db),
    auth=Depends(get_user_or_api_key),
):
    org_id = get_org_id_for_user(auth, db)
    user_id = auth.id if hasattr(auth, "id") else None

    opp = CRMOpportunity(
        id=str(uuid.uuid4()),
        organization_id=org_id,
        source_crm="manual",
        created_by_user_id=user_id,
        **{k: v for k, v in body.model_dump(exclude_none=True).items()},
    )
    db.add(opp)
    db.commit()
    db.refresh(opp)

    log_audit(db, org_id, user_id, ACTION_CREATE, "crm_opportunity",
              resource_id=opp.id,
              changes={"name": opp.name},
              ip_address=get_client_ip(request))

    return _opp_to_dict(opp)


# =============================================================================
# DETAIL
# =============================================================================

@router.get("/opportunities/{opp_id}")
async def get_opportunity(
    request: Request,
    opp_id: str = Path(...),
    db: Session = Depends(get_db),
    auth=Depends(get_user_or_api_key),
):
    org_id = get_org_id_for_user(auth, db)
    opp = db.query(CRMOpportunity).filter(
        CRMOpportunity.id == opp_id,
        CRMOpportunity.organization_id == org_id,
        CRMOpportunity.is_deleted == False,
    ).first()
    # Fallback: frontend often navigates with lead_id instead of opportunity id
    if not opp and opp_id.isdigit():
        opp = db.query(CRMOpportunity).filter(
            CRMOpportunity.lead_id == int(opp_id),
            CRMOpportunity.organization_id == org_id,
            CRMOpportunity.is_deleted == False,
        ).first()
    if opp:
        return _opp_to_dict(opp)
    # Final fallback: treat ID as a lead ID and synthesize an opportunity response
    if opp_id.isdigit():
        lead = db.query(CRMEnhancement).filter(
            CRMEnhancement.id == int(opp_id),
            CRMEnhancement.organization_id == org_id,
        ).first()
        if lead:
            return _lead_to_opp_dict(lead)
    raise HTTPException(status_code=404, detail="Opportunity not found")


# =============================================================================
# UPDATE
# =============================================================================

@router.patch("/opportunities/{opp_id}")
async def update_opportunity(
    request: Request,
    body: OpportunityUpdate,
    opp_id: str = Path(...),
    db: Session = Depends(get_db),
    auth=Depends(get_user_or_api_key),
):
    org_id = get_org_id_for_user(auth, db)
    user_id = auth.id if hasattr(auth, "id") else None

    opp = db.query(CRMOpportunity).filter(
        CRMOpportunity.id == opp_id,
        CRMOpportunity.organization_id == org_id,
        CRMOpportunity.is_deleted == False,
    ).first()
    if not opp and opp_id.isdigit():
        opp = db.query(CRMOpportunity).filter(
            CRMOpportunity.lead_id == int(opp_id),
            CRMOpportunity.organization_id == org_id,
            CRMOpportunity.is_deleted == False,
        ).first()
    if not opp:
        raise HTTPException(status_code=404, detail="Opportunity not found")

    changes = body.model_dump(exclude_none=True)
    if "custom_fields" in changes and opp.custom_fields:
        merged = {**opp.custom_fields, **changes["custom_fields"]}
        changes["custom_fields"] = merged

    for field, value in changes.items():
        setattr(opp, field, value)
    opp.updated_at = datetime.utcnow()

    db.commit()
    db.refresh(opp)

    log_audit(db, org_id, user_id, ACTION_UPDATE, "crm_opportunity",
              resource_id=opp.id,
              changes={"changed_fields": list(changes.keys())},
              ip_address=get_client_ip(request))

    return _opp_to_dict(opp)


# =============================================================================
# DELETE (soft)
# =============================================================================

@router.delete("/opportunities/{opp_id}")
async def delete_opportunity(
    request: Request,
    opp_id: str = Path(...),
    db: Session = Depends(get_db),
    auth=Depends(get_user_or_api_key),
):
    org_id = get_org_id_for_user(auth, db)
    user_id = auth.id if hasattr(auth, "id") else None

    opp = db.query(CRMOpportunity).filter(
        CRMOpportunity.id == opp_id,
        CRMOpportunity.organization_id == org_id,
        CRMOpportunity.is_deleted == False,
    ).first()
    if not opp and opp_id.isdigit():
        opp = db.query(CRMOpportunity).filter(
            CRMOpportunity.lead_id == int(opp_id),
            CRMOpportunity.organization_id == org_id,
            CRMOpportunity.is_deleted == False,
        ).first()
    if not opp:
        raise HTTPException(status_code=404, detail="Opportunity not found")

    opp.is_deleted = True
    opp.deleted_at = datetime.utcnow()
    opp.deleted_by_user_id = user_id
    db.commit()

    log_audit(db, org_id, user_id, ACTION_DELETE, "crm_opportunity",
              resource_id=opp.id,
              ip_address=get_client_ip(request))

    return {"ok": True}


# =============================================================================
# RESTORE
# =============================================================================

@router.post("/opportunities/{opp_id}/restore")
async def restore_opportunity(
    request: Request,
    opp_id: str = Path(...),
    db: Session = Depends(get_db),
    auth=Depends(get_user_or_api_key),
):
    org_id = get_org_id_for_user(auth, db)

    opp = db.query(CRMOpportunity).filter(
        CRMOpportunity.id == opp_id,
        CRMOpportunity.organization_id == org_id,
        CRMOpportunity.is_deleted == True,
    ).first()
    if not opp and opp_id.isdigit():
        opp = db.query(CRMOpportunity).filter(
            CRMOpportunity.lead_id == int(opp_id),
            CRMOpportunity.organization_id == org_id,
            CRMOpportunity.is_deleted == True,
        ).first()
    if not opp:
        raise HTTPException(status_code=404, detail="Deleted opportunity not found")

    opp.is_deleted = False
    opp.deleted_at = None
    opp.deleted_by_user_id = None
    db.commit()

    return _opp_to_dict(opp)


# =============================================================================
# STAGE SUMMARY (for pipeline bar)
# =============================================================================

@router.get("/opportunities/stats/by-stage")
async def opportunities_by_stage(
    request: Request,
    db: Session = Depends(get_db),
    auth=Depends(get_user_or_api_key),
):
    org_id = get_org_id_for_user(auth, db)

    rows = (
        db.query(
            CRMOpportunity.stage_name,
            func.count(CRMOpportunity.id).label("count"),
            func.sum(CRMOpportunity.amount).label("total_amount"),
        )
        .filter(
            CRMOpportunity.organization_id == org_id,
            CRMOpportunity.is_deleted == False,
        )
        .group_by(CRMOpportunity.stage_name)
        .all()
    )

    return [
        {
            "stage_name": r.stage_name or "Unknown",
            "count": r.count,
            "total_amount": float(r.total_amount) if r.total_amount else 0.0,
        }
        for r in rows
    ]
