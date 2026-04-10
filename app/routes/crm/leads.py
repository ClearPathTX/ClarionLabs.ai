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
from sqlalchemy import or_, func
from sqlalchemy.orm import Session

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
from .helpers import get_user_or_api_key, get_org_id_for_user
from app.core.security import get_api_key, get_current_user
from app.db.session import get_db
from app.models.sqlalchemy_models import User, CRMEnhancement, CallLevelData, PowerDialerLead, CRMLeadNote
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
from app.services.audit_service import log_audit, compute_changes, get_client_ip, ACTION_CREATE, ACTION_UPDATE, ACTION_DELETE, ACTION_VIEW, ACTION_EXPORT


router = APIRouter(tags=["CRM - Leads"])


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
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get paginated list of leads with filtering and search.
    By default, soft-deleted leads are excluded.
    """
    try:
        org_id = get_org_id_for_user(user, db)

        # Build query — load_only list-view columns to avoid temp_file_limit on large orgs (Flagler = 1.8M rows)
        from sqlalchemy.orm import load_only
        query = db.query(CRMEnhancement).options(load_only(
            CRMEnhancement.id,
            CRMEnhancement.lead_id,
            CRMEnhancement.status,
            CRMEnhancement.campaign_name,
            CRMEnhancement.campaign_id,
            CRMEnhancement.ad_group_name,
            CRMEnhancement.lead_source,
            CRMEnhancement.lead_created_at,
            CRMEnhancement.vob_verified,
            CRMEnhancement.admitted,
            CRMEnhancement.vob_status,
            CRMEnhancement.rate,
            CRMEnhancement.gclid,
            CRMEnhancement.notes,
            CRMEnhancement.contact_name,
            CRMEnhancement.contact_phone,
            CRMEnhancement.contact_email,
            CRMEnhancement.lead_score,
            CRMEnhancement.assigned_to_user_id,
            CRMEnhancement.next_follow_up_at,
            CRMEnhancement.is_manual_entry,
            CRMEnhancement.is_deleted,
            CRMEnhancement.lead_status_flag,
            CRMEnhancement.disposition,
            CRMEnhancement.facility_name,
            CRMEnhancement.is_hotlist,
            CRMEnhancement.last_activity_at,
            CRMEnhancement.organization_id,
            CRMEnhancement.contact_phone_hash,
            CRMEnhancement.contact_email_hash,
            CRMEnhancement.ben_patient_id,
        ))

        if org_id:
            query = query.filter(CRMEnhancement.organization_id == org_id)

        # Filter out soft-deleted leads by default (Feature 1.3)
        if not include_deleted:
            query = query.filter(
                or_(CRMEnhancement.is_deleted == False, CRMEnhancement.is_deleted.is_(None))
            )

        # Apply filters
        if status:
            query = query.filter(CRMEnhancement.status == status)

        if vob_verified is not None:
            query = query.filter(CRMEnhancement.vob_verified == vob_verified)

        if admitted is not None:
            query = query.filter(CRMEnhancement.admitted == admitted)

        if lead_source:
            query = query.filter(CRMEnhancement.lead_source == lead_source)

        if campaign_id:
            query = query.filter(CRMEnhancement.campaign_id == campaign_id)

        # Filter by assigned user (Feature 1.7)
        if assigned_to:
            query = query.filter(CRMEnhancement.assigned_to_user_id == assigned_to)

        if search:
            from app.core.pii_encryption import compute_pii_hash
            search_term = search.strip()

            # Non-PII fields: lead_id and gclid (not encrypted, use prefix match)
            search_conditions = [
                CRMEnhancement.lead_id.ilike(f"{search_term}%"),
                CRMEnhancement.gclid.ilike(f"{search_term}%"),
            ]

            # PII fields: try exact match via hash
            digits_only = ''.join(filter(str.isdigit, search_term))
            if len(digits_only) >= 7:
                phone_hash = compute_pii_hash(digits_only, "phone")
                if phone_hash:
                    search_conditions.append(CRMEnhancement.contact_phone_hash == phone_hash)
            if "@" in search_term:
                email_hash = compute_pii_hash(search_term, "email")
                if email_hash:
                    search_conditions.append(CRMEnhancement.contact_email_hash == email_hash)

            # Name search: app-level decrypt-and-filter (org-scoped via RLS)
            if not digits_only and "@" not in search_term:
                org_leads = query.limit(500).all()  # Capped to prevent timeout on large orgs
                search_lower = search_term.lower()
                name_matched_ids = [
                    l.id for l in org_leads
                    if l.contact_name and search_lower in l.contact_name.lower()
                ]
                if name_matched_ids:
                    search_conditions.append(CRMEnhancement.id.in_(name_matched_ids))

            query = query.filter(or_(*search_conditions))

        if date_from:
            query = query.filter(CRMEnhancement.lead_created_at >= date_from)

        if date_to:
            query = query.filter(CRMEnhancement.lead_created_at <= date_to)

        # Validate sort column against whitelist
        SORTABLE_COLUMNS = {
            "lead_created_at", "created_at", "updated_at", "status",
            "contact_name", "lead_score", "last_activity_at", "facility_name",
            "id",
        }
        if sort_by not in SORTABLE_COLUMNS:
            sort_by = "lead_created_at"

        # Apply sorting
        sort_col = getattr(CRMEnhancement, sort_by, CRMEnhancement.lead_created_at)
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
                           "date_to": str(date_to) if date_to else None, "page": page, "results": total})

        # Build list items with lightweight completeness score
        lead_items = []
        for lead in leads:
            item = LeadListItem.model_validate(lead)
            item.completeness_score = sum([
                bool(lead.gclid),
                bool(lead.campaign_id),
                bool(lead.ben_patient_id),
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
        raise HTTPException(status_code=500, detail=f"Error fetching leads: {str(e)}")


@router.get("/leads/deleted", response_model=LeadsListResponse)
async def get_deleted_leads(
    request: Request,
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(50, ge=1, le=100, description="Items per page"),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get list of soft-deleted leads (Feature 1.3).
    Admin endpoint to view deleted leads for potential restoration.
    """
    try:
        org_id = get_org_id_for_user(user, db)

        query = db.query(CRMEnhancement).filter(CRMEnhancement.is_deleted == True)

        if org_id:
            query = query.filter(CRMEnhancement.organization_id == org_id)

        query = query.order_by(CRMEnhancement.deleted_at.desc())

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
                  changes={"page": page, "results": total})

        return LeadsListResponse(
            leads=[LeadListItem.model_validate(lead) for lead in leads],
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages
        )

    except Exception as e:
        logger.error(f"Error fetching deleted leads: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error fetching deleted leads: {str(e)}")


@router.get("/leads/{lead_id}", response_model=LeadDetail)
async def get_lead_by_id(
    request: Request,
    lead_id: int = Path(..., description="Lead database ID"),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get detailed information for a specific lead.

    Handles legacy column mapping (name -> contact_name, phone -> contact_phone)
    and enriches from power_dialer_leads if needed.
    """
    try:
        org_id = get_org_id_for_user(user, db)

        query = db.query(CRMEnhancement).filter(CRMEnhancement.id == lead_id)
        if org_id:
            query = query.filter(CRMEnhancement.organization_id == org_id)
        lead = query.first()

        if not lead:
            raise HTTPException(status_code=404, detail="Lead not found")

        # HIPAA audit: log PHI access
        log_audit(db, org_id, user.id if hasattr(user, 'id') else None,
                  ACTION_VIEW, "lead", resource_id=str(lead_id),
                  ip_address=get_client_ip(request))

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
                power_dialer_lead = db.query(PowerDialerLead).filter(
                    PowerDialerLead.meta_lead_id == lead.facebook_lead_id
                ).first()

            # If no match, try by phone number
            phone_to_check = lead_data.get('contact_phone') or (lead.phone if hasattr(lead, 'phone') else None)
            if not power_dialer_lead and phone_to_check:
                clean_phone = ''.join(filter(str.isdigit, phone_to_check or ''))
                if len(clean_phone) >= 10:
                    power_dialer_lead = db.query(PowerDialerLead).filter(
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
        has_sf_lead_match = bool(lead.ben_patient_id)
        has_contact_info = bool(
            lead.contact_name or lead.contact_phone or lead.contact_email
            or (hasattr(lead, 'name') and lead.name)
            or (hasattr(lead, 'phone') and lead.phone)
        )
        has_call_data = False
        if lead.gclid:
            has_call_data = db.query(
                db.query(CallLevelData).filter(
                    CallLevelData.gclid == lead.gclid,
                    CallLevelData.organization_id == org_id
                ).exists()
            ).scalar()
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
        raise HTTPException(status_code=500, detail=f"Error fetching lead: {str(e)}")


@router.post("/leads", response_model=LeadDetail)
async def create_lead(
    lead_data: LeadCreateRequest,
    request: Request,
    db: Session = Depends(get_db),
    app_db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Create a new lead manually (Feature 1.1).
    This allows users to add leads that weren't captured through Google Ads.
    """
    try:
        org_id = get_org_id_for_user(user, db)

        # Generate a unique lead_id for manual entries
        lead_id = f"MANUAL-{uuid.uuid4().hex[:12].upper()}"

        # Create the new lead
        from app.core.pii_encryption import compute_pii_hash
        new_lead = CRMEnhancement(
            organization_id=org_id,
            lead_id=lead_id,
            lead_source=lead_data.lead_source,
            campaign_id=lead_data.campaign_id,
            campaign_name=lead_data.campaign_name,
            status=lead_data.status or "new",
            contact_name=lead_data.contact_name,
            contact_phone=lead_data.contact_phone,
            contact_email=lead_data.contact_email,
            contact_address=lead_data.contact_address,
            contact_city=lead_data.contact_city,
            contact_state=lead_data.contact_state,
            contact_zip=lead_data.contact_zip,
            # PII hash columns for search
            contact_phone_hash=compute_pii_hash(lead_data.contact_phone, "phone") if lead_data.contact_phone else None,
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
            facility_id=lead_data.facility_id,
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
        )

        db.add(new_lead)
        log_audit(db, org_id, user.id if user else None, ACTION_CREATE, "CRMEnhancement",
                  resource_id=lead_id, ip_address=get_client_ip(request))
        db.commit()
        db.refresh(new_lead)

        logger.info(f"Created manual lead {new_lead.id} by user {user.id if user else 'API'}")

        return LeadDetail.model_validate(new_lead)

    except Exception as e:
        logger.error(f"Error creating lead: {str(e)}")
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error creating lead: {str(e)}")


@router.post("/leads/bulk-update", response_model=BulkUpdateResponse)
async def bulk_update_leads(
    bulk_data: BulkUpdateRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Bulk update multiple leads at once (Feature 1.2).
    Maximum 100 leads per request.
    """
    try:
        org_id = get_org_id_for_user(user, db)

        if len(bulk_data.lead_ids) > 100:
            raise HTTPException(status_code=400, detail="Maximum 100 leads per bulk update")

        if len(bulk_data.lead_ids) == 0:
            raise HTTPException(status_code=400, detail="No lead IDs provided")

        updated_count = 0
        failed_ids = []
        errors = []

        # Process each lead
        for lead_id in bulk_data.lead_ids:
            try:
                lead_query = db.query(CRMEnhancement).filter(
                    CRMEnhancement.id == lead_id,
                    or_(CRMEnhancement.is_deleted == False, CRMEnhancement.is_deleted.is_(None))
                )
                if org_id:
                    lead_query = lead_query.filter(CRMEnhancement.organization_id == org_id)
                lead = lead_query.first()

                if not lead:
                    failed_ids.append(lead_id)
                    errors.append(f"Lead {lead_id} not found or deleted")
                    continue

                # Apply updates (with auto-logging for status/assignment changes)
                updates = bulk_data.updates
                import uuid as _uuid
                if "status" in updates and updates["status"] is not None and updates["status"] != lead.status:
                    db.add(CRMLeadNote(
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

        log_audit(db, org_id, user.id if user else None, ACTION_UPDATE, "CRMEnhancement_bulk",
                  ip_address=get_client_ip(request),
                  changes={"lead_ids": bulk_data.lead_ids, "updates": bulk_data.updates,
                           "updated_count": updated_count, "failed_count": len(failed_ids)})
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
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Bulk soft delete multiple leads (Feature 1.3).
    Maximum 100 leads per request.
    Must be defined before /leads/{lead_id} to avoid route conflict.
    """
    try:
        org_id = get_org_id_for_user(user, db)

        if len(bulk_data.lead_ids) > 100:
            raise HTTPException(status_code=400, detail="Maximum 100 leads per bulk delete")

        updated_count = 0
        failed_ids = []
        errors = []

        for lead_id in bulk_data.lead_ids:
            try:
                lead_query = db.query(CRMEnhancement).filter(
                    CRMEnhancement.id == lead_id,
                    or_(CRMEnhancement.is_deleted == False, CRMEnhancement.is_deleted.is_(None))
                )
                if org_id:
                    lead_query = lead_query.filter(CRMEnhancement.organization_id == org_id)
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

        log_audit(db, org_id, user.id if user else None, ACTION_DELETE, "CRMEnhancement_bulk",
                  ip_address=get_client_ip(request),
                  changes={"lead_ids": bulk_data.lead_ids, "deleted_count": updated_count,
                           "failed_count": len(failed_ids)})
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
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Soft delete a lead (Feature 1.3).
    The lead is marked as deleted but not permanently removed.
    """
    try:
        org_id = get_org_id_for_user(user, db)

        query = db.query(CRMEnhancement).filter(CRMEnhancement.id == lead_id)
        if org_id:
            query = query.filter(CRMEnhancement.organization_id == org_id)
        lead = query.first()

        if not lead:
            raise HTTPException(status_code=404, detail="Lead not found")

        if lead.is_deleted:
            raise HTTPException(status_code=400, detail="Lead is already deleted")

        lead.is_deleted = True
        lead.deleted_at = datetime.now()
        lead.deleted_by_user_id = user.id if user else None
        lead.updated_at = datetime.now()

        log_audit(db, org_id, user.id if user else None, ACTION_DELETE, "CRMEnhancement",
                  resource_id=str(lead_id), ip_address=get_client_ip(request))
        db.commit()

        logger.info(f"Soft deleted lead {lead_id} by user {user.id if user else 'API'}")

        return {"message": "Lead deleted successfully", "lead_id": lead_id}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting lead {lead_id}: {str(e)}")
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error deleting lead: {str(e)}")


@router.post("/leads/{lead_id}/restore", response_model=LeadDetail)
async def restore_lead(
    request: Request,
    lead_id: int = Path(..., description="Lead database ID"),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Restore a soft-deleted lead (Feature 1.3).
    """
    try:
        org_id = get_org_id_for_user(user, db)

        query = db.query(CRMEnhancement).filter(CRMEnhancement.id == lead_id)
        if org_id:
            query = query.filter(CRMEnhancement.organization_id == org_id)
        lead = query.first()

        if not lead:
            raise HTTPException(status_code=404, detail="Lead not found")

        if not lead.is_deleted:
            raise HTTPException(status_code=400, detail="Lead is not deleted")

        lead.is_deleted = False
        lead.deleted_at = None
        lead.deleted_by_user_id = None
        lead.updated_at = datetime.now()

        log_audit(db, org_id, user.id if user else None, ACTION_UPDATE, "CRMEnhancement",
                  resource_id=str(lead_id), ip_address=get_client_ip(request),
                  changes={"action": "restore", "is_deleted": {"old": True, "new": False}})
        db.commit()
        db.refresh(lead)

        logger.info(f"Restored lead {lead_id} by user {user.id if user else 'API'}")

        return LeadDetail.model_validate(lead)

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error restoring lead {lead_id}: {str(e)}")
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error restoring lead: {str(e)}")


def _create_system_notes(db: Session, lead, update_data, user):
    """Auto-create system notes for significant field changes."""
    import uuid as _uuid
    notes_to_add = []
    user_id = user.id if user else None

    # Status change
    if update_data.status is not None and update_data.status != lead.status:
        notes_to_add.append(CRMLeadNote(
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
        notes_to_add.append(CRMLeadNote(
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
        notes_to_add.append(CRMLeadNote(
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
        notes_to_add.append(CRMLeadNote(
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
        notes_to_add.append(CRMLeadNote(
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
        notes_to_add.append(CRMLeadNote(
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
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Update lead status and related fields.
    Supports all editable fields including contact info, assignment, and custom fields.
    """
    try:
        org_id = get_org_id_for_user(user, db)

        query = db.query(CRMEnhancement).filter(CRMEnhancement.id == lead_id)
        if org_id:
            query = query.filter(CRMEnhancement.organization_id == org_id)
        lead = query.first()

        if not lead:
            raise HTTPException(status_code=404, detail="Lead not found")

        # Check if lead is soft-deleted
        if lead.is_deleted:
            raise HTTPException(status_code=400, detail="Cannot update a deleted lead")

        # Auto-log significant changes BEFORE applying updates (captures old values)
        _create_system_notes(db, lead, update_data, user)

        # Update original fields if provided
        if update_data.status is not None:
            lead.status = update_data.status
        if update_data.vob_verified is not None:
            lead.vob_verified = update_data.vob_verified
        if update_data.admitted is not None:
            lead.admitted = update_data.admitted
        if update_data.vob_status is not None:
            lead.vob_status = update_data.vob_status
        if update_data.rate is not None:
            lead.rate = update_data.rate
        if update_data.notes is not None:
            lead.notes = update_data.notes

        # Update contact information (Feature 1.7) — recompute hashes on PII change
        from app.core.pii_encryption import compute_pii_hash
        if update_data.contact_name is not None:
            lead.contact_name = update_data.contact_name
            lead.contact_name_hash = compute_pii_hash(update_data.contact_name, "name")
        if update_data.contact_phone is not None:
            lead.contact_phone = update_data.contact_phone
            lead.contact_phone_hash = compute_pii_hash(update_data.contact_phone, "phone")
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
            existing_custom = lead.custom_fields or {}
            existing_custom.update(update_data.custom_fields)
            lead.custom_fields = existing_custom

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

        # Update timestamp
        lead.updated_at = datetime.now()

        log_audit(db, org_id, user.id if user else None, ACTION_UPDATE, "CRMEnhancement",
                  resource_id=str(lead_id), ip_address=get_client_ip(request))
        db.commit()
        db.refresh(lead)

        return LeadDetail.model_validate(lead)

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error updating lead {lead_id}: {str(e)}")
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error updating lead: {str(e)}")


@router.get("/leads/{lead_id}/calls", response_model=List[CallDetail])
async def get_lead_calls(
    request: Request,
    lead_id: int = Path(..., description="Lead database ID"),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key)
):
    """
    Get all calls associated with a lead (matched by GCLID)
    Returns full call details including transcript, keyword, and landing page
    """
    try:
        org_id = get_org_id_for_user(user, db)

        # First get the lead to find its GCLID
        query = db.query(CRMEnhancement).filter(CRMEnhancement.id == lead_id)
        if org_id:
            query = query.filter(CRMEnhancement.organization_id == org_id)
        lead = query.first()

        if not lead:
            raise HTTPException(status_code=404, detail="Lead not found")

        # HIPAA audit: log call record access
        log_audit(db, org_id, user.id if hasattr(user, 'id') else None,
                  ACTION_VIEW, "call_records", resource_id=str(lead_id),
                  ip_address=get_client_ip(request))

        if not lead.gclid:
            return []

        # Find all calls with matching GCLID
        calls = db.query(CallLevelData).filter(
            CallLevelData.gclid == lead.gclid
        ).order_by(CallLevelData.call_datetime.desc()).all()

        return [CallDetail.model_validate(call) for call in calls]

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching calls for lead {lead_id}: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Error fetching calls: {str(e)}")
