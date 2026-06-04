"""
CRM Leads API endpoints.

This module provides CRUD operations for lead management including:
- Listing leads with filtering and pagination
- Getting individual lead details
- Creating new leads manually
- Bulk updating leads
- Soft delete and restore functionality
- Status updates
- Call history retrieval
"""

import uuid
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Path, Request
from loguru import logger
import sqlalchemy as sa
from sqlalchemy import or_, func
from sqlalchemy.orm import Session

from pydantic import BaseModel, Field

from .schemas import (
    LeadsListResponse,
    LeadListItem,
    LeadDetail,
    LeadCreateRequest,
    LeadUpdateRequest,
    BulkUpdateRequest,
    BulkUpdateResponse,
    BulkDeleteRequest,
    CallDetail,
    DataCompleteness,
)
from .helpers import (
    get_user_or_api_key,
    get_org_id_for_user,
    get_lead_or_403,
    require_role,
    apply_facility_filter,
    check_facility_access,
    get_optional_facility_context,
    apply_facility_id_scope,
    check_lead_facility_id_access,
    resolve_write_facility_id,
    require_org_for_writer,
)
from app.core.security import get_api_key, get_current_user
from app.db.session import get_db
from app.models.crm_models import CRMLead, CRMNote
from app.models.sqlalchemy_models import User, CallLevelData, PowerDialerLead, Organization, CRMLeadFollower
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
from app.core.facility_context import FacilityContext
from app.services.audit_service import log_audit, compute_changes, get_client_ip, ACTION_CREATE, ACTION_UPDATE, ACTION_DELETE, ACTION_VIEW, ACTION_EXPORT


router = APIRouter(tags=["CRM - Prospects"])


def _is_delete_disabled(org_id: Optional[str], db: Session) -> bool:
    """Return True if the org has disabled lead deletion."""
    if not org_id:
        return False
    org = db.query(Organization).filter(Organization.id == org_id).first()
    if not org:
        return False
    return (org.settings or {}).get("crm", {}).get("disable_lead_delete", False)


# =============================================================================
# ACTIVITY BUCKET — "My Leads" dashboard
# =============================================================================
# Kept in Python (not a pushed-down SQL function) so SQLite test path works
# identically to Postgres. The Postgres SQL function from migration 115 is
# available for future optimization if bucket derivation becomes hot.
_IDLE_DAYS = 14


def _compute_activity_bucket(last_activity_at, next_follow_up_at, now=None) -> str:
    """Derive one of: no_activity, idle, no_upcoming, overdue, due_today, upcoming."""
    from datetime import datetime as _dt, timedelta as _td
    now = now or _dt.now()
    if not last_activity_at and not next_follow_up_at:
        return "no_activity"
    if next_follow_up_at:
        if next_follow_up_at < now:
            return "overdue"
        if next_follow_up_at.date() == now.date():
            return "due_today"
        return "upcoming"
    if last_activity_at and last_activity_at < now - _td(days=_IDLE_DAYS):
        return "idle"
    return "no_upcoming"


# =============================================================================
# LEADS CRUD ENDPOINTS
# =============================================================================


@router.get("/leads", response_model=LeadsListResponse)
async def get_leads(
    request: Request,
    status: Optional[str] = Query(None, description="Filter by lead status"),
    vob_verified: Optional[bool] = Query(None, description="Filter by VOB verification"),
    admitted: Optional[bool] = Query(None, description="Filter by admission status"),
    lead_source: Optional[str] = Query(None, description="Filter by lead source"),
    campaign_id: Optional[int] = Query(None, description="Filter by campaign ID"),
    search: Optional[str] = Query(None, description="Search by lead ID, GCLID, or contact info"),
    date_from: Optional[datetime] = Query(None, description="Filter from date"),
    date_to: Optional[datetime] = Query(None, description="Filter to date"),
    assigned_to: Optional[int] = Query(None, description="Filter by assigned user ID"),
    include_deleted: bool = Query(False, description="Include soft-deleted leads"),
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(50, ge=1, le=500, description="Items per page"),
    sort_by: str = Query("lead_created_at", description="Sort field"),
    sort_order: str = Query("desc", description="Sort order (asc/desc)"),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """
    Get paginated list of leads with filtering and search.
    By default, soft-deleted leads are excluded.

    Scoped to the request's facility (``X-Facility-Id`` header). When the
    header is ``all``, the org admin sees the full org. Non-admin users
    additionally see the legacy rep-assignment facility filter applied.
    """
    try:
        org_id = get_org_id_for_user(user, app_db)

        # Build query — load_only list-view columns to avoid temp_file_limit on large orgs (Flagler = 1.8M rows)
        from sqlalchemy.orm import load_only
        query = db.query(CRMLead).options(load_only(
            CRMLead.id,
            CRMLead.lead_id,
            CRMLead.status,
            CRMLead.campaign_name,
            CRMLead.campaign_id,
            CRMLead.ad_group_name,
            CRMLead.lead_source,
            CRMLead.lead_created_at,
            CRMLead.vob_verified,
            CRMLead.admitted,
            CRMLead.vob_status,
            CRMLead.rate,
            CRMLead.gclid,
            CRMLead.notes,
            CRMLead.contact_name,
            CRMLead.contact_phone,
            CRMLead.contact_email,
            CRMLead.lead_score,
            CRMLead.assigned_to_user_id,
            CRMLead.next_follow_up_at,
            CRMLead.is_manual_entry,
            CRMLead.is_deleted,
            CRMLead.lead_status_flag,
            CRMLead.disposition,
            CRMLead.facility_name,
            CRMLead.is_hotlist,
            CRMLead.last_activity_at,
            CRMLead.organization_id,
            CRMLead.contact_phone_hash,
            CRMLead.contact_email_hash,
        ))

        if org_id:
            query = query.filter(CRMLead.organization_id == org_id)

        # Filter out soft-deleted leads by default (Feature 1.3)
        if not include_deleted:
            query = query.filter(
                or_(CRMLead.is_deleted == False, CRMLead.is_deleted.is_(None))
            )

        # Exclude raw CTM call-only records — these are bulk-synced by CPTS Backend
        # and contain no usable CRM data (no name, email, assignee, or VOB).
        query = query.filter(CRMLead.status != "call_only")

        # Facility scoping — legacy rep-assignment filter (facility_name based)
        query = apply_facility_filter(query, user, db, CRMLead)
        # Substrate facility_id filter (Epic 12 Phase 3.7). No-op when
        # facility_ctx is None (API-key auth) or in all-facilities mode.
        query = apply_facility_id_scope(query, CRMLead, facility_ctx)

        # Apply filters
        if status:
            query = query.filter(CRMLead.status == status)

        if vob_verified is not None:
            query = query.filter(CRMLead.vob_verified == vob_verified)

        if admitted is not None:
            query = query.filter(CRMLead.admitted == admitted)

        if lead_source:
            query = query.filter(CRMLead.lead_source == lead_source)

        if campaign_id:
            query = query.filter(CRMLead.campaign_id == campaign_id)

        # Filter by assigned user (Feature 1.7)
        if assigned_to:
            query = query.filter(CRMLead.assigned_to_user_id == assigned_to)

        if search:
            from app.core.pii_encryption import compute_pii_hash, compute_crm_phone_hash
            search_term = search.strip()

            # Non-PII fields: lead_id and gclid (not encrypted, use prefix match)
            search_conditions = [
                CRMLead.lead_id.ilike(f"{search_term}%"),
                CRMLead.gclid.ilike(f"{search_term}%"),
            ]

            # PII fields: try exact match via hash. compute_crm_phone_hash
            # returns None unless the search term has exactly 10 digits, which
            # matches the write-side strictness — partial-digit searches won't
            # add a phone filter (would never match a strict hash anyway).
            digits_only = ''.join(filter(str.isdigit, search_term))
            if digits_only:
                phone_hash = compute_crm_phone_hash(digits_only)
                if phone_hash:
                    search_conditions.append(CRMLead.contact_phone_hash == phone_hash)
            if "@" in search_term:
                email_hash = compute_pii_hash(search_term, "email")
                if email_hash:
                    search_conditions.append(CRMLead.contact_email_hash == email_hash)

            # Name search: app-level decrypt-and-filter (org-scoped via RLS)
            if not digits_only and "@" not in search_term:
                org_leads = query.limit(500).all()  # Capped to prevent timeout on large orgs
                search_lower = search_term.lower()
                name_matched_ids = [
                    l.id for l in org_leads
                    if l.contact_name and search_lower in l.contact_name.lower()
                ]
                if name_matched_ids:
                    search_conditions.append(CRMLead.id.in_(name_matched_ids))

            query = query.filter(or_(*search_conditions))

        if date_from:
            query = query.filter(CRMLead.lead_created_at >= date_from)

        if date_to:
            query = query.filter(CRMLead.lead_created_at <= date_to)

        # Validate sort column against whitelist
        SORTABLE_COLUMNS = {
            "lead_created_at", "created_at", "updated_at", "status",
            "contact_name", "lead_score", "last_activity_at", "facility_name",
            "id",
        }
        if sort_by not in SORTABLE_COLUMNS:
            sort_by = "lead_created_at"

        # Apply sorting
        sort_col = getattr(CRMLead, sort_by, CRMLead.lead_created_at)
        if sort_order.lower() == "desc":
            query = query.order_by(sort_col.desc())
        else:
            query = query.order_by(sort_col.asc())

        # Count: use Postgres planner estimate for unfiltered org-only queries (fast on 1.8M+ rows).
        # Any filter/search forces an exact count (which is fast with indexes).
        has_filters = bool(
            status or vob_verified is not None or admitted is not None or
            lead_source or campaign_id or assigned_to or search or date_from or date_to
        )
        if has_filters:
            total = query.count()
        else:
            # Estimated count via EXPLAIN — ~1ms vs multi-second COUNT(*) on millions of rows
            from sqlalchemy import text
            try:
                explain_sql = text(
                    "SELECT reltuples::BIGINT AS estimate FROM pg_class WHERE relname = 'crm_enhancement'"
                )
                result = db.execute(explain_sql).scalar()
                total = int(result) if result else 0
                # Fallback if estimate is unreliable
                if total <= 0:
                    total = query.count()
            except Exception:
                total = query.count()

        # Apply pagination
        offset = (page - 1) * page_size
        leads = query.offset(offset).limit(page_size).all()

        # Calculate total pages
        total_pages = (total + page_size - 1) // page_size

        # HIPAA audit: log list access with filter params
        log_audit(db, org_id, user.id if hasattr(user, 'id') else None,
                  ACTION_VIEW, "lead_list", ip_address=get_client_ip(request),
                  changes={"status": status, "search": search, "date_from": str(date_from) if date_from else None,
                           "date_to": str(date_to) if date_to else None, "page": page, "results": total},
                  facility_id=facility_ctx.facility_id if facility_ctx else None)

        # Build list items with lightweight completeness score
        lead_items = []
        for lead in leads:
            item = LeadListItem.model_validate(lead)
            item.completeness_score = sum([
                bool(lead.gclid),
                bool(lead.campaign_id),
                bool(lead.contact_name or lead.contact_phone or lead.contact_email),
            ])
            lead_items.append(item)

        return LeadsListResponse(
            leads=lead_items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages
        )

    except Exception as e:
        logger.error(f"Error fetching leads: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error fetching prospects: {str(e)}")


@router.get("/leads/deleted", response_model=LeadsListResponse)
async def get_deleted_leads(
    request: Request,
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(50, ge=1, le=100, description="Items per page"),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """
    Get list of soft-deleted leads (Feature 1.3).
    Admin endpoint to view deleted leads for potential restoration.
    """
    try:
        org_id = get_org_id_for_user(user, app_db)
        require_role(user, org_id, app_db, 'admin', capability='crm.lead.delete')  # RBAC: viewing deleted leads requires admin

        query = db.query(CRMLead).filter(CRMLead.is_deleted == True)

        if org_id:
            query = query.filter(CRMLead.organization_id == org_id)

        # Substrate facility_id filter (Epic 12 Phase 3.7)
        query = apply_facility_id_scope(query, CRMLead, facility_ctx)

        query = query.order_by(CRMLead.deleted_at.desc())

        # Single query with window function for total count (avoids separate COUNT query)
        count_col = func.count().over().label("total_count")
        query_with_count = query.add_columns(count_col)

        offset = (page - 1) * page_size
        results = query_with_count.offset(offset).limit(page_size).all()

        if results:
            leads = [row[0] for row in results]
            total = results[0][1]
        else:
            leads = []
            total = 0

        total_pages = (total + page_size - 1) // page_size

        log_audit(db, org_id, user.id if hasattr(user, 'id') else None,
                  ACTION_VIEW, "deleted_leads", ip_address=get_client_ip(request),
                  changes={"page": page, "results": total},
                  facility_id=facility_ctx.facility_id if facility_ctx else None)

        return LeadsListResponse(
            leads=[LeadListItem.model_validate(lead) for lead in leads],
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages
        )

    except Exception as e:
        logger.error(f"Error fetching deleted leads: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error fetching deleted prospects: {str(e)}")


# =============================================================================
# MY LEADS (activity-bucketed dashboard) — Salesforce "My Leads" parity
# =============================================================================


class MyLeadsBucketCounts(BaseModel):
    total: int = 0
    no_activity: int = 0
    idle: int = 0
    no_upcoming: int = 0
    overdue: int = 0
    due_today: int = 0
    upcoming: int = 0


class MyLeadsResponse(BaseModel):
    leads: List[LeadListItem]
    buckets: MyLeadsBucketCounts
    total: int
    page: int
    page_size: int
    total_pages: int


_VALID_BUCKETS = {"no_activity", "idle", "no_upcoming", "overdue", "due_today", "upcoming"}


def _compute_clarion_score(lead, touch_hrs: Optional[int]) -> int:
    """Deterministic Clarion score (0-100) for a lead.

    Weighted by: VOB status, admission status, engagement recency,
    insurance presence, assessment completion, and lead score override.
    """
    s = 35  # baseline
    # VOB verified: strong indicator of progression
    if getattr(lead, "vob_verified", False):
        s += 20
    elif getattr(lead, "vob_status", None) in ("sent", "in_progress", "pending_approval"):
        s += 10
    # Admitted: near-terminal stage
    if getattr(lead, "admitted", False):
        s += 15
    # Engagement recency
    if touch_hrs is not None:
        if touch_hrs < 6:
            s += 15
        elif touch_hrs < 12:
            s += 12
        elif touch_hrs < 24:
            s += 8
        elif touch_hrs > 72:
            s -= 10
        elif touch_hrs > 168:
            s -= 20
    else:
        s -= 10  # no activity at all
    # Insurance present
    if getattr(lead, "insurance_name", None) or getattr(lead, "insurance_picklist", None):
        s += 5
    # Assessment done
    if getattr(lead, "assessment_status", None) in ("complete", "passed"):
        s += 8
    # Hotlist boost
    if getattr(lead, "is_hotlist", False):
        s += 5
    # Use existing lead_score as a floor if it's higher
    existing = getattr(lead, "lead_score", 0) or 0
    if existing > s:
        s = existing
    return max(0, min(100, s))
_CREATED_RANGES = {"week": 7, "month": 30, "quarter": 90, "year": 365, "all": None}


def _sql_bucket_expr():
    """SQL CASE expression mirroring _compute_activity_bucket.

    Pushes bucket derivation into the database so we can COUNT/filter without
    materializing every row into Python — critical for orgs with 400K+ leads.
    """
    from sqlalchemy import case, func as sa_func, cast, Date
    now = sa_func.now()
    today = cast(now, Date)
    idle_cutoff = now - sa.text(f"INTERVAL '{_IDLE_DAYS} days'")

    return case(
        # 1. no_activity — neither column set
        (sa.and_(CRMLead.last_activity_at.is_(None), CRMLead.next_follow_up_at.is_(None)), sa.literal("no_activity")),
        # 2. overdue — follow-up in the past
        (CRMLead.next_follow_up_at < now, sa.literal("overdue")),
        # 3. due_today
        (cast(CRMLead.next_follow_up_at, Date) == today, sa.literal("due_today")),
        # 4. upcoming — follow-up in the future
        (CRMLead.next_follow_up_at.isnot(None), sa.literal("upcoming")),
        # 5. idle — has activity but it's older than _IDLE_DAYS
        (CRMLead.last_activity_at < idle_cutoff, sa.literal("idle")),
        # 6. no_upcoming — recent activity but no follow-up scheduled
        else_=sa.literal("no_upcoming"),
    )


@router.get("/leads/my", response_model=MyLeadsResponse)
async def get_my_leads(
    request: Request,
    bucket: Optional[str] = Query(None, description="Filter by activity bucket"),
    created: str = Query("quarter", description="week|month|quarter|year|all"),
    owner: str = Query("me", description="me|all"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """Salesforce-parity "My Leads" dashboard endpoint.

    Returns counts per activity bucket + a paginated list of leads matching
    the selected bucket / created-date range / owner filter. Bucket computation
    is pushed into SQL so we never materialize all rows into Python.
    """
    try:
        from sqlalchemy import func as sa_func
        from datetime import timedelta

        org_id = get_org_id_for_user(user, app_db)

        if bucket and bucket not in _VALID_BUCKETS:
            raise HTTPException(status_code=400, detail=f"Invalid bucket: {bucket}")

        # ── shared WHERE clause ──────────────────────────────────────
        filters = [or_(CRMLead.is_deleted == False, CRMLead.is_deleted.is_(None))]
        if org_id:
            filters.append(CRMLead.organization_id == org_id)
        # Substrate facility_id scope (Epic 12 Phase 3.7).
        if facility_ctx is not None and facility_ctx.facility_id is not None:
            filters.append(CRMLead.facility_id == facility_ctx.facility_id)
        if owner == "me" and user:
            filters.append(or_(
                CRMLead.lead_owner_user_id == user.id,
                CRMLead.assigned_to_user_id == user.id,
                CRMLead.id.in_(
                    sa.select(CRMLeadFollower.lead_id)
                    .where(CRMLeadFollower.user_id == user.id)
                ),
            ))
        days = _CREATED_RANGES.get(created, 90)
        if days is not None:
            cutoff = datetime.now() - timedelta(days=days)
            filters.append(CRMLead.created_at >= cutoff)

        bucket_col = _sql_bucket_expr()

        # ── 1. Bucket counts (single GROUP BY, no row materialisation) ───
        count_rows = (
            db.query(bucket_col.label("bucket"), sa_func.count().label("cnt"))
            .filter(*filters)
            .group_by(sa.literal_column("1"))
            .all()
        )
        buckets_count = MyLeadsBucketCounts()
        for bname, cnt in count_rows:
            if hasattr(buckets_count, bname):
                setattr(buckets_count, bname, cnt)
            buckets_count.total += cnt

        # ── 2. Paginated leads for the selected bucket ───────────────
        leads_q = db.query(CRMLead, bucket_col.label("bucket")).filter(*filters)
        if bucket:
            leads_q = leads_q.filter(bucket_col == bucket)

        total = leads_q.count()

        leads_q = leads_q.order_by(
            sa.func.coalesce(CRMLead.next_follow_up_at, CRMLead.last_activity_at, CRMLead.created_at).asc()
        )
        offset = (page - 1) * page_size
        page_rows = leads_q.offset(offset).limit(page_size).all()

        lead_items = []
        for lead, b in page_rows:
            item = LeadListItem.model_validate(lead)
            item.activity_bucket = b
            # ── Worklist enrichment ────────────────────────────────
            touch_hrs = None
            if lead.last_activity_at:
                delta = datetime.utcnow() - lead.last_activity_at
                touch_hrs = max(0, int(delta.total_seconds() / 3600))
            item.last_touch_hrs = touch_hrs
            # Heat classification
            if touch_hrs is not None:
                item.heat = "hot" if touch_hrs < 24 else ("cooling" if touch_hrs < 72 else "cold")
            else:
                item.heat = "cold"
            # Clarion score — deterministic formula until ML service exists
            item.clarion_score = _compute_clarion_score(lead, touch_hrs)
            # Insurance name for worklist display
            item.insurance_name = getattr(lead, "insurance_name", None) or getattr(lead, "insurance_picklist", None)
            lead_items.append(item)

        log_audit(
            db, org_id, user.id if user else None, ACTION_VIEW, "my_leads",
            ip_address=get_client_ip(request),
            changes={"bucket": bucket, "created": created, "owner": owner, "total": total},
            facility_id=facility_ctx.facility_id if facility_ctx else None,
        )

        total_pages = (total + page_size - 1) // page_size if page_size else 1
        return MyLeadsResponse(
            leads=lead_items,
            buckets=buckets_count,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in /leads/my: {e}")
        raise HTTPException(status_code=500, detail=f"Error loading My Prospects: {e}")


# =============================================================================
# BULK LABEL + EMAIL — mirror contacts pattern
# =============================================================================


class BulkLeadLabelRequest(BaseModel):
    lead_ids: List[int] = Field(..., max_length=500)
    tag: str = Field(..., min_length=1, max_length=64)


class BulkLeadLabelResponse(BaseModel):
    updated_count: int


class BulkLeadEmailRequest(BaseModel):
    lead_ids: List[int] = Field(..., max_length=500)
    subject: str = Field(..., min_length=1, max_length=255)
    body: str = Field(..., min_length=1)


class BulkLeadEmailResponse(BaseModel):
    sent_count: int
    failed_count: int
    skipped_no_email: int


@router.post("/leads/bulk/assign-label", response_model=BulkLeadLabelResponse)
async def bulk_assign_lead_label(
    request: Request,
    data: BulkLeadLabelRequest,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """Add a label/tag to many leads at once (matches Salesforce "Assign Label")."""
    org_id = get_org_id_for_user(user, app_db)
    require_org_for_writer(user, org_id)
    if not data.lead_ids:
        return BulkLeadLabelResponse(updated_count=0)

    query = db.query(CRMLead).filter(CRMLead.id.in_(data.lead_ids))
    if org_id:
        query = query.filter(CRMLead.organization_id == org_id)
    # Substrate facility_id scope (Epic 12 Phase 3.7).
    query = apply_facility_id_scope(query, CRMLead, facility_ctx)

    leads = query.all()
    updated = 0
    for lead in leads:
        existing = list(lead.labels) if lead.labels else []
        if data.tag not in existing:
            existing.append(data.tag)
            lead.labels = existing
            lead.updated_at = datetime.now()
            updated += 1
    db.commit()
    log_audit(
        db, org_id, user.id if user else None, ACTION_UPDATE, "CRMLead_bulk_label",
        resource_id=f"bulk:{len(leads)}", ip_address=get_client_ip(request),
        changes={"tag": data.tag, "updated_count": updated},
        facility_id=facility_ctx.facility_id if facility_ctx else None,
    )
    return BulkLeadLabelResponse(updated_count=updated)


@router.post("/leads/bulk/send-email", response_model=BulkLeadEmailResponse)
async def bulk_send_lead_email(
    request: Request,
    data: BulkLeadEmailRequest,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """Send a branded email blast to selected leads via SES SMTP.

    Matches the "Send Email" bulk action on the Salesforce list view.
    Skips leads without email or with email_opt_in=False.
    SMTP calls are dispatched in a thread pool executor so the async handler
    is not blocked during delivery.
    """
    import asyncio
    from app.services.email_service import email_service

    org_id = get_org_id_for_user(user, app_db)
    if not data.lead_ids:
        return BulkLeadEmailResponse(sent_count=0, failed_count=0, skipped_no_email=0)

    query = db.query(CRMLead).filter(CRMLead.id.in_(data.lead_ids))
    if org_id:
        query = query.filter(CRMLead.organization_id == org_id)
    # Substrate facility_id scope (Epic 12 Phase 3.7).
    query = apply_facility_id_scope(query, CRMLead, facility_ctx)
    leads = query.all()

    now = datetime.now()
    skipped = 0
    send_list = []

    for lead in leads:
        if not lead.contact_email:
            skipped += 1
            continue
        if lead.email_opt_in is False:
            skipped += 1
            continue
        send_list.append(lead)

    sent = failed = 0
    emails = [lead.contact_email for lead in send_list]
    if emails:
        # Run blocking SMTP calls in a thread pool so we don't stall the event loop.
        # For large lists this can take tens of seconds — keeping it off the async thread
        # prevents starving other concurrent requests.
        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(
            None,
            lambda: email_service.send_bulk_email_branded(
                to_emails=emails,
                subject=data.subject,
                body_text=data.body,
            ),
        )
        sent = result.get("success", 0)
        failed = result.get("failed", 0)
        if failed:
            logger.warning(
                f"[bulk_send_lead_email] {failed} failed: {result.get('failed_emails', [])}"
            )

    # Update activity timestamps only for leads where send was attempted
    for lead in send_list:
        lead.last_activity_at = now
        lead.updated_at = now
    db.commit()

    logger.info(
        f"[bulk_send_lead_email] sent={sent} failed={failed} skipped={skipped} "
        f"subject={data.subject!r}"
    )
    log_audit(
        db, org_id, user.id if user else None, ACTION_UPDATE, "CRMLead_bulk_email",
        resource_id=f"bulk_email:{sent}", ip_address=get_client_ip(request),
        changes={"sent": sent, "failed": failed, "skipped": skipped},
        facility_id=facility_ctx.facility_id if facility_ctx else None,
    )
    return BulkLeadEmailResponse(sent_count=sent, failed_count=failed, skipped_no_email=skipped)


# =============================================================================
# LEAD CSV IMPORT — mirrors contact import pattern
# =============================================================================


class LeadImportResponse(BaseModel):
    created: int = 0
    errors: List[str] = []


@router.post("/leads/import", response_model=LeadImportResponse)
async def import_leads_csv(
    request: Request,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """Import leads from a CSV file.

    Expected columns (case-insensitive, flexible naming):
    Name, Phone, Email, Status, Lead Source, City, State, Zip, Notes,
    Disposition, Facility, Referred By, How Did You Hear
    """
    import csv
    import io

    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        raise HTTPException(status_code=400, detail="No organization")

    # Resolve facility_id for imported rows (Epic 12 Phase 3.7).
    resolved_facility_id = (
        resolve_write_facility_id(facility_ctx, None) if facility_ctx is not None else None
    )

    form = await request.form()
    file = form.get("file")
    if not file:
        raise HTTPException(status_code=400, detail="No file provided")

    contents = await file.read()
    text = contents.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))

    # Normalize column headers
    def _norm(s: str) -> str:
        return s.strip().lower().replace(" ", "_").replace("-", "_")

    COL_MAP = {
        "name": "contact_name",
        "full_name": "contact_name",
        "contact_name": "contact_name",
        "phone": "contact_phone",
        "phone_number": "contact_phone",
        "contact_phone": "contact_phone",
        "email": "contact_email",
        "email_address": "contact_email",
        "contact_email": "contact_email",
        "status": "status",
        "lead_status": "status",
        "lead_source": "lead_source",
        "source": "lead_source",
        "city": "contact_city",
        "contact_city": "contact_city",
        "state": "contact_state",
        "contact_state": "contact_state",
        "zip": "contact_zip",
        "zip_code": "contact_zip",
        "contact_zip": "contact_zip",
        "address": "contact_address",
        "contact_address": "contact_address",
        "notes": "notes",
        "disposition": "disposition",
        "facility": "facility_name",
        "facility_name": "facility_name",
        "referred_by": "referred_by",
        "referral_source": "referral_source",
        "how_did_you_hear": "how_did_you_hear",
        "how_heard": "how_did_you_hear",
    }

    from app.core.pii_encryption import compute_pii_hash, compute_crm_phone_hash

    created = 0
    errors = []
    for i, raw_row in enumerate(reader, start=2):
        try:
            row = {COL_MAP.get(_norm(k), _norm(k)): (v.strip() if v else None) for k, v in raw_row.items() if k}

            if not any(row.get(f) for f in ("contact_name", "contact_phone", "contact_email")):
                errors.append(f"Row {i}: missing name, phone, or email — skipped")
                continue

            lead = CRMLead(
                organization_id=org_id,
                facility_id=resolved_facility_id,
                lead_id=f"IMPORT-{uuid.uuid4().hex[:12].upper()}",
                lead_source=row.get("lead_source") or "csv_import",
                # 2026-06-01: unified intake default (reverted from 'open').
                # CSV rows that explicitly carry a status are still honored.
                status=row.get("status") or "new",
                contact_name=row.get("contact_name"),
                contact_phone=row.get("contact_phone"),
                contact_email=row.get("contact_email"),
                contact_address=row.get("contact_address"),
                contact_city=row.get("contact_city"),
                contact_state=row.get("contact_state"),
                contact_zip=row.get("contact_zip"),
                contact_phone_hash=compute_crm_phone_hash(row.get("contact_phone")),
                contact_email_hash=compute_pii_hash(row.get("contact_email"), "email") if row.get("contact_email") else None,
                contact_name_hash=compute_pii_hash(row.get("contact_name"), "name") if row.get("contact_name") else None,
                notes=row.get("notes"),
                disposition=row.get("disposition"),
                facility_name=row.get("facility_name"),
                referred_by=row.get("referred_by"),
                referral_source=row.get("referral_source"),
                how_did_you_hear=row.get("how_did_you_hear"),
                is_manual_entry=True,
                created_by_user_id=user.id if user else None,
                lead_created_at=datetime.now(),
                created_at=datetime.now(),
                updated_at=datetime.now(),
                is_deleted=False,
                lead_score=0,
                lead_status_flag="none",
                last_activity_at=datetime.now(),
            )
            db.add(lead)
            created += 1
        except Exception as e:
            errors.append(f"Row {i}: {str(e)}")

    if created:
        log_audit(
            db, org_id, user.id if user else None, ACTION_CREATE, "CRMLead_import",
            ip_address=get_client_ip(request),
            changes={"created": created, "errors_count": len(errors)},
            facility_id=resolved_facility_id,
        )
        db.commit()

    logger.info(f"CSV lead import: created={created}, errors={len(errors)}")
    return LeadImportResponse(created=created, errors=errors[:50])


# =============================================================================
# LEAD CSV EXPORT
# =============================================================================


@router.get("/leads/{lead_id}", response_model=LeadDetail)
async def get_lead_by_id(
    request: Request,
    lead_id: int = Path(..., description="Lead database ID"),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """
    Get detailed information for a specific lead.

    Handles legacy column mapping (name -> contact_name, phone -> contact_phone)
    and enriches from power_dialer_leads if needed.
    """
    try:
        org_id = get_org_id_for_user(user, app_db)
        lead = get_lead_or_403(lead_id, org_id, db)
        # Enforce facility scope (Epic 12 Phase 3.7).
        check_lead_facility_id_access(lead, facility_ctx)

        # HIPAA audit: log PHI access
        log_audit(db, org_id, user.id if hasattr(user, 'id') else None,
                  ACTION_VIEW, "lead", resource_id=str(lead_id),
                  ip_address=get_client_ip(request),
                  facility_id=getattr(lead, "facility_id", None))

        # Convert to dict for potential enrichment
        lead_data = LeadDetail.model_validate(lead).model_dump()

        # Map legacy columns to new columns if new columns are empty
        # The database has both 'name'/'phone' (legacy) and 'contact_name'/'contact_phone' (new)
        if hasattr(lead, 'name') and lead.name and not lead_data.get('contact_name'):
            lead_data['contact_name'] = lead.name
            lead_data['patient_name'] = lead.name
            logger.info(f"Lead {lead_id}: Using legacy 'name' column: {lead.name}")

        if hasattr(lead, 'phone') and lead.phone and not lead_data.get('contact_phone'):
            lead_data['contact_phone'] = lead.phone
            logger.info(f"Lead {lead_id}: Using legacy 'phone' column")

        # If still no contact info, try to enrich from power_dialer_leads
        if not lead_data.get('contact_name') and not lead_data.get('patient_name'):
            power_dialer_lead = None

            # Try to find matching power_dialer_lead by facebook_lead_id -> meta_lead_id
            if lead.facebook_lead_id:
                power_dialer_lead = app_db.query(PowerDialerLead).filter(
                    PowerDialerLead.meta_lead_id == lead.facebook_lead_id
                ).first()

            # If no match, try by phone number
            phone_to_check = lead_data.get('contact_phone') or (lead.phone if hasattr(lead, 'phone') else None)
            if not power_dialer_lead and phone_to_check:
                clean_phone = ''.join(filter(str.isdigit, phone_to_check or ''))
                if len(clean_phone) >= 10:
                    power_dialer_lead = app_db.query(PowerDialerLead).filter(
                        PowerDialerLead.phone_number.contains(clean_phone[-10:])
                    ).first()

            # Enrich data from power_dialer_lead if found
            if power_dialer_lead:
                logger.info(f"Enriching lead {lead_id} from power_dialer_lead {power_dialer_lead.id}")

                if power_dialer_lead.full_name and not lead_data.get('contact_name'):
                    lead_data['contact_name'] = power_dialer_lead.full_name
                    lead_data['patient_name'] = power_dialer_lead.full_name

                if power_dialer_lead.phone_number and not lead_data.get('contact_phone'):
                    lead_data['contact_phone'] = power_dialer_lead.phone_number

                if power_dialer_lead.state and not lead_data.get('contact_state'):
                    lead_data['contact_state'] = power_dialer_lead.state

                if power_dialer_lead.facility_name and not lead_data.get('facility_name'):
                    lead_data['facility_name'] = power_dialer_lead.facility_name

        # Compute data completeness indicators
        has_gclid = bool(lead.gclid)
        has_campaign_match = bool(lead.campaign_id)
        has_sf_lead_match = bool(getattr(lead, 'ben_integration', None) and lead.ben_integration.ben_patient_id)
        has_contact_info = bool(
            lead.contact_name or lead.contact_phone or lead.contact_email
            or (hasattr(lead, 'name') and lead.name)
            or (hasattr(lead, 'phone') and lead.phone)
        )
        has_call_data = False
        if lead.gclid:
            has_call_data = bool(
                app_db.query(CallLevelData.call_id).filter(
                    CallLevelData.gclid == lead.gclid,
                    CallLevelData.organization_id == org_id
                ).limit(1).first()
            )
        completeness_score = sum([
            has_gclid, has_campaign_match, has_sf_lead_match,
            has_call_data, has_contact_info
        ])
        lead_data['data_completeness'] = DataCompleteness(
            has_gclid=has_gclid,
            has_campaign_match=has_campaign_match,
            has_sf_lead_match=has_sf_lead_match,
            has_call_data=has_call_data,
            has_contact_info=has_contact_info,
            completeness_score=completeness_score,
        ).model_dump()

        return LeadDetail(**lead_data)

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching lead {lead_id}: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error fetching prospect: {str(e)}")


@router.post("/leads", response_model=LeadDetail)
async def create_lead(
    lead_data: LeadCreateRequest,
    request: Request,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """
    Create a new lead manually (Feature 1.1).
    This allows users to add leads that weren't captured through Google Ads.
    """
    try:
        org_id = get_org_id_for_user(user, app_db)
        require_org_for_writer(user, org_id)

        # Generate a unique lead_id for manual entries
        lead_id = f"MANUAL-{uuid.uuid4().hex[:12].upper()}"

        # Resolve facility_id (Epic 12 Phase 3.7): prefer ctx.facility_id;
        # fall back to the request body when in all-facilities mode.
        body_facility_id = (
            str(lead_data.facility_id) if lead_data.facility_id is not None else None
        )
        resolved_facility_id = resolve_write_facility_id(facility_ctx, body_facility_id)

        # Create the new lead
        from app.core.pii_encryption import compute_pii_hash, compute_crm_phone_hash
        new_lead = CRMLead(
            organization_id=org_id,
            lead_id=lead_id,
            lead_source=lead_data.lead_source,
            campaign_id=lead_data.campaign_id,
            campaign_name=lead_data.campaign_name,
            status=lead_data.status or "new",  # 2026-06-01: unified intake default (reverted from 'open')
            contact_name=lead_data.contact_name,
            contact_phone=lead_data.contact_phone,
            contact_email=lead_data.contact_email,
            contact_address=lead_data.contact_address,
            contact_city=lead_data.contact_city,
            contact_state=lead_data.contact_state,
            contact_zip=lead_data.contact_zip,
            # PII hash columns for search
            contact_phone_hash=compute_crm_phone_hash(lead_data.contact_phone),
            contact_email_hash=compute_pii_hash(lead_data.contact_email, "email") if lead_data.contact_email else None,
            contact_name_hash=compute_pii_hash(lead_data.contact_name, "name") if lead_data.contact_name else None,
            notes=lead_data.notes,
            is_manual_entry=True,
            created_by_user_id=user.id if user else None,
            lead_created_at=datetime.now(),
            created_at=datetime.now(),
            updated_at=datetime.now(),
            is_deleted=False,
            lead_score=0,
            # Salesforce-like fields
            closer_user_id=lead_data.closer_user_id,
            lead_owner_user_id=lead_data.lead_owner_user_id or (user.id if user else None),
            call_note=lead_data.call_note,
            chat_id=lead_data.chat_id,
            lead_status_flag=lead_data.lead_status_flag or 'none',
            disposition=lead_data.disposition,
            facility_id=resolved_facility_id,
            facility_name=lead_data.facility_name,
            referred_by=lead_data.referred_by,
            referral_source=lead_data.referral_source,
            hotlist_note=lead_data.hotlist_note,
            is_hotlist=lead_data.is_hotlist or False,
            alumni_followup_stage=lead_data.alumni_followup_stage,
            is_form=lead_data.is_form or False,
            form_name=lead_data.form_name,
            email_opt_in=lead_data.email_opt_in or False,
            last_activity_at=datetime.now(),
            # Patient-Inquiry fields (migration 115)
            qualifying_factors=lead_data.qualifying_factors or [],
            how_did_you_hear=lead_data.how_did_you_hear,
            labels=lead_data.labels or [],
        )

        db.add(new_lead)
        log_audit(db, org_id, user.id if user else None, ACTION_CREATE, "CRMLead",
                  resource_id=lead_id, ip_address=get_client_ip(request),
                  facility_id=getattr(new_lead, "facility_id", None))
        db.commit()
        db.refresh(new_lead)

        logger.info(f"Created manual lead {new_lead.id} by user {user.id if user else 'API'}")

        return LeadDetail.model_validate(new_lead)

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error creating lead: {str(e)}")
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error creating prospect: {str(e)}")


@router.post("/leads/bulk-update", response_model=BulkUpdateResponse)
async def bulk_update_leads(
    bulk_data: BulkUpdateRequest,
    request: Request,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """
    Bulk update multiple leads at once (Feature 1.2).
    Maximum 100 leads per request.
    """
    try:
        org_id = get_org_id_for_user(user, app_db)
        require_org_for_writer(user, org_id)

        if len(bulk_data.lead_ids) > 100:
            raise HTTPException(status_code=400, detail="Maximum 100 prospects per bulk update")

        if len(bulk_data.lead_ids) == 0:
            raise HTTPException(status_code=400, detail="No prospect IDs provided")

        updated_count = 0
        failed_ids = []
        errors = []

        # Process each lead
        for lead_id in bulk_data.lead_ids:
            try:
                lead_query = db.query(CRMLead).filter(
                    CRMLead.id == lead_id,
                    or_(CRMLead.is_deleted == False, CRMLead.is_deleted.is_(None))
                )
                if org_id:
                    lead_query = lead_query.filter(CRMLead.organization_id == org_id)
                # Substrate facility_id scope (Epic 12 Phase 3.7).
                lead_query = apply_facility_id_scope(lead_query, CRMLead, facility_ctx)
                lead = lead_query.first()

                if not lead:
                    failed_ids.append(lead_id)
                    errors.append(f"Lead {lead_id} not found or deleted")
                    continue

                # Apply updates (with auto-logging for status/assignment changes)
                updates = bulk_data.updates
                import uuid as _uuid
                if "status" in updates and updates["status"] is not None and updates["status"] != lead.status:
                    db.add(CRMNote(
                        id=str(_uuid.uuid4()), organization_id=lead.organization_id,
                        lead_id=lead.id, user_id=user.id if user else None,
                        content=f"Status changed from **{lead.status or 'none'}** to **{updates['status']}** (bulk update)",
                        note_type="status_change",
                        metadata_json={"old_status": lead.status, "new_status": updates["status"], "bulk": True},
                    ))
                    lead.status = updates["status"]
                if "vob_verified" in updates and updates["vob_verified"] is not None:
                    lead.vob_verified = updates["vob_verified"]
                if "admitted" in updates and updates["admitted"] is not None:
                    lead.admitted = updates["admitted"]
                    if updates["admitted"] and not lead.admitted_at:
                        lead.admitted_at = datetime.utcnow()
                    elif not updates["admitted"]:
                        lead.admitted_at = None
                if "rate" in updates and updates["rate"] is not None:
                    lead.rate = updates["rate"]
                if "assigned_to_user_id" in updates and updates["assigned_to_user_id"] is not None:
                    lead.assigned_to_user_id = updates["assigned_to_user_id"]
                if "add_note" in updates and updates["add_note"]:
                    # Append note instead of replacing
                    existing_notes = lead.notes or ""
                    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
                    lead.notes = f"{existing_notes}\n[{timestamp}] {updates['add_note']}".strip()

                lead.updated_at = datetime.now()
                updated_count += 1

            except Exception as e:
                failed_ids.append(lead_id)
                errors.append(f"Error updating lead {lead_id}: {str(e)}")

        log_audit(db, org_id, user.id if user else None, ACTION_UPDATE, "CRMLead_bulk",
                  ip_address=get_client_ip(request),
                  changes={"lead_ids": bulk_data.lead_ids, "updates": bulk_data.updates,
                           "updated_count": updated_count, "failed_count": len(failed_ids)},
                  facility_id=facility_ctx.facility_id if facility_ctx else None)
        db.commit()

        logger.info(f"Bulk updated {updated_count} leads, {len(failed_ids)} failed")

        return BulkUpdateResponse(
            updated_count=updated_count,
            failed_ids=failed_ids,
            errors=errors
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in bulk update: {str(e)}")
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error in bulk update: {str(e)}")


@router.delete("/leads/bulk", response_model=BulkUpdateResponse)
async def bulk_delete_leads(
    bulk_data: BulkDeleteRequest,
    request: Request,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """
    Bulk soft delete multiple leads (Feature 1.3).
    Maximum 100 leads per request.
    Must be defined before /leads/{lead_id} to avoid route conflict.
    """
    try:
        org_id = get_org_id_for_user(user, app_db)
        require_org_for_writer(user, org_id)
        require_role(user, org_id, app_db, 'admin', capability='crm.lead.delete')  # RBAC: bulk delete requires admin

        if _is_delete_disabled(org_id, db):
            raise HTTPException(status_code=403, detail="Deletion disabled for this organization. Use disposition instead.")

        if len(bulk_data.lead_ids) > 100:
            raise HTTPException(status_code=400, detail="Maximum 100 prospects per bulk delete")

        updated_count = 0
        failed_ids = []
        errors = []

        for lead_id in bulk_data.lead_ids:
            try:
                lead_query = db.query(CRMLead).filter(
                    CRMLead.id == lead_id,
                    or_(CRMLead.is_deleted == False, CRMLead.is_deleted.is_(None))
                )
                if org_id:
                    lead_query = lead_query.filter(CRMLead.organization_id == org_id)
                # Substrate facility_id scope (Epic 12 Phase 3.7).
                lead_query = apply_facility_id_scope(lead_query, CRMLead, facility_ctx)
                lead = lead_query.first()

                if not lead:
                    failed_ids.append(lead_id)
                    errors.append(f"Lead {lead_id} not found or already deleted")
                    continue

                lead.is_deleted = True
                lead.deleted_at = datetime.now()
                lead.deleted_by_user_id = user.id if user else None
                lead.updated_at = datetime.now()
                updated_count += 1

            except Exception as e:
                failed_ids.append(lead_id)
                errors.append(f"Error deleting lead {lead_id}: {str(e)}")

        log_audit(db, org_id, user.id if user else None, ACTION_DELETE, "CRMLead_bulk",
                  ip_address=get_client_ip(request),
                  changes={"lead_ids": bulk_data.lead_ids, "deleted_count": updated_count,
                           "failed_count": len(failed_ids)},
                  facility_id=facility_ctx.facility_id if facility_ctx else None)
        db.commit()

        logger.info(f"Bulk deleted {updated_count} leads, {len(failed_ids)} failed")

        return BulkUpdateResponse(
            updated_count=updated_count,
            failed_ids=failed_ids,
            errors=errors
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in bulk delete: {str(e)}")
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error in bulk delete: {str(e)}")


@router.delete("/leads/{lead_id}")
async def delete_lead(
    request: Request,
    lead_id: int = Path(..., description="Lead database ID"),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """
    Soft delete a lead (Feature 1.3).
    The lead is marked as deleted but not permanently removed.
    """
    try:
        org_id = get_org_id_for_user(user, app_db)
        require_org_for_writer(user, org_id)
        require_role(user, org_id, app_db, 'member', capability='crm.lead.delete')  # RBAC: viewers cannot delete

        if _is_delete_disabled(org_id, db):
            raise HTTPException(status_code=403, detail="Deletion disabled for this organization. Use disposition instead.")

        lead = get_lead_or_403(lead_id, org_id, db)
        check_lead_facility_id_access(lead, facility_ctx)

        if lead.is_deleted:
            raise HTTPException(status_code=400, detail="Prospect is already deleted")

        lead.is_deleted = True
        lead.deleted_at = datetime.now()
        lead.deleted_by_user_id = user.id if user else None
        lead.updated_at = datetime.now()

        log_audit(db, org_id, user.id if user else None, ACTION_DELETE, "CRMLead",
                  resource_id=str(lead_id), ip_address=get_client_ip(request),
                  facility_id=getattr(lead, "facility_id", None))
        db.commit()

        logger.info(f"Soft deleted lead {lead_id} by user {user.id if user else 'API'}")

        return {"message": "Prospect deleted successfully", "lead_id": lead_id}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting lead {lead_id}: {str(e)}")
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error deleting prospect: {str(e)}")


@router.post("/leads/{lead_id}/restore", response_model=LeadDetail)
async def restore_lead(
    request: Request,
    lead_id: int = Path(..., description="Lead database ID"),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """
    Restore a soft-deleted lead (Feature 1.3).
    """
    try:
        org_id = get_org_id_for_user(user, app_db)
        require_org_for_writer(user, org_id)
        lead = get_lead_or_403(lead_id, org_id, db)
        check_lead_facility_id_access(lead, facility_ctx)

        if not lead.is_deleted:
            raise HTTPException(status_code=400, detail="Prospect is not deleted")

        lead.is_deleted = False
        lead.deleted_at = None
        lead.deleted_by_user_id = None
        lead.updated_at = datetime.now()

        log_audit(db, org_id, user.id if user else None, ACTION_UPDATE, "CRMLead",
                  resource_id=str(lead_id), ip_address=get_client_ip(request),
                  changes={"action": "restore", "is_deleted": {"old": True, "new": False}},
                  facility_id=getattr(lead, "facility_id", None))
        db.commit()
        db.refresh(lead)

        logger.info(f"Restored lead {lead_id} by user {user.id if user else 'API'}")

        return LeadDetail.model_validate(lead)

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error restoring lead {lead_id}: {str(e)}")
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error restoring prospect: {str(e)}")


def _create_system_notes(db: Session, lead, update_data, user):
    """Auto-create system notes for significant field changes."""
    import uuid as _uuid
    notes_to_add = []
    user_id = user.id if user else None

    # Status change
    if update_data.status is not None and update_data.status != lead.status:
        notes_to_add.append(CRMNote(
            id=str(_uuid.uuid4()),
            organization_id=lead.organization_id,
            lead_id=lead.id,
            user_id=user_id,
            content=f"Status changed from **{lead.status or 'none'}** to **{update_data.status}**",
            note_type="status_change",
            metadata_json={"old_status": lead.status, "new_status": update_data.status},
        ))

    # Assignment change
    if update_data.assigned_to_user_id is not None and update_data.assigned_to_user_id != lead.assigned_to_user_id:
        assignee = db.query(User).filter(User.id == update_data.assigned_to_user_id).first() if update_data.assigned_to_user_id else None
        assignee_name = f"{getattr(assignee, 'first_name', '') or ''} {getattr(assignee, 'last_name', '') or ''}".strip() if assignee else "Unassigned"
        assignee_name = assignee_name or (assignee.email if assignee else "Unassigned")
        notes_to_add.append(CRMNote(
            id=str(_uuid.uuid4()),
            organization_id=lead.organization_id,
            lead_id=lead.id,
            user_id=user_id,
            content=f"Lead assigned to **{assignee_name}**",
            note_type="assignment",
            metadata_json={"old_assignee": lead.assigned_to_user_id, "new_assignee": update_data.assigned_to_user_id},
        ))

    # Lead owner change
    if hasattr(update_data, 'lead_owner_user_id') and update_data.lead_owner_user_id is not None and update_data.lead_owner_user_id != getattr(lead, 'lead_owner_user_id', None):
        owner = db.query(User).filter(User.id == update_data.lead_owner_user_id).first() if update_data.lead_owner_user_id else None
        owner_name = f"{getattr(owner, 'first_name', '') or ''} {getattr(owner, 'last_name', '') or ''}".strip() if owner else "Unassigned"
        owner_name = owner_name or (owner.email if owner else "Unassigned")
        notes_to_add.append(CRMNote(
            id=str(_uuid.uuid4()),
            organization_id=lead.organization_id,
            lead_id=lead.id,
            user_id=user_id,
            content=f"Lead owner set to **{owner_name}**",
            note_type="assignment",
            metadata_json={"field": "lead_owner_user_id", "new_value": update_data.lead_owner_user_id},
        ))

    # VOB verified
    if update_data.vob_verified is not None and update_data.vob_verified != lead.vob_verified:
        action = "verified" if update_data.vob_verified else "unverified"
        notes_to_add.append(CRMNote(
            id=str(_uuid.uuid4()),
            organization_id=lead.organization_id,
            lead_id=lead.id,
            user_id=user_id,
            content=f"VOB marked as **{action}**",
            note_type="system",
            metadata_json={"field": "vob_verified", "value": update_data.vob_verified},
        ))

    # Admitted
    if update_data.admitted is not None and update_data.admitted != lead.admitted:
        action = "admitted" if update_data.admitted else "un-admitted"
        notes_to_add.append(CRMNote(
            id=str(_uuid.uuid4()),
            organization_id=lead.organization_id,
            lead_id=lead.id,
            user_id=user_id,
            content=f"Lead marked as **{action}**",
            note_type="system",
            metadata_json={"field": "admitted", "value": update_data.admitted},
        ))

    # Disposition change
    if hasattr(update_data, 'disposition') and update_data.disposition is not None and update_data.disposition != getattr(lead, 'disposition', None):
        notes_to_add.append(CRMNote(
            id=str(_uuid.uuid4()),
            organization_id=lead.organization_id,
            lead_id=lead.id,
            user_id=user_id,
            content=f"Disposition set to **{update_data.disposition}**",
            note_type="system",
            metadata_json={"field": "disposition", "old": getattr(lead, 'disposition', None), "new": update_data.disposition},
        ))

    for note in notes_to_add:
        db.add(note)


@router.patch("/leads/{lead_id}/status")
async def update_lead_status(
    request: Request,
    lead_id: int = Path(..., description="Lead database ID"),
    update_data: LeadUpdateRequest = None,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """
    Update lead status and related fields.
    Supports all editable fields including contact info, assignment, and custom fields.
    """
    try:
        org_id = get_org_id_for_user(user, app_db)
        require_org_for_writer(user, org_id)
        lead = get_lead_or_403(lead_id, org_id, db)
        check_lead_facility_id_access(lead, facility_ctx)

        # Check if lead is soft-deleted
        if lead.is_deleted:
            raise HTTPException(status_code=400, detail="Cannot update a deleted prospect")

        # Pre-admit validation gate: block transition to "admitted" if readiness not met
        if update_data.status and update_data.status.lower() == 'admitted':
            readiness = _check_admit_readiness(lead, db)
            if not readiness.all_met:
                unmet = [item.label for item in readiness.required_docs if not item.met]
                raise HTTPException(
                    status_code=422,
                    detail={
                        "message": "Prospect has not met all pre-admit requirements",
                        "unmet": unmet,
                        "readiness": readiness.model_dump(),
                    },
                )

        # Auto-log significant changes BEFORE applying updates (captures old values)
        _create_system_notes(db, lead, update_data, user)

        # Capture old VOB-side values BEFORE applying updates so the post-commit
        # notification block can detect transitions to terminal states (approved/
        # denied/expired) triggered via lead-detail field edits (the "VOB Approved"
        # checkbox, "PA Approval Status" dropdown, and lead-level vob_status field).
        # These bypass dispatch_vob_status_change_notifications because they write
        # to crm_enhancement, not crm_vob_records.
        _old_vob_status = (lead.vob_status or "").lower() if getattr(lead, "vob_status", None) else None
        _old_vob_approved = bool(getattr(lead, "vob_approved", False))
        _old_pa_approval_status = getattr(lead, "pa_approval_status", None)

        # Update original fields if provided
        if update_data.status is not None:
            lead.status = update_data.status
        if update_data.vob_verified is not None:
            lead.vob_verified = update_data.vob_verified
        if update_data.admitted is not None:
            lead.admitted = update_data.admitted
            if update_data.admitted and not lead.admitted_at:
                from datetime import datetime as _dt
                lead.admitted_at = _dt.utcnow()
            elif not update_data.admitted:
                lead.admitted_at = None
        if update_data.vob_status is not None:
            lead.vob_status = update_data.vob_status
        if update_data.rate is not None:
            lead.rate = update_data.rate
        if update_data.notes is not None:
            lead.notes = update_data.notes

        # Update contact information (Feature 1.7) — recompute hashes on PII change
        from app.core.pii_encryption import compute_pii_hash, compute_crm_phone_hash
        if update_data.contact_name is not None:
            lead.contact_name = update_data.contact_name
            lead.contact_name_hash = compute_pii_hash(update_data.contact_name, "name")
        if update_data.contact_phone is not None:
            lead.contact_phone = update_data.contact_phone
            lead.contact_phone_hash = compute_crm_phone_hash(update_data.contact_phone)
        if update_data.contact_email is not None:
            lead.contact_email = update_data.contact_email
            lead.contact_email_hash = compute_pii_hash(update_data.contact_email, "email")
        if update_data.contact_address is not None:
            lead.contact_address = update_data.contact_address
        if update_data.contact_city is not None:
            lead.contact_city = update_data.contact_city
        if update_data.contact_state is not None:
            lead.contact_state = update_data.contact_state
        if update_data.contact_zip is not None:
            lead.contact_zip = update_data.contact_zip

        # Update assignment & follow-up (Feature 1.7)
        if update_data.assigned_to_user_id is not None:
            lead.assigned_to_user_id = update_data.assigned_to_user_id
        if update_data.next_follow_up_at is not None:
            lead.next_follow_up_at = update_data.next_follow_up_at
        if update_data.follow_up_notes is not None:
            lead.follow_up_notes = update_data.follow_up_notes

        # Update custom fields (Feature 1.7)
        if update_data.custom_fields is not None:
            # Merge with existing custom fields instead of replacing
            # Keys sent with None value are removed (supports delete from UI)
            existing_custom = dict(lead.custom_fields or {})
            existing_custom.update(update_data.custom_fields)
            lead.custom_fields = {k: v for k, v in existing_custom.items() if v is not None}

        # Update facility JSONB flags (merge, not replace)
        # Use dict copy to ensure SQLAlchemy detects the change (especially on SQLite TEXT backend)
        if update_data.facility_vob_flags is not None:
            import json as _json
            raw = lead.facility_vob_flags or {}
            existing = _json.loads(raw) if isinstance(raw, str) else dict(raw)
            existing.update(update_data.facility_vob_flags)
            lead.facility_vob_flags = existing

        if update_data.facility_admit_alerts is not None:
            import json as _json
            raw = lead.facility_admit_alerts or {}
            existing = _json.loads(raw) if isinstance(raw, str) else dict(raw)
            existing.update(update_data.facility_admit_alerts)
            lead.facility_admit_alerts = existing

        # Update all remaining fields from LeadUpdateRequest dynamically.
        # Fields already handled above (status, vob_verified, admitted, etc.)
        # are skipped via the _handled set to avoid double-setting.
        _handled = {
            'status', 'vob_verified', 'admitted', 'vob_status', 'rate', 'notes',
            'contact_name', 'contact_phone', 'contact_email', 'contact_address',
            'contact_city', 'contact_state', 'contact_zip',
            'assigned_to_user_id', 'next_follow_up_at', 'follow_up_notes',
            'custom_fields', 'facility_vob_flags', 'facility_admit_alerts',
        }
        for field_name, value in update_data.model_dump(exclude_unset=True).items():
            if field_name in _handled:
                continue
            if value is not None and hasattr(lead, field_name):
                setattr(lead, field_name, value)

        # --- Workflow automation triggers (before timestamp so workflow-modified fields are included) ---
        try:
            from app.services.crm_workflow_engine import evaluate_rules
            changed = {k: v for k, v in update_data.model_dump(exclude_unset=True).items()}
            evaluate_rules(db, app_db, org_id, lead, changed, user.id if user else None)
        except Exception as wf_err:
            logger.warning(f"Workflow eval error (non-fatal): {wf_err}")

        # Update timestamp (after workflow eval so all changes share the same timestamp)
        lead.updated_at = datetime.now()

        log_audit(db, org_id, user.id if user else None, ACTION_UPDATE, "CRMLead",
                  resource_id=str(lead_id), ip_address=get_client_ip(request),
                  facility_id=getattr(lead, "facility_id", None))
        db.commit()
        db.refresh(lead)

        # --- CRM Notification triggers ---
        try:
            from app.services.crm_notification_service import notify_crm_event
            lead_name = lead.contact_name or lead.patient_name or f"Lead #{lead.id}"

            # Status change notification
            if update_data.status is not None:
                _status_title = "Prospect Status Changed"
                _status_message = f"{lead_name} status changed to {update_data.status}"
                _status_extra = {"lead_id": lead.id, "new_status": update_data.status}
                # Assigned rep — respects their pref (default: in-app only).
                if lead.assigned_to_user_id:
                    notify_crm_event(
                        db, org_id, "status_changed", lead.assigned_to_user_id,
                        title=_status_title,
                        message=_status_message,
                        extra_data=_status_extra,
                    )
                # Managers — always emailed, regardless of their per-user pref,
                # because they're recipients by virtue of role.
                from app.services.crm_notification_service import notify_managers
                notify_managers(
                    db, org_id, "status_changed",
                    title=_status_title,
                    message=_status_message,
                    extra_data=_status_extra,
                    force_email=True,
                )

            # VOB-side field changes via lead detail (path c).
            # When the rep toggles "VOB Approved" / sets "PA Approval Status" /
            # writes lead.vob_status directly, those don't go through
            # dispatch_vob_status_change_notifications (which only fires on
            # CRMVOBRecord.status writes). Mirror the admin notification here so
            # admins are alerted regardless of which surface was used.
            from app.services.crm_notification_service import notify_managers as _notify_managers_vob
            _vob_event_fired = False  # dedup across the three fields below

            # Lead-level vob_status transitions to a terminal state
            _new_vob_status = (
                (update_data.vob_status or "").lower()
                if getattr(update_data, "vob_status", None)
                else None
            )
            if (
                _new_vob_status
                and _new_vob_status != _old_vob_status
                and _new_vob_status in ("approved", "approved_with_funds", "denied", "expired")
            ):
                _vob_label = {
                    "approved": "Approved",
                    "approved_with_funds": "Approved with Funds",
                    "denied": "Denied",
                    "expired": "Expired",
                }[_new_vob_status]
                _vob_event = {
                    "approved": "vob_approved",
                    "approved_with_funds": "vob_approved",
                    "denied": "vob_denied",
                    "expired": "vob_expired",
                }[_new_vob_status]
                _notify_managers_vob(
                    db, org_id, _vob_event,
                    title=f"VOB {_vob_label}: {lead_name}",
                    message=f"VOB for {lead_name} marked {_vob_label.lower()}",
                    extra_data={"lead_id": lead.id, "vob_status": _new_vob_status},
                    force_email=True,
                )
                _vob_event_fired = True

            # vob_approved boolean toggle (independent of vob_status; some clients
            # use the checkbox without setting the canonical vob_status)
            if (
                not _vob_event_fired
                and getattr(update_data, "vob_approved", None) is True
                and not _old_vob_approved
            ):
                _notify_managers_vob(
                    db, org_id, "vob_approved",
                    title=f"VOB Approved: {lead_name}",
                    message=f"VOB for {lead_name} marked approved",
                    extra_data={"lead_id": lead.id, "via": "vob_approved_checkbox"},
                    force_email=True,
                )
                _vob_event_fired = True

            # PA Approval Status change — fires under workflow_action so it
            # doesn't double-count as a VOB approval.
            _new_pa_status = getattr(update_data, "pa_approval_status", None)
            if _new_pa_status is not None and _new_pa_status != _old_pa_approval_status:
                _notify_managers_vob(
                    db, org_id, "workflow_action",
                    title=f"PA Approval Status: {lead_name}",
                    message=f"{lead_name} PA approval status set to {_new_pa_status}",
                    extra_data={"lead_id": lead.id, "pa_approval_status": _new_pa_status},
                    force_email=True,
                )

            # Admit trigger — send welcome letter + admin alert emails
            if update_data.status and update_data.status.lower() == 'admitted':
                try:
                    from app.services.crm_email_template_service import render_and_send_template
                    facility = lead.facility_name

                    # Welcome letter → patient email (if opt-in)
                    patient_email = getattr(lead, 'contact_email', None)
                    patient_opt_in = getattr(lead, 'patient_email_opt_in', True)
                    if patient_email and patient_opt_in:
                        render_and_send_template(db, lead, "welcome_letter", patient_email, facility)
                        logger.info(f"Welcome letter sent to {patient_email} for lead {lead.id}")

                    # Welcome letter → EC emails
                    for ec_attr in ('ec1_email', 'ec2_email'):
                        ec_email = getattr(lead, ec_attr, None)
                        if ec_email:
                            render_and_send_template(db, lead, "welcome_letter", ec_email, facility)

                    # Admin alert → facility contact email
                    # Looks up facility_contact_email from org settings; skips if not configured.
                    facility_email = None
                    try:
                        _org = db.query(Organization).filter(Organization.id == org_id).first()
                        if _org:
                            facility_email = (_org.settings or {}).get("crm", {}).get("facility_contact_email")
                    except Exception:
                        pass
                    if facility_email:
                        render_and_send_template(db, lead, "admin_alert", facility_email, facility)
                        logger.info(f"Admin alert sent to {facility_email} for lead {lead.id}")
                    else:
                        logger.debug(f"No facility_contact_email configured — admin alert skipped for lead {lead.id}")

                except Exception as admit_email_err:
                    logger.warning(f"Admit email trigger failed (non-blocking): {admit_email_err}")

                # In-app admit bell for the rep — separate from the template emails so
                # the bell fires even if SES/facility_contact_email is misconfigured.
                if lead.assigned_to_user_id:
                    try:
                        notify_crm_event(
                            db, org_id, "admit_alert", lead.assigned_to_user_id,
                            title="Lead Admitted",
                            message=f"{lead_name} was marked admitted",
                            extra_data={"lead_id": lead.id, "facility": lead.facility_name},
                        )
                    except Exception as admit_bell_err:
                        logger.warning(f"Admit in-app notification failed: {admit_bell_err}")

            # Assignment change notification
            if update_data.assigned_to_user_id is not None and update_data.assigned_to_user_id != (user.id if user else None):
                notify_crm_event(
                    db, org_id, "lead_assigned", update_data.assigned_to_user_id,
                    title="Prospect Assigned to You",
                    message=f"You were assigned {lead_name}",
                    extra_data={"lead_id": lead.id},
                )

            # Follower notifications — notify everyone following this lead
            from app.routes.crm.followers import notify_lead_followers
            changed_fields = [k for k, v in update_data.model_dump(exclude_unset=True).items() if v is not None]
            if changed_fields:
                summary = ", ".join(changed_fields[:3])
                if len(changed_fields) > 3:
                    summary += f" +{len(changed_fields) - 3} more"
                notify_lead_followers(
                    db, lead.id, user.id if user else 0,
                    title=f"Prospect Updated: {lead_name}",
                    message=f"Fields changed: {summary}",
                    extra_data={"lead_id": lead.id, "changed_fields": changed_fields},
                )

            db.commit()
        except Exception as notif_err:
            logger.warning(f"CRM notification trigger failed (non-blocking): {notif_err}")

        return LeadDetail.model_validate(lead)

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error updating lead {lead_id}: {str(e)}")
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error updating prospect: {str(e)}")


@router.get("/leads/{lead_id}/calls", response_model=List[CallDetail])
async def get_lead_calls(
    request: Request,
    lead_id: int = Path(..., description="Lead database ID"),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """
    Get all calls associated with a lead (matched by GCLID)
    Returns full call details including transcript, keyword, and landing page
    """
    try:
        org_id = get_org_id_for_user(user, app_db)
        lead = get_lead_or_403(lead_id, org_id, db)
        check_lead_facility_id_access(lead, facility_ctx)

        # HIPAA audit: log call record access
        log_audit(db, org_id, user.id if hasattr(user, 'id') else None,
                  ACTION_VIEW, "call_records", resource_id=str(lead_id),
                  ip_address=get_client_ip(request),
                  facility_id=getattr(lead, "facility_id", None))

        if not lead.gclid:
            return []

        # Find all calls with matching GCLID
        calls = app_db.query(CallLevelData).filter(
            CallLevelData.gclid == lead.gclid
        ).order_by(CallLevelData.call_datetime.desc()).all()

        return [CallDetail.model_validate(call) for call in calls]

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching calls for lead {lead_id}: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error fetching calls: {str(e)}")


# =========================================================================
# Single-Lead Email
# =========================================================================

class SendEmailRequest(BaseModel):
    subject: str = Field(..., min_length=1, max_length=500)
    body: str = Field(..., min_length=1, max_length=50000)


class SendEmailResponse(BaseModel):
    success: bool
    note_id: Optional[str] = None
    error: Optional[str] = None


@router.post("/leads/{lead_id}/email", response_model=SendEmailResponse)
async def send_lead_email(
    request: Request,
    lead_id: int = Path(...),
    data: SendEmailRequest = ...,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """Send an email to a lead and log it as a note."""
    org_id = get_org_id_for_user(user, app_db)
    lead = get_lead_or_403(lead_id, org_id, db)
    check_lead_facility_id_access(lead, facility_ctx)

    email = lead.contact_email
    if not email:
        raise HTTPException(status_code=400, detail="Prospect has no email address")

    try:
        from app.services.email_service import EmailService
        svc = EmailService()
        # Wrap plain text body in minimal HTML
        body_html = f"<div style='font-family:sans-serif;font-size:14px;line-height:1.6'>{data.body.replace(chr(10), '<br>')}</div>"
        sent = svc.send_email(email, data.subject, body_html, data.body)
        if not sent:
            return SendEmailResponse(success=False, error="Email service returned failure")
    except Exception as e:
        logger.error(f"Email send failed for lead {lead_id}: {e}")
        return SendEmailResponse(success=False, error=str(e))

    # Log as note
    note_id = str(uuid.uuid4())
    note = CRMNote(
        id=note_id,
        organization_id=lead.organization_id,
        lead_id=lead_id,
        user_id=user.id if user else None,
        content=f"Email sent — Subject: {data.subject}\n\n{data.body}",
        note_type="follow_up",
    )
    db.add(note)
    lead.last_activity_at = datetime.now()
    db.commit()

    return SendEmailResponse(success=True, note_id=note_id)


# =============================================================================
# ADMIT READINESS — Pre-admit validation gate
# =============================================================================

class AdmitReadinessItem(BaseModel):
    label: str
    met: bool

class AdmitReadinessResponse(BaseModel):
    vob_complete: bool
    assessment_done: bool
    required_docs: List[AdmitReadinessItem]
    all_met: bool


def _check_admit_readiness(lead, db: Session) -> AdmitReadinessResponse:
    """Evaluate whether a lead has met all pre-admit requirements."""
    from app.models.sqlalchemy_models import CRMVOBRecord, CRMLeadFile

    # 1. VOB approved — at least one VOB record with approved status
    vob_complete = db.query(CRMVOBRecord).filter(
        CRMVOBRecord.lead_id == lead.id,
        CRMVOBRecord.organization_id == lead.organization_id,
        CRMVOBRecord.status.in_(["approved", "approved_with_funds"]),
    ).first() is not None

    # 2. Assessment done — lead.assessment_status in terminal states
    assessment_done = (lead.assessment_status or '').lower() in (
        'completed', 'cleared', 'done', 'approved',
    )

    # 3. Required docs — check if any files have been uploaded
    file_count = db.query(func.count(CRMLeadFile.id)).filter(
        CRMLeadFile.lead_id == lead.id,
        CRMLeadFile.organization_id == lead.organization_id,
    ).scalar() or 0

    required_docs = [
        AdmitReadinessItem(label="VOB verification complete", met=vob_complete),
        AdmitReadinessItem(label="Clinical assessment complete", met=assessment_done),
        AdmitReadinessItem(label="Documents uploaded", met=file_count > 0),
    ]

    all_met = all(item.met for item in required_docs)

    return AdmitReadinessResponse(
        vob_complete=vob_complete,
        assessment_done=assessment_done,
        required_docs=required_docs,
        all_met=all_met,
    )


@router.get("/leads/{lead_id}/admit-readiness", response_model=AdmitReadinessResponse)
async def get_admit_readiness(
    request: Request,
    lead_id: int = Path(..., description="Lead database ID"),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """Return a checklist of pre-admit requirements and whether each is met."""
    org_id = get_org_id_for_user(user, app_db)
    lead = get_lead_or_403(lead_id, org_id, db)
    check_lead_facility_id_access(lead, facility_ctx)
    return _check_admit_readiness(lead, db)


# =============================================================================
# REFER OUT
# =============================================================================

class ReferOutRequest(BaseModel):
    referral_org: str = Field(..., min_length=1, max_length=255)
    representative: Optional[str] = Field(None, max_length=255)
    note: Optional[str] = Field(None, max_length=5000)
    reason: Optional[str] = Field(None, max_length=1000)
    recipient_email: Optional[str] = Field(None, max_length=255)


class ReferOutResponse(BaseModel):
    lead_id: int
    is_refer_out: bool
    outbound_referral_org: str
    outbound_representative: Optional[str]
    refer_out_note: Optional[str]
    reason_for_refer_out: Optional[str]


@router.post("/leads/{lead_id}/refer-out", response_model=ReferOutResponse)
async def refer_out_lead(
    request: Request,
    lead_id: int = Path(..., description="Lead database ID"),
    data: ReferOutRequest = ...,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """
    Refer a lead out to an external facility.

    Sets referral fields on the lead, logs a system note, and fires a
    refer_out notification to managers.
    """
    org_id = get_org_id_for_user(user, app_db)
    require_org_for_writer(user, org_id)
    lead = get_lead_or_403(lead_id, org_id, db)
    check_lead_facility_id_access(lead, facility_ctx)

    # Update referral fields
    lead.is_refer_out = True
    lead.outbound_referral_org = data.referral_org
    lead.outbound_representative = data.representative
    lead.refer_out_note = data.note
    lead.reason_for_refer_out = data.reason
    lead.status = "referred_out"  # Moves the lead into the Referred Out kanban column
    lead.last_activity_at = datetime.utcnow()
    if user:
        lead.last_modified_by_user_id = user.id
        lead.last_modified_at = datetime.utcnow()

    # Link to the receiving referral-source contact when a matching account exists.
    # Lookup: CRMAccount where name ilike referral_org AND account_type='referral_source';
    # take the first contact under that account (any rep; user can refine later).
    try:
        from app.models.sqlalchemy_models import CRMAccount, CRMContact
        from sqlalchemy import or_ as _or

        account = (
            db.query(CRMAccount)
            .filter(
                CRMAccount.organization_id == org_id,
                CRMAccount.account_type == "referral_source",
                CRMAccount.name.ilike(data.referral_org.strip()),
            )
            .first()
        )
        if account:
            contact = (
                db.query(CRMContact)
                .filter(
                    CRMContact.organization_id == org_id,
                    CRMContact.account_id == account.id,
                    _or(CRMContact.is_deleted == False, CRMContact.is_deleted.is_(None)),  # noqa: E712
                )
                .order_by(CRMContact.created_at.asc())
                .first()
            )
            if contact:
                lead.referred_to_contact_id = contact.id
    except Exception as e:
        logger.warning(f"Refer-out contact link lookup failed for lead {lead_id}: {e}")

    # Log system note on timeline
    user_name = user.full_name if user else "System"
    system_note = CRMNote(
        id=str(uuid.uuid4()),
        organization_id=lead.organization_id,
        lead_id=lead_id,
        user_id=user.id if user else None,
        content=f"Referred out to {data.referral_org}"
               + (f" (rep: {data.representative})" if data.representative else "")
               + (f" — {data.note}" if data.note else ""),
        note_type="system",
    )
    db.add(system_note)

    log_audit(
        db, org_id, user.id if user else None,
        ACTION_UPDATE, "lead", resource_id=str(lead_id),
        ip_address=get_client_ip(request),
        changes={"action": "refer_out", "referral_org": data.referral_org},
        facility_id=getattr(lead, "facility_id", None),
    )

    # Fire notification to managers
    try:
        from app.services.crm_notification_service import notify_managers
        lead_name = lead.contact_name or lead.patient_name or f"Prospect #{lead_id}"
        notify_managers(
            db, org_id, "refer_out",
            title=f"Referred Out: {lead_name}",
            message=f"{user_name} referred {lead_name} to {data.referral_org}",
            extra_data={"lead_id": lead_id, "referral_org": data.referral_org},
        )
    except Exception as e:
        logger.warning(f"Refer-out notification failed: {e}")

    # Send referral email — always notify Business Development if the org
    # has a BD address configured (Settings → CRM → Business Development
    # Email), plus the optional user-entered recipient (the receiving
    # facility's contact). BD gets the same patient-summary PDF for
    # tracking; receiving facility gets it for the handoff.
    bd_email = None
    try:
        org = db.query(Organization).filter(Organization.id == org_id).first()
        if org and org.settings:
            crm_settings = (org.settings or {}).get("crm", {}) or {}
            bd_email = (crm_settings.get("business_development_email") or "").strip() or None
    except Exception as e:
        logger.warning(f"Refer-out: failed to look up org BD email: {e}")

    email_recipients: list[str] = []
    if bd_email:
        email_recipients.append(bd_email)
    if data.recipient_email and data.recipient_email.strip():
        rcpt = data.recipient_email.strip()
        # Avoid duplicate when user typed the BD address into the modal.
        if rcpt.lower() != (bd_email or "").lower():
            email_recipients.append(rcpt)

    if email_recipients:
        try:
            import asyncio
            from app.services.vob_pdf_service import vob_pdf_service
            from app.services.email_service import email_service

            patient_name = lead.contact_name or lead.patient_name or "Patient"
            filename = f"Patient_Summary_{patient_name.replace(' ', '_')}_{datetime.utcnow().strftime('%Y%m%d')}.pdf"
            referral_org = data.referral_org
            reason = data.reason
            note_text = data.note

            def _send_refer_out_email(recipient: str, is_bd: bool):
                pdf_bytes = vob_pdf_service.generate_patient_summary_pdf(lead)
                subject_prefix = "[BD Notification] " if is_bd else ""
                bd_intro = (
                    "<p><em>Business Development copy — for tracking. The receiving "
                    "facility has been notified separately if a recipient was "
                    "provided.</em></p>"
                    if is_bd else ""
                )
                email_service.send_email_with_attachment(
                    to_email=recipient,
                    subject=f"{subject_prefix}Patient Referral: {patient_name} — from {user_name}",
                    body_html=(
                        f"{bd_intro}"
                        f"<p>{user_name} has referred <strong>{patient_name}</strong> "
                        f"to <strong>{referral_org}</strong>.</p>"
                        f"{'<p><strong>Reason:</strong> ' + reason + '</p>' if reason else ''}"
                        f"{'<p><strong>Notes:</strong> ' + note_text + '</p>' if note_text else ''}"
                        f"<p>Please see the attached patient summary PDF for details.</p>"
                        f"<hr/><p style='font-size:11px;color:#999'>Sent via ClarionLabs CRM</p>"
                    ),
                    body_text=f"Patient referral from {user_name}. See attached PDF.",
                    attachments=[(filename, pdf_bytes, "application/pdf")],
                )

            loop = asyncio.get_event_loop()
            for rcpt in email_recipients:
                is_bd = (rcpt == bd_email)
                # Each send goes to the same executor — they serialize, which
                # is fine for a 2-recipient list. Catch per-recipient so one
                # bounced address doesn't block the other.
                try:
                    await loop.run_in_executor(None, _send_refer_out_email, rcpt, is_bd)
                    logger.info(f"Refer-out email sent to {rcpt}{' (BD)' if is_bd else ''} for lead {lead_id}")
                except Exception as send_err:
                    logger.warning(f"Refer-out email to {rcpt} failed: {send_err}")
        except Exception as e:
            logger.warning(f"Refer-out email setup failed: {e}")

    db.commit()

    return ReferOutResponse(
        lead_id=lead_id,
        is_refer_out=True,
        outbound_referral_org=data.referral_org,
        outbound_representative=data.representative,
        refer_out_note=data.note,
        reason_for_refer_out=data.reason,
    )
