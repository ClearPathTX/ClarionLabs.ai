"""
CRM Lead Export and Related Leads API endpoints.

Provides:
- CSV export of CRM leads with all current filters (true DB-cursor streaming, no row cap)
- Related leads lookup by phone/email hash
"""

import csv
import io
from datetime import datetime
from typing import Generator, List, Optional

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from loguru import logger
from sqlalchemy import or_
from sqlalchemy.orm import Session

from .helpers import (
    get_user_or_api_key,
    get_org_id_for_user,
    get_optional_facility_context,
    apply_facility_id_scope,
    check_lead_facility_id_access,
)
from app.db.session import get_db
from app.models.crm_models import CRMLead
from app.models.sqlalchemy_models import User
from app.core.tenant import get_tenant_context, TenantContext, org_query
from app.core.facility_context import FacilityContext
from app.services.audit_service import log_audit, get_client_ip, ACTION_EXPORT, ACTION_VIEW

router = APIRouter(tags=["CRM - Exports"])


# =============================================================================
# CSV EXPORT
# =============================================================================

@router.get("/leads/export/csv")
async def export_leads_csv(
    status: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    assigned_to: Optional[int] = Query(None),
    vob_verified: Optional[bool] = Query(None),
    admitted: Optional[bool] = Query(None),
    campaign_id: Optional[int] = Query(None),
    lead_source: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """Export CRM leads as CSV with current filters applied."""
    try:
        return _export_leads_csv_impl(
            status=status, search=search, date_from=date_from, date_to=date_to,
            assigned_to=assigned_to, vob_verified=vob_verified, admitted=admitted,
            campaign_id=campaign_id, lead_source=lead_source, db=db, tenant=tenant,
            facility_ctx=facility_ctx,
        )
    except Exception as e:
        logger.exception(f"CSV export failed for org {tenant.org_id}: {e}")
        from fastapi import HTTPException
        raise HTTPException(status_code=500, detail=f"CSV export failed: {type(e).__name__}: {e}")


_CSV_HEADERS = [
    "ID", "Lead ID", "Status", "Campaign", "Ad Group", "Source",
    "Contact Name", "Contact Phone", "Contact Email",
    "City", "State", "ZIP",
    "VOB Verified", "Admitted", "Disposition", "Facility",
    "Lead Score", "Rate",
    "Patient Name", "Patient DOB", "Patient Gender",
    "Insurance", "Policy Number",
    "Created At", "Last Activity",
]

# Number of ORM objects to fetch from the DB cursor per round-trip.
# Keeps memory flat regardless of total export size.
_CHUNK_SIZE = 500


def _lead_to_row(lead) -> list:
    return [
        lead.id,
        lead.lead_id or "",
        lead.status or "",
        lead.campaign_name or "",
        lead.ad_group_name or "",
        lead.lead_source or "",
        lead.contact_name or "",
        lead.contact_phone or "",
        lead.contact_email or "",
        lead.contact_city or "",
        lead.contact_state or "",
        lead.contact_zip or "",
        "Yes" if lead.vob_verified else "No",
        "Yes" if lead.admitted else "No",
        lead.disposition or "",
        lead.facility_name or "",
        lead.lead_score or "",
        lead.rate or "",
        lead.patient_name or "",
        getattr(lead, "patient_dob", "") or "",
        getattr(lead, "patient_gender", "") or "",
        lead.insurance_name or "",
        lead.policy_number or "",
        lead.created_at.strftime("%Y-%m-%d %H:%M") if lead.created_at else "",
        lead.last_activity_at.strftime("%Y-%m-%d %H:%M") if lead.last_activity_at else "",
    ]


def _csv_row_generator(query) -> Generator[str, None, None]:
    """Yield CSV rows as strings, streaming from the DB cursor in chunks.

    Uses yield_per so SQLAlchemy fetches _CHUNK_SIZE rows per round-trip
    instead of loading the full result set into memory.
    """
    buf = io.StringIO()
    writer = csv.writer(buf)

    # Header
    writer.writerow(_CSV_HEADERS)
    buf.seek(0)
    yield buf.read()

    row_count = 0
    for lead in query.yield_per(_CHUNK_SIZE):
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(_lead_to_row(lead))
        buf.seek(0)
        yield buf.read()
        row_count += 1

    logger.info(f"CSV export stream complete: {row_count} rows")


def _export_leads_csv_impl(
    status, search, date_from, date_to, assigned_to, vob_verified, admitted,
    campaign_id, lead_source, db, tenant,
    facility_ctx: Optional[FacilityContext] = None,
):
    query = org_query(db, CRMLead, tenant.org_id)
    query = query.filter(CRMLead.is_deleted == False)
    # Substrate facility_id filter (Epic 12 Phase 3.7)
    query = apply_facility_id_scope(query, CRMLead, facility_ctx)

    if status:
        query = query.filter(CRMLead.status == status)
    if search:
        search_term = f"%{search}%"
        query = query.filter(
            or_(
                CRMLead.contact_name.ilike(search_term),
                CRMLead.lead_id.ilike(search_term),
                CRMLead.contact_phone.ilike(search_term),
                CRMLead.facility_name.ilike(search_term),
            )
        )
    if date_from:
        query = query.filter(CRMLead.created_at >= date_from)
    if date_to:
        query = query.filter(CRMLead.created_at <= date_to)
    if assigned_to is not None:
        query = query.filter(CRMLead.assigned_to_user_id == assigned_to)
    if vob_verified is not None:
        query = query.filter(CRMLead.vob_verified == vob_verified)
    if admitted is not None:
        query = query.filter(CRMLead.admitted == admitted)
    if campaign_id is not None:
        query = query.filter(CRMLead.campaign_id == campaign_id)
    if lead_source:
        query = query.filter(CRMLead.lead_source == lead_source)

    query = query.order_by(CRMLead.created_at.desc())

    filename = f"crm-leads-export-{datetime.utcnow().strftime('%Y-%m-%d-%H%M%S')}.csv"
    logger.info(f"CSV export started for org {tenant.org_id}")

    return StreamingResponse(
        _csv_row_generator(query),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


# =============================================================================
# RELATED LEADS
# =============================================================================

@router.get("/leads/{lead_id}/related")
async def get_related_leads(
    lead_id: int,
    db: Session = Depends(get_db),
    tenant: TenantContext = Depends(get_tenant_context),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """Find leads related by phone number or email hash."""
    from fastapi import HTTPException
    try:
        return _get_related_leads_impl(lead_id=lead_id, db=db, tenant=tenant, facility_ctx=facility_ctx)
    except HTTPException:
        raise
    except Exception as e:
        logger.exception(f"Related leads failed for lead {lead_id} org {tenant.org_id}: {e}")
        raise HTTPException(status_code=500, detail=f"Related prospects failed: {type(e).__name__}: {e}")


def _get_related_leads_impl(lead_id: int, db, tenant, facility_ctx: Optional[FacilityContext] = None):
    lead = org_query(db, CRMLead, tenant.org_id).filter(
        CRMLead.id == lead_id,
        CRMLead.is_deleted == False,
    ).first()

    if not lead:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Prospect not found")

    # Substrate facility_id scope (Epic 12 Phase 3.7).
    check_lead_facility_id_access(lead, facility_ctx)

    # Build match conditions based on available hashes
    conditions = []
    if lead.contact_phone_hash:
        conditions.append(CRMLead.contact_phone_hash == lead.contact_phone_hash)
    if lead.contact_email_hash:
        conditions.append(CRMLead.contact_email_hash == lead.contact_email_hash)
    if lead.contact_name_hash:
        conditions.append(CRMLead.contact_name_hash == lead.contact_name_hash)

    if not conditions:
        return {"related_leads": [], "total": 0}

    related_q = (
        org_query(db, CRMLead, tenant.org_id)
        .filter(
            CRMLead.id != lead_id,
            CRMLead.is_deleted == False,
            or_(*conditions),
        )
    )
    # Substrate facility_id filter (Epic 12 Phase 3.7) — related leads
    # must live in the same facility scope.
    related_q = apply_facility_id_scope(related_q, CRMLead, facility_ctx)
    related = (
        related_q
        .order_by(CRMLead.created_at.desc())
        .limit(20)
        .all()
    )

    results = []
    for r in related:
        match_fields = []
        if lead.contact_phone_hash and r.contact_phone_hash == lead.contact_phone_hash:
            match_fields.append("phone")
        if lead.contact_email_hash and r.contact_email_hash == lead.contact_email_hash:
            match_fields.append("email")
        if lead.contact_name_hash and r.contact_name_hash == lead.contact_name_hash:
            match_fields.append("name")

        results.append({
            "id": r.id,
            "lead_id": r.lead_id,
            "contact_name": r.contact_name,
            "contact_phone": r.contact_phone,
            "status": r.status,
            "campaign_name": r.campaign_name,
            "facility_name": r.facility_name,
            "created_at": r.created_at.isoformat() if r.created_at else None,
            "match_fields": match_fields,
            "match_score": len(match_fields),
        })

    results.sort(key=lambda x: x["match_score"], reverse=True)

    return {"related_leads": results, "total": len(results)}
