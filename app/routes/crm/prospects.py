"""CRM Prospects API — pre-pipeline leads.

Prospects are CrmLead (lead) records with status='prospect'.
They share the same fields as opportunities but have no pipeline stages.
A prospect can be converted to an opportunity (status → 'new') which
places it at the start of the pipeline.

Endpoints:
- GET    /crm/prospects               list prospects
- POST   /crm/prospects               create a prospect
- GET    /crm/prospects/{id}          detail
- PATCH  /crm/prospects/{id}          update
- DELETE /crm/prospects/{id}          soft delete
- POST   /crm/prospects/{id}/restore  restore soft-deleted
- POST   /crm/prospects/{id}/convert  convert to opportunity
"""

import re
import uuid
from datetime import datetime
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Path, Request
from loguru import logger
from pydantic import BaseModel, field_validator
from sqlalchemy import desc, asc, or_
from sqlalchemy.orm import Session, load_only

from .helpers import (
    get_user_or_api_key,
    get_org_id_for_user,
    apply_facility_filter,
    check_facility_access,
    get_optional_facility_context,
    apply_facility_id_scope,
    check_lead_facility_id_access,
    resolve_write_facility_id,
)
from app.models.sqlalchemy_models import Organization
from .opportunities import (
    _LIST_COLUMNS,
    _lead_to_opp_dict,
    _build_stage_maps,
    OpportunityUpdate,
)
from app.db.session import get_db
from app.models.sqlalchemy_models import CrmLead
from app.core.facility_context import FacilityContext
from app.services.audit_service import (
    log_audit, get_client_ip,
    ACTION_CREATE, ACTION_UPDATE, ACTION_DELETE,
)

router = APIRouter(tags=["CRM - Prospects"])

PROSPECT_STATUS = "prospect"
# Statuses surfaced in the Prospects list view. 'new' is included so legacy
# CTM/Google/Meta auto-created leads (created with skip_prospect_stage=True)
# still appear in the intake queue alongside explicit prospects.
PROSPECT_LIST_STATUSES = ("prospect", "new")


# =============================================================================
# SERIALIZER
# =============================================================================

def _lead_to_prospect_dict(lead: CrmLead) -> dict:
    """Serialize a prospect-status lead. Same shape as an opportunity but
    with stage_name=None and source_crm='prospect'."""
    owner = (
        getattr(lead, "lead_owner_user_id", None)
        or getattr(lead, "assigned_to_user_id", None)
        or getattr(lead, "created_by_user_id", None)
    )

    return {
        "id": str(lead.id),
        "organization_id": lead.organization_id,
        "lead_id": lead.id,
        "contact_id": None,
        "account_id": None,
        "name": lead.contact_name or f"Prospect #{lead.id}",
        "stage_name": None,
        "amount": float(lead.rate) if getattr(lead, "rate", None) else None,
        "probability": float(getattr(lead, "probability", None)) if getattr(lead, "probability", None) else None,
        "expected_revenue": None,
        "close_date": None,
        "is_closed": False,
        "is_won": False,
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
        "source_crm": "prospect",
        "custom_fields": getattr(lead, "custom_fields", None) or {},
        "owner_user_id": owner,
        "created_by_user_id": getattr(lead, "created_by_user_id", None),
        "is_deleted": False,
        "deleted_at": None,
        "created_at": lead.created_at.isoformat() if lead.created_at else None,
        "updated_at": lead.updated_at.isoformat() if lead.updated_at else None,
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


# =============================================================================
# LIST
# =============================================================================

@router.get("/prospects/")
async def list_prospects(
    request: Request,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    search: Optional[str] = Query(None),
    lead_source: Optional[str] = Query(None),
    owner_user_id: Optional[int] = Query(None),
    sort_by: str = Query("created_at"),
    sort_order: str = Query("desc"),
    db: Session = Depends(get_db),
    auth=Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    org_id = get_org_id_for_user(auth, db)

    q = db.query(CrmLead).options(load_only(*_LIST_COLUMNS)).filter(
        CrmLead.organization_id == org_id,
        or_(CrmLead.is_deleted == False, CrmLead.is_deleted.is_(None)),
        CrmLead.status.in_(PROSPECT_LIST_STATUSES),
    )

    # --- facility scoping (non-admin users see only assigned facilities) ---
    q = apply_facility_filter(q, auth, db, CrmLead)
    # Substrate facility_id filter (Epic 12 Phase 3.7)
    q = apply_facility_id_scope(q, CrmLead, facility_ctx)

    # --- filters ---
    if search:
        search_term = search.strip()
        search_conditions = [
            CrmLead.lead_id.ilike(f"{search_term}%"),
            CrmLead.gclid.ilike(f"{search_term}%"),
            CrmLead.facility_name.ilike(f"%{search_term}%"),
        ]
        digits_only = re.sub(r"\D", "", search_term)
        if digits_only:
            from app.core.pii_encryption import compute_crm_phone_hash
            phone_hash = compute_crm_phone_hash(digits_only)
            if phone_hash:
                search_conditions.append(CrmLead.contact_phone_hash == phone_hash)
        if "@" in search_term:
            from app.core.pii_encryption import compute_pii_hash
            email_hash = compute_pii_hash(search_term, "email")
            if email_hash:
                search_conditions.append(CrmLead.contact_email_hash == email_hash)
        q = q.filter(or_(*search_conditions))

    if lead_source:
        q = q.filter(CrmLead.lead_source == lead_source)

    if owner_user_id is not None:
        q = q.filter(or_(
            CrmLead.lead_owner_user_id == owner_user_id,
            CrmLead.assigned_to_user_id == owner_user_id,
            CrmLead.created_by_user_id == owner_user_id,
        ))

    total = q.count()

    # --- sort ---
    sort_map = {
        "created_at": CrmLead.created_at,
        "updated_at": CrmLead.updated_at,
        "contact_name": CrmLead.contact_name,
        "facility_name": CrmLead.facility_name,
        "amount": CrmLead.rate,
        "lead_source": CrmLead.lead_source,
    }
    sort_col = sort_map.get(sort_by, CrmLead.created_at)
    q = q.order_by(desc(sort_col) if sort_order == "desc" else asc(sort_col))

    offset = (page - 1) * page_size
    leads = q.offset(offset).limit(page_size).all()

    return {
        "prospects": [_lead_to_prospect_dict(lead) for lead in leads],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": max(1, (total + page_size - 1) // page_size),
    }


# =============================================================================
# CREATE
# =============================================================================

class ProspectCreate(BaseModel):
    contact_name: Optional[str] = None
    contact_phone: Optional[str] = None
    contact_email: Optional[str] = None
    contact_address: Optional[str] = None
    contact_city: Optional[str] = None
    contact_state: Optional[str] = None
    contact_zip: Optional[str] = None
    lead_source: Optional[str] = None
    facility_name: Optional[str] = None
    notes: Optional[str] = None
    lead_owner_user_id: Optional[int] = None
    custom_fields: Optional[Dict[str, Any]] = None

    @field_validator("facility_name", mode="before")
    @classmethod
    def _normalize_facility_name(cls, v):
        if v is None:
            return None
        s = str(v).strip()
        if not s or s == "--None--":
            return None
        return s


@router.post("/prospects/")
async def create_prospect(
    request: Request,
    body: ProspectCreate,
    db: Session = Depends(get_db),
    auth=Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    org_id = get_org_id_for_user(auth, db)
    user_id = auth.id if hasattr(auth, "id") else None

    if not (body.contact_name or body.contact_phone or body.contact_email):
        raise HTTPException(status_code=400, detail="At least one of name, phone, or email is required")

    # Resolve facility_id (Epic 12 Phase 3.7).
    resolved_facility_id = resolve_write_facility_id(facility_ctx, None)

    from app.core.pii_encryption import compute_pii_hash, compute_crm_phone_hash

    lead = CrmLead(
        organization_id=org_id,
        facility_id=resolved_facility_id,
        lead_id=f"PROSPECT-{uuid.uuid4().hex[:12].upper()}",
        status=PROSPECT_STATUS,
        lead_source=body.lead_source,
        contact_name=body.contact_name,
        contact_phone=body.contact_phone,
        contact_email=body.contact_email,
        contact_address=body.contact_address,
        contact_city=body.contact_city,
        contact_state=body.contact_state,
        contact_zip=body.contact_zip,
        contact_phone_hash=compute_crm_phone_hash(body.contact_phone),
        contact_email_hash=compute_pii_hash(body.contact_email, "email") if body.contact_email else None,
        contact_name_hash=compute_pii_hash(body.contact_name, "name") if body.contact_name else None,
        notes=body.notes,
        facility_name=body.facility_name,
        lead_owner_user_id=body.lead_owner_user_id or user_id,
        created_by_user_id=user_id,
        is_manual_entry=True,
        custom_fields=body.custom_fields or {},
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
        last_activity_at=datetime.utcnow(),
    )
    db.add(lead)
    db.commit()
    db.refresh(lead)

    log_audit(db, org_id, user_id, ACTION_CREATE, "crm_prospect",
              resource_id=str(lead.id),
              changes={"contact_name": lead.contact_name},
              ip_address=get_client_ip(request))

    return _lead_to_prospect_dict(lead)


# =============================================================================
# DETAIL
# =============================================================================

@router.get("/prospects/{prospect_id}")
async def get_prospect(
    request: Request,
    prospect_id: str = Path(...),
    db: Session = Depends(get_db),
    auth=Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """Detail endpoint — returns full lead data (same shape as opportunity detail)
    so the ProspectDetail page can render all Salesforce-parity sections."""
    org_id = get_org_id_for_user(auth, db)

    if not prospect_id.isdigit():
        raise HTTPException(status_code=404, detail="Prospect not found")

    lead = db.query(CrmLead).filter(
        CrmLead.id == int(prospect_id),
        CrmLead.organization_id == org_id,
        CrmLead.status.in_(PROSPECT_LIST_STATUSES),
    ).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Prospect not found")
    check_facility_access(auth, lead, db)
    check_lead_facility_id_access(lead, facility_ctx)

    # Reuse the full opportunity serializer (includes all Salesforce-parity fields
    # in lead_data) then override the prospect-specific fields.
    result = _lead_to_opp_dict(lead)
    result["stage_name"] = None
    result["source_crm"] = "prospect"
    return result


# =============================================================================
# UPDATE
# =============================================================================

@router.patch("/prospects/{prospect_id}")
async def update_prospect(
    request: Request,
    body: OpportunityUpdate,
    prospect_id: str = Path(...),
    db: Session = Depends(get_db),
    auth=Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    org_id = get_org_id_for_user(auth, db)
    user_id = auth.id if hasattr(auth, "id") else None

    if not prospect_id.isdigit():
        raise HTTPException(status_code=404, detail="Prospect not found")

    lead = db.query(CrmLead).filter(
        CrmLead.id == int(prospect_id),
        CrmLead.organization_id == org_id,
        CrmLead.status.in_(PROSPECT_LIST_STATUSES),
    ).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Prospect not found")
    check_facility_access(auth, lead, db)
    check_lead_facility_id_access(lead, facility_ctx)

    changes = body.model_dump(exclude_none=True)
    changed_fields = []

    # Ignore stage_name changes — prospects have no stages
    changes.pop("stage_name", None)

    if "owner_user_id" in changes:
        lead.lead_owner_user_id = changes.pop("owner_user_id")
        changed_fields.append("lead_owner_user_id")
    if "contact_name" in changes:
        lead.contact_name = changes.pop("contact_name")
        from app.core.pii_encryption import compute_pii_hash
        lead.contact_name_hash = compute_pii_hash(lead.contact_name, "name")
        changed_fields.append("contact_name")
    if "contact_phone" in changes:
        lead.contact_phone = changes.pop("contact_phone")
        from app.core.pii_encryption import compute_crm_phone_hash
        lead.contact_phone_hash = compute_crm_phone_hash(lead.contact_phone)
        changed_fields.append("contact_phone")
    if "contact_email" in changes:
        lead.contact_email = changes.pop("contact_email")
        from app.core.pii_encryption import compute_pii_hash
        lead.contact_email_hash = compute_pii_hash(lead.contact_email, "email")
        changed_fields.append("contact_email")
    if "facility_name" in changes:
        lead.facility_name = changes.pop("facility_name")
        changed_fields.append("facility_name")
    if "lead_source" in changes:
        lead.lead_source = changes.pop("lead_source")
        changed_fields.append("lead_source")
    if "description" in changes:
        lead.notes = changes.pop("description")
        changed_fields.append("notes")

    now = datetime.utcnow()
    lead.updated_at = now
    if hasattr(lead, "last_modified_at"):
        lead.last_modified_at = now
    if hasattr(lead, "last_modified_by_user_id"):
        lead.last_modified_by_user_id = user_id

    db.commit()
    db.refresh(lead)

    log_audit(db, org_id, user_id, ACTION_UPDATE, "crm_prospect",
              resource_id=str(lead.id),
              changes={"changed_fields": changed_fields},
              ip_address=get_client_ip(request))

    return _lead_to_prospect_dict(lead)


# =============================================================================
# DELETE (soft)
# =============================================================================

@router.delete("/prospects/{prospect_id}")
async def delete_prospect(
    request: Request,
    prospect_id: str = Path(...),
    db: Session = Depends(get_db),
    auth=Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    org_id = get_org_id_for_user(auth, db)
    user_id = auth.id if hasattr(auth, "id") else None

    # Check org-level delete guard (same as leads.py)
    if org_id:
        org = db.query(Organization).filter(Organization.id == org_id).first()
        if org and (org.settings or {}).get("crm", {}).get("disable_lead_delete", False):
            raise HTTPException(status_code=403, detail="Deletion disabled for this organization. Use disposition instead.")

    if not prospect_id.isdigit():
        raise HTTPException(status_code=404, detail="Prospect not found")

    lead = db.query(CrmLead).filter(
        CrmLead.id == int(prospect_id),
        CrmLead.organization_id == org_id,
        CrmLead.status == PROSPECT_STATUS,
        or_(CrmLead.is_deleted == False, CrmLead.is_deleted.is_(None)),
    ).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Prospect not found")
    check_facility_access(auth, lead, db)
    check_lead_facility_id_access(lead, facility_ctx)

    lead.is_deleted = True
    lead.deleted_at = datetime.utcnow()
    if hasattr(lead, "deleted_by_user_id"):
        lead.deleted_by_user_id = user_id
    db.commit()

    log_audit(db, org_id, user_id, ACTION_DELETE, "crm_prospect",
              resource_id=str(lead.id),
              ip_address=get_client_ip(request))

    return {"ok": True}


# =============================================================================
# RESTORE
# =============================================================================

@router.post("/prospects/{prospect_id}/restore")
async def restore_prospect(
    request: Request,
    prospect_id: str = Path(...),
    db: Session = Depends(get_db),
    auth=Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    org_id = get_org_id_for_user(auth, db)

    if not prospect_id.isdigit():
        raise HTTPException(status_code=404, detail="Prospect not found")

    lead = db.query(CrmLead).filter(
        CrmLead.id == int(prospect_id),
        CrmLead.organization_id == org_id,
        CrmLead.status == PROSPECT_STATUS,
        CrmLead.is_deleted == True,
    ).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Deleted prospect not found")
    check_facility_access(auth, lead, db)
    check_lead_facility_id_access(lead, facility_ctx)

    lead.is_deleted = False
    lead.deleted_at = None
    if hasattr(lead, "deleted_by_user_id"):
        lead.deleted_by_user_id = None
    db.commit()

    return _lead_to_prospect_dict(lead)


# =============================================================================
# CONVERT TO OPPORTUNITY
# =============================================================================

@router.post("/prospects/{prospect_id}/convert")
async def convert_prospect_to_opportunity(
    request: Request,
    prospect_id: str = Path(...),
    db: Session = Depends(get_db),
    auth=Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """Change a prospect's status to 'new', moving it into the opportunities pipeline."""
    org_id = get_org_id_for_user(auth, db)
    user_id = auth.id if hasattr(auth, "id") else None

    if not prospect_id.isdigit():
        raise HTTPException(status_code=404, detail="Prospect not found")

    lead = db.query(CrmLead).filter(
        CrmLead.id == int(prospect_id),
        CrmLead.organization_id == org_id,
        CrmLead.status == PROSPECT_STATUS,
        or_(CrmLead.is_deleted == False, CrmLead.is_deleted.is_(None)),
    ).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Prospect not found")
    check_facility_access(auth, lead, db)
    check_lead_facility_id_access(lead, facility_ctx)

    lead.status = "new"
    lead.updated_at = datetime.utcnow()
    if hasattr(lead, "last_modified_at"):
        lead.last_modified_at = datetime.utcnow()
    if hasattr(lead, "last_modified_by_user_id"):
        lead.last_modified_by_user_id = user_id
    db.commit()
    db.refresh(lead)

    log_audit(db, org_id, user_id, ACTION_UPDATE, "crm_prospect",
              resource_id=str(lead.id),
              changes={"old_status": PROSPECT_STATUS, "new_status": "new", "action": "convert_to_opportunity"},
              ip_address=get_client_ip(request))

    status_to_label, _ = _build_stage_maps(db, org_id)
    return _lead_to_opp_dict(lead, status_to_label)
