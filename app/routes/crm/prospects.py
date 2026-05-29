"""CRM Prospects API — pre-pipeline leads.

Prospects are CRMEnhancement (lead) records with status='prospect'.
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
from sqlalchemy import desc, asc, or_, func
from sqlalchemy.orm import Session, load_only

from .helpers import get_user_or_api_key, get_org_id_for_user, apply_facility_filter, check_facility_access
from app.models.sqlalchemy_models import Organization
from .opportunities import (
    _LIST_COLUMNS,
    _lead_to_opp_dict,
    _build_stage_maps,
    OpportunityUpdate,
)
from app.db.session import get_db
from app.models.sqlalchemy_models import CRMEnhancement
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

def _lead_to_prospect_dict(lead: CRMEnhancement) -> dict:
    """Serialize a prospect-status lead. Same shape as an opportunity but
    with stage_name=None and source_crm='prospect'."""
    # Owner = lead_owner_user_id or assigned_to_user_id only. See
    # opportunities._lead_to_opp_dict for the full rationale — short
    # version: created_by_user_id is system metadata, not ownership.
    owner = (
        getattr(lead, "lead_owner_user_id", None)
        or getattr(lead, "assigned_to_user_id", None)
    )

    return {
        "id": str(lead.id),
        "organization_id": lead.organization_id,
        "lead_id": lead.id,
        "contact_id": None,
        "account_id": None,
        "name": lead.contact_name or f"Prospect #{lead.id}",
        "stage_name": None,
        # Top-level `status` mirrors lead_data.status so the SPA can render
        # the LeadStatusBadge next to the prospect's name without digging
        # into the nested lead_data envelope. Backwards-compatible: callers
        # that read lead_data.status still see the same value.
        "status": lead.status,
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
    sort_by: str = Query("lead_created_at"),
    sort_order: str = Query("desc"),
    # Hotlist pill: when true, the status filter widens from the
    # default "intake queue" (prospect/new) to the full active-pipeline
    # cohort (HOTLIST_STAGES from opportunities.py: Needs F/U, Needs
    # Assessment, Pending VOB, Approved for Admission, Rebook, Pending
    # Admit). Backed server-side so the pagination total reflects the
    # real org-wide count, not just the rows on the loaded page. Mirrors
    # the working pattern on /crm/opportunities/.
    hotlist: bool = Query(False),
    db: Session = Depends(get_db),
    auth=Depends(get_user_or_api_key),
):
    org_id = get_org_id_for_user(auth, db)

    # Choose the status filter based on the hotlist toggle. The status
    # set for hotlist is the same canonical vocabulary used by the
    # opportunities endpoint — picklist labels in HOTLIST_STAGES are
    # inverted to raw statuses via _statuses_for_stages so per-org
    # custom statuses also match. For the default (non-hotlist) view,
    # we keep the existing PROSPECT_LIST_STATUSES intake queue.
    if hotlist:
        from app.routes.crm.opportunities import (
            HOTLIST_STAGES, _statuses_for_stages, _build_stage_maps,
        )
        status_to_label, _ = _build_stage_maps(db, org_id)
        active_statuses = _statuses_for_stages(HOTLIST_STAGES, status_to_label)
        status_filter = (
            func.lower(CRMEnhancement.status).in_(active_statuses)
            if active_statuses
            else CRMEnhancement.status.in_(())
        )
    else:
        status_filter = CRMEnhancement.status.in_(PROSPECT_LIST_STATUSES)

    q = db.query(CRMEnhancement).options(load_only(*_LIST_COLUMNS)).filter(
        CRMEnhancement.organization_id == org_id,
        or_(CRMEnhancement.is_deleted == False, CRMEnhancement.is_deleted.is_(None)),
        status_filter,
    )

    # --- facility scoping (non-admin users see only assigned facilities) ---
    q = apply_facility_filter(q, auth, db, CRMEnhancement)

    # --- filters ---
    if search:
        search_term = search.strip()
        search_conditions = [
            CRMEnhancement.lead_id.ilike(f"{search_term}%"),
            CRMEnhancement.gclid.ilike(f"{search_term}%"),
            CRMEnhancement.facility_name.ilike(f"%{search_term}%"),
            # Substring search on the patient's name. contact_name itself
            # is EncryptedString and can't be ilike'd; contact_name_search
            # is the lowercased projection populated by the ORM listener
            # on CRMEnhancement (see sqlalchemy_models.py) and backed by
            # the pg_trgm GIN index from migration 216
            # (ix_crm_enhancement_contact_name_search_trgm). Do NOT wrap
            # the column in func.lower() — the index is on the raw column,
            # so wrapping defeats it and forces a full sequential scan
            # (catastrophic at Flagler's 1.4M-row scale). The listener
            # plus the migration-216 backfill task together guarantee
            # every populated row is already lowercased.
            CRMEnhancement.contact_name_search.ilike(
                f"%{search_term.lower()}%"
            ),
        ]
        digits_only = re.sub(r"\D", "", search_term)
        if digits_only:
            from app.core.pii_encryption import compute_crm_phone_hash
            phone_hash = compute_crm_phone_hash(digits_only)
            if phone_hash:
                search_conditions.append(CRMEnhancement.contact_phone_hash == phone_hash)
        if "@" in search_term:
            from app.core.pii_encryption import compute_pii_hash
            email_hash = compute_pii_hash(search_term, "email")
            if email_hash:
                search_conditions.append(CRMEnhancement.contact_email_hash == email_hash)
        q = q.filter(or_(*search_conditions))

    if lead_source:
        q = q.filter(CRMEnhancement.lead_source == lead_source)

    if owner_user_id is not None:
        # Match the owner-resolution rule in _lead_to_prospect_dict — never
        # filter by created_by_user_id, otherwise "owned by user X" returns
        # CSV-imported leads that X merely inserted (not actually theirs).
        q = q.filter(or_(
            CRMEnhancement.lead_owner_user_id == owner_user_id,
            CRMEnhancement.assigned_to_user_id == owner_user_id,
        ))

    total = q.count()

    # --- sort ---
    # Mirrors the opportunities endpoint's sort_map (see opportunities.py) so
    # the frontend can pass the same sort_by keys to either endpoint and not
    # silently fall back to created_at. last_activity_at is the right default
    # for inbound-call orgs: a repeat caller updates only this column (not
    # created_at), so sorting by created_at buries them under brand-new rows.
    sort_map = {
        "created_at": CRMEnhancement.created_at,
        # `lead_created_at` is when the lead originated (CTM/Meta/import
        # source date), as opposed to `created_at` which is when the row
        # was inserted into crm_enhancement (= bulk-import wall time for
        # historical loads). For "Newest First" on an org with a big
        # historical import, lead_created_at is what users mean. Backed
        # by ix_crm_lead_created_at + ix_crm_org_lead_created so the
        # ORDER BY is index-served at 1.4M-row scale.
        "lead_created_at": CRMEnhancement.lead_created_at,
        "updated_at": CRMEnhancement.updated_at,
        "last_activity_at": CRMEnhancement.last_activity_at,
        "contact_name": CRMEnhancement.contact_name,
        "status": CRMEnhancement.status,
        "stage_name": CRMEnhancement.status,
        "facility_name": CRMEnhancement.facility_name,
        "amount": CRMEnhancement.rate,
        "lead_source": CRMEnhancement.lead_source,
    }
    sort_col = sort_map.get(sort_by, CRMEnhancement.lead_created_at)
    # Stable tiebreaker on id — without it, bulk-imported rows that share a
    # timestamp to the second can shuffle between page loads, causing the
    # same lead to appear on page 1 and page 2 (or skip a page entirely).
    primary = desc(sort_col) if sort_order == "desc" else asc(sort_col)
    q = q.order_by(primary, desc(CRMEnhancement.id))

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
):
    org_id = get_org_id_for_user(auth, db)
    user_id = auth.id if hasattr(auth, "id") else None

    if not (body.contact_name or body.contact_phone or body.contact_email):
        raise HTTPException(status_code=400, detail="At least one of name, phone, or email is required")

    from app.core.pii_encryption import compute_pii_hash, compute_crm_phone_hash

    lead = CRMEnhancement(
        organization_id=org_id,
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
        # lead_created_at is the column the Prospects list sorts on for
        # "Newest First" — set it on manual entry so user-created prospects
        # appear at the top of the list instead of falling to the bottom
        # (NULLs LAST in DESC ordering).
        lead_created_at=datetime.utcnow(),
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
):
    """Detail endpoint — returns full lead data (same shape as opportunity detail)
    so the ProspectDetail page can render all Salesforce-parity sections."""
    org_id = get_org_id_for_user(auth, db)

    if not prospect_id.isdigit():
        raise HTTPException(status_code=404, detail="Prospect not found")

    lead = db.query(CRMEnhancement).filter(
        CRMEnhancement.id == int(prospect_id),
        CRMEnhancement.organization_id == org_id,
        CRMEnhancement.status.in_(PROSPECT_LIST_STATUSES),
    ).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Prospect not found")
    check_facility_access(auth, lead, db)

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
):
    org_id = get_org_id_for_user(auth, db)
    user_id = auth.id if hasattr(auth, "id") else None

    if not prospect_id.isdigit():
        raise HTTPException(status_code=404, detail="Prospect not found")

    lead = db.query(CRMEnhancement).filter(
        CRMEnhancement.id == int(prospect_id),
        CRMEnhancement.organization_id == org_id,
        CRMEnhancement.status.in_(PROSPECT_LIST_STATUSES),
    ).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Prospect not found")
    check_facility_access(auth, lead, db)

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

    lead = db.query(CRMEnhancement).filter(
        CRMEnhancement.id == int(prospect_id),
        CRMEnhancement.organization_id == org_id,
        CRMEnhancement.status == PROSPECT_STATUS,
        or_(CRMEnhancement.is_deleted == False, CRMEnhancement.is_deleted.is_(None)),
    ).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Prospect not found")
    check_facility_access(auth, lead, db)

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
):
    org_id = get_org_id_for_user(auth, db)

    if not prospect_id.isdigit():
        raise HTTPException(status_code=404, detail="Prospect not found")

    lead = db.query(CRMEnhancement).filter(
        CRMEnhancement.id == int(prospect_id),
        CRMEnhancement.organization_id == org_id,
        CRMEnhancement.status == PROSPECT_STATUS,
        CRMEnhancement.is_deleted == True,
    ).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Deleted prospect not found")
    check_facility_access(auth, lead, db)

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
):
    """Change a prospect's status to 'new', moving it into the opportunities pipeline."""
    org_id = get_org_id_for_user(auth, db)
    user_id = auth.id if hasattr(auth, "id") else None

    if not prospect_id.isdigit():
        raise HTTPException(status_code=404, detail="Prospect not found")

    lead = db.query(CRMEnhancement).filter(
        CRMEnhancement.id == int(prospect_id),
        CRMEnhancement.organization_id == org_id,
        CRMEnhancement.status == PROSPECT_STATUS,
        or_(CRMEnhancement.is_deleted == False, CRMEnhancement.is_deleted.is_(None)),
    ).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Prospect not found")
    check_facility_access(auth, lead, db)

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
