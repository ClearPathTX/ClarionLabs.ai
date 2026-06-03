"""CRM Contacts API — Nurture Prospects (Salesforce-parity Contacts).

Distinct from leads (`crm_enhancement`): contacts are long-lived people the team
maintains a relationship with — referral sources, alumni, families, past inquiries
not yet ready to admit. Engaged via activity tracking (last_activity_at /
next_activity_at) instead of pipeline stages.

Endpoints:
- GET    /crm/contacts                          list with activity filters
- POST   /crm/contacts                          create one
- GET    /crm/contacts/{id}                     detail
- PATCH  /crm/contacts/{id}                     update
- DELETE /crm/contacts/{id}                     soft delete
- POST   /crm/contacts/{id}/restore             restore soft-deleted
- POST   /crm/contacts/{id}/convert-to-lead     promote to active lead
- POST   /crm/contacts/import                   bulk CSV import
- POST   /crm/contacts/bulk/assign-label        add tag to many
- POST   /crm/contacts/bulk/send-email          stub — bulk email
- GET    /crm/contacts/stats                    activity widget counters
- GET    /crm/accounts                          list parent accounts
- POST   /crm/accounts                          create account
"""

import csv
import io
import uuid
from datetime import datetime, timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Path, Request, UploadFile, File
from loguru import logger
from pydantic import BaseModel, Field, EmailStr, field_validator

from app.routes.crm._field_validators import (
    validate_phone as _v_phone,
    validate_email_with_tld as _v_email,
    validate_zip as _v_zip,
    validate_state as _v_state,
)
from sqlalchemy import desc, func, or_, and_
from sqlalchemy.orm import Session

from .helpers import (
    get_user_or_api_key,
    get_org_id_for_user,
    get_contact_or_403,
    get_optional_facility_context,
    resolve_write_facility_id,
    require_org_for_writer,
)
from app.core.facility_context import FacilityContext
from app.db.session import get_db
from app.models.crm_models import CRMContact, CRMAccount, CRMLead
from app.models.sqlalchemy_models import User
from app.core.pii_encryption import compute_pii_hash, compute_crm_phone_hash
from app.services.audit_service import (
    log_audit, get_client_ip,
    ACTION_CREATE, ACTION_UPDATE, ACTION_DELETE, ACTION_EXPORT,
)


router = APIRouter(tags=["CRM - Contacts"])


# =============================================================================
# SCHEMAS
# =============================================================================


NURTURE_STAGES = ('cold', 'warm', 'engaged', 're_engagement', 'do_not_contact')
NURTURE_STAGE_PATTERN = '^(cold|warm|engaged|re_engagement|do_not_contact)$'


class ContactBase(BaseModel):
    salutation: Optional[str] = None
    first_name: Optional[str] = None
    middle_name: Optional[str] = None
    last_name: str
    suffix: Optional[str] = None
    title: Optional[str] = None
    department: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    mobile: Optional[str] = None
    fax: Optional[str] = None
    gclid: Optional[str] = None
    account_id: Optional[str] = None
    reports_to_contact_id: Optional[str] = None
    mailing_street: Optional[str] = None
    mailing_city: Optional[str] = None
    mailing_state: Optional[str] = None
    mailing_zip: Optional[str] = None
    mailing_country: Optional[str] = None
    nurture_stage: Optional[str] = Field(default='cold', pattern=NURTURE_STAGE_PATTERN)
    source: Optional[str] = None
    tags: Optional[List[str]] = None
    description: Optional[str] = None
    next_activity_at: Optional[datetime] = None
    owner_user_id: Optional[int] = None

    # Bundle 5 — server-side mirror of the Zod contactFormSchema in
    # Front_End_UI/clearpath-ui/src/pages/Contacts.tsx. Catches malformed
    # values from clients that bypass the Zod gate (other CRM imports,
    # direct API consumers, etc.). Inherited by ContactCreate.
    _validate_phone_fields = field_validator(
        "phone", "mobile", check_fields=False, mode="after",
    )(lambda cls, v: _v_phone(v))
    _validate_email_field = field_validator(
        "email", check_fields=False, mode="after",
    )(lambda cls, v: _v_email(v))
    _validate_zip_field = field_validator(
        "mailing_zip", check_fields=False, mode="after",
    )(lambda cls, v: _v_zip(v))
    _validate_state_field = field_validator(
        "mailing_state", check_fields=False, mode="after",
    )(lambda cls, v: _v_state(v))


class ContactCreate(ContactBase):
    pass


class ContactUpdate(BaseModel):
    salutation: Optional[str] = None
    first_name: Optional[str] = None
    middle_name: Optional[str] = None
    last_name: Optional[str] = None
    suffix: Optional[str] = None
    title: Optional[str] = None
    department: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    mobile: Optional[str] = None
    fax: Optional[str] = None
    gclid: Optional[str] = None
    account_id: Optional[str] = None
    reports_to_contact_id: Optional[str] = None
    mailing_street: Optional[str] = None
    mailing_city: Optional[str] = None
    mailing_state: Optional[str] = None
    mailing_zip: Optional[str] = None
    mailing_country: Optional[str] = None
    nurture_stage: Optional[str] = Field(None, pattern=NURTURE_STAGE_PATTERN)
    source: Optional[str] = None
    tags: Optional[List[str]] = None
    description: Optional[str] = None
    next_activity_at: Optional[datetime] = None
    owner_user_id: Optional[int] = None

    # Bundle 5 — duplicate of the ContactBase validators above; can't
    # inherit because ContactUpdate is its own BaseModel (every field
    # optional so PATCH semantics work). Same validators, same contract.
    _validate_phone_fields = field_validator(
        "phone", "mobile", check_fields=False, mode="after",
    )(lambda cls, v: _v_phone(v))
    _validate_email_field = field_validator(
        "email", check_fields=False, mode="after",
    )(lambda cls, v: _v_email(v))
    _validate_zip_field = field_validator(
        "mailing_zip", check_fields=False, mode="after",
    )(lambda cls, v: _v_zip(v))
    _validate_state_field = field_validator(
        "mailing_state", check_fields=False, mode="after",
    )(lambda cls, v: _v_state(v))


class ContactResponse(BaseModel):
    id: str
    organization_id: str
    account_id: Optional[str] = None
    account_name: Optional[str] = None
    salutation: Optional[str] = None
    first_name: Optional[str] = None
    middle_name: Optional[str] = None
    last_name: str
    suffix: Optional[str] = None
    full_name: str
    title: Optional[str] = None
    department: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    mobile: Optional[str] = None
    fax: Optional[str] = None
    gclid: Optional[str] = None
    reports_to_contact_id: Optional[str] = None
    mailing_street: Optional[str] = None
    mailing_city: Optional[str] = None
    mailing_state: Optional[str] = None
    mailing_zip: Optional[str] = None
    mailing_country: Optional[str] = None
    nurture_stage: str
    source: Optional[str] = None
    tags: Optional[List[str]] = None
    description: Optional[str] = None
    last_activity_at: Optional[datetime] = None
    next_activity_at: Optional[datetime] = None
    activity_count: int
    converted_to_lead_id: Optional[int] = None
    converted_at: Optional[datetime] = None
    owner_user_id: Optional[int] = None
    is_deleted: bool
    created_at: datetime
    updated_at: Optional[datetime] = None


class ContactListItem(BaseModel):
    id: str
    full_name: str
    email: Optional[str] = None
    phone: Optional[str] = None
    mobile: Optional[str] = None
    title: Optional[str] = None
    account_id: Optional[str] = None
    account_name: Optional[str] = None
    nurture_stage: str
    source: Optional[str] = None
    tags: Optional[List[str]] = None
    last_activity_at: Optional[datetime] = None
    next_activity_at: Optional[datetime] = None
    activity_count: int
    owner_user_id: Optional[int] = None
    converted_to_lead_id: Optional[int] = None
    created_at: datetime


class ContactsListResponse(BaseModel):
    contacts: List[ContactListItem]
    total: int
    page: int
    page_size: int
    total_pages: int


class ContactStatsResponse(BaseModel):
    """Powers the activity widgets on the Contacts list page (screenshot 3)."""
    total: int
    no_activity: int
    idle: int            # last_activity > 30 days ago
    no_upcoming: int     # next_activity_at IS NULL
    overdue: int         # next_activity_at < now()
    due_today: int
    upcoming: int        # next_activity_at within next 7 days


class ConvertToLeadRequest(BaseModel):
    lead_source: Optional[str] = "nurture_conversion"
    notes: Optional[str] = None


class ConvertToLeadResponse(BaseModel):
    lead_id: int
    contact_id: str
    converted_at: datetime


class BulkLabelRequest(BaseModel):
    contact_ids: List[str]
    tag: str = Field(..., min_length=1, max_length=64)


class BulkLabelResponse(BaseModel):
    updated_count: int


class BulkEmailRequest(BaseModel):
    contact_ids: List[str]
    subject: str
    body: str


class BulkEmailResponse(BaseModel):
    sent_count: int
    failed_count: int
    skipped_no_email: int


class ImportSummary(BaseModel):
    created: int
    updated: int = 0
    skipped_duplicates: int
    errors: List[str]


class AccountCreate(BaseModel):
    name: str
    account_type: Optional[str] = None
    industry: Optional[str] = None
    website: Optional[str] = None
    phone: Optional[str] = None
    billing_address: Optional[str] = None
    billing_city: Optional[str] = None
    billing_state: Optional[str] = None
    billing_zip: Optional[str] = None
    description: Optional[str] = None


class AccountResponse(BaseModel):
    id: str
    name: str
    account_type: Optional[str] = None
    industry: Optional[str] = None
    website: Optional[str] = None
    phone: Optional[str] = None
    billing_address: Optional[str] = None
    billing_city: Optional[str] = None
    billing_state: Optional[str] = None
    billing_zip: Optional[str] = None
    description: Optional[str] = None
    contact_count: int = 0
    created_at: datetime


# =============================================================================
# HELPERS
# =============================================================================


def _full_name(c: CRMContact) -> str:
    parts = [p for p in (c.salutation, c.first_name, c.middle_name, c.last_name, c.suffix) if p]
    return ' '.join(parts) if parts else (c.last_name or '')


def _to_response(c: CRMContact, account_name: Optional[str] = None) -> ContactResponse:
    return ContactResponse(
        id=c.id,
        organization_id=c.organization_id,
        account_id=c.account_id,
        account_name=account_name,
        salutation=c.salutation,
        first_name=c.first_name,
        middle_name=c.middle_name,
        last_name=c.last_name,
        suffix=c.suffix,
        full_name=_full_name(c),
        title=c.title,
        department=c.department,
        email=c.email,
        phone=c.phone,
        mobile=c.mobile,
        fax=c.fax,
        gclid=c.gclid,
        reports_to_contact_id=c.reports_to_contact_id,
        mailing_street=c.mailing_street,
        mailing_city=c.mailing_city,
        mailing_state=c.mailing_state,
        mailing_zip=c.mailing_zip,
        mailing_country=c.mailing_country,
        nurture_stage=c.nurture_stage,
        source=c.source,
        tags=list(c.tags) if c.tags else [],
        description=c.description,
        last_activity_at=c.last_activity_at,
        next_activity_at=c.next_activity_at,
        activity_count=c.activity_count or 0,
        converted_to_lead_id=c.converted_to_lead_id,
        converted_at=c.converted_at,
        owner_user_id=c.owner_user_id,
        is_deleted=bool(c.is_deleted),
        created_at=c.created_at,
        updated_at=c.updated_at,
    )


def _to_list_item(c: CRMContact, account_name: Optional[str] = None) -> ContactListItem:
    return ContactListItem(
        id=c.id,
        full_name=_full_name(c),
        email=c.email,
        phone=c.phone,
        mobile=c.mobile,
        title=c.title,
        account_id=c.account_id,
        account_name=account_name,
        nurture_stage=c.nurture_stage,
        source=c.source,
        tags=list(c.tags) if c.tags else [],
        last_activity_at=c.last_activity_at,
        next_activity_at=c.next_activity_at,
        activity_count=c.activity_count or 0,
        owner_user_id=c.owner_user_id,
        converted_to_lead_id=c.converted_to_lead_id,
        created_at=c.created_at,
    )


def _apply_activity_filter(query, activity_filter: Optional[str]):
    """Apply the screenshot-3 widget filter to a query."""
    now = datetime.utcnow()
    if activity_filter == 'no_activity':
        return query.filter(CRMContact.last_activity_at.is_(None))
    if activity_filter == 'idle':
        return query.filter(CRMContact.last_activity_at < now - timedelta(days=30))
    if activity_filter == 'no_upcoming':
        return query.filter(CRMContact.next_activity_at.is_(None))
    if activity_filter == 'overdue':
        return query.filter(CRMContact.next_activity_at < now)
    if activity_filter == 'due_today':
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        return query.filter(
            CRMContact.next_activity_at >= start,
            CRMContact.next_activity_at < start + timedelta(days=1),
        )
    if activity_filter == 'upcoming':
        return query.filter(
            CRMContact.next_activity_at >= now,
            CRMContact.next_activity_at < now + timedelta(days=7),
        )
    return query


# =============================================================================
# CONTACT ENDPOINTS
# =============================================================================


@router.get("/contacts/stats", response_model=ContactStatsResponse)
async def get_contact_stats(
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Activity widget counters — drives the screenshot-3 filter chips."""
    org_id = get_org_id_for_user(user, app_db)
    now = datetime.utcnow()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    base = db.query(CRMContact).filter(
        or_(CRMContact.is_deleted == False, CRMContact.is_deleted.is_(None))
    )
    if org_id:
        base = base.filter(CRMContact.organization_id == org_id)

    total = base.count()
    no_activity = base.filter(CRMContact.last_activity_at.is_(None)).count()
    idle = base.filter(CRMContact.last_activity_at < now - timedelta(days=30)).count()
    no_upcoming = base.filter(CRMContact.next_activity_at.is_(None)).count()
    overdue = base.filter(CRMContact.next_activity_at < now).count()
    due_today = base.filter(
        CRMContact.next_activity_at >= today_start,
        CRMContact.next_activity_at < today_start + timedelta(days=1),
    ).count()
    upcoming = base.filter(
        CRMContact.next_activity_at >= now,
        CRMContact.next_activity_at < now + timedelta(days=7),
    ).count()

    return ContactStatsResponse(
        total=total,
        no_activity=no_activity,
        idle=idle,
        no_upcoming=no_upcoming,
        overdue=overdue,
        due_today=due_today,
        upcoming=upcoming,
    )


@router.get("/contacts", response_model=ContactsListResponse)
async def list_contacts(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    search: Optional[str] = Query(None),
    nurture_stage: Optional[str] = Query(None, pattern=NURTURE_STAGE_PATTERN),
    source: Optional[str] = Query(None),
    activity_filter: Optional[str] = Query(
        None, pattern='^(no_activity|idle|no_upcoming|overdue|due_today|upcoming)$'
    ),
    owner_user_id: Optional[int] = Query(None),
    account_id: Optional[str] = Query(None),
    tag: Optional[str] = Query(None),
    date_from: Optional[datetime] = Query(None, description='Filter contacts created on/after this date'),
    date_to: Optional[datetime] = Query(None, description='Filter contacts created before this date'),
    include_deleted: bool = Query(False),
    sort_by: str = Query('created_at', pattern='^(created_at|last_name|last_activity_at|next_activity_at)$'),
    sort_order: str = Query('desc', pattern='^(asc|desc)$'),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Paginated contacts list with activity filtering (matches screenshot 3)."""
    org_id = get_org_id_for_user(user, app_db)

    query = db.query(CRMContact)
    if not include_deleted:
        query = query.filter(or_(CRMContact.is_deleted == False, CRMContact.is_deleted.is_(None)))
    if org_id:
        query = query.filter(CRMContact.organization_id == org_id)
    if nurture_stage:
        query = query.filter(CRMContact.nurture_stage == nurture_stage)
    if source:
        query = query.filter(CRMContact.source == source)
    if owner_user_id is not None:
        query = query.filter(CRMContact.owner_user_id == owner_user_id)
    if account_id:
        query = query.filter(CRMContact.account_id == account_id)
    if date_from:
        query = query.filter(CRMContact.created_at >= date_from)
    if date_to:
        query = query.filter(CRMContact.created_at < date_to)
    if tag:
        # JSON contains — works for both PG JSONB and SQLite JSON via LIKE fallback
        query = query.filter(func.cast(CRMContact.tags, sa_text_type()).like(f'%"{tag}"%'))
    if search:
        like = f"%{search}%"
        conditions = [
            CRMContact.last_name.ilike(like),
            CRMContact.first_name.ilike(like),
            CRMContact.email.ilike(like),
            CRMContact.title.ilike(like),
        ]
        # Hash-based exact match for PII. compute_crm_phone_hash returns None
        # unless `search` has exactly 10 digits, so partial-digit searches
        # don't add a phone filter (would never match a strict hash anyway).
        phone_hash = compute_crm_phone_hash(search)
        email_hash = compute_pii_hash(search, "email")
        if phone_hash:
            conditions.append(CRMContact.phone_hash == phone_hash)
        if email_hash:
            conditions.append(CRMContact.email_hash == email_hash)
        query = query.filter(or_(*conditions))

    query = _apply_activity_filter(query, activity_filter)

    sort_col = getattr(CRMContact, sort_by)
    query = query.order_by(desc(sort_col) if sort_order == 'desc' else sort_col.asc())

    total = query.count()
    contacts = query.offset((page - 1) * page_size).limit(page_size).all()

    # Eager-load account names in one query
    account_ids = {c.account_id for c in contacts if c.account_id}
    account_names: dict = {}
    if account_ids:
        rows = db.query(CRMAccount.id, CRMAccount.name).filter(CRMAccount.id.in_(account_ids)).all()
        account_names = {r[0]: r[1] for r in rows}

    items = [_to_list_item(c, account_names.get(c.account_id)) for c in contacts]
    total_pages = (total + page_size - 1) // page_size if total else 0
    return ContactsListResponse(
        contacts=items, total=total, page=page, page_size=page_size, total_pages=total_pages
    )


@router.post("/contacts", response_model=ContactResponse, status_code=201)
async def create_contact(
    request: Request,
    data: ContactCreate,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Create one nurture contact."""
    org_id = get_org_id_for_user(user, app_db)
    require_org_for_writer(user, org_id)

    if data.account_id:
        account = db.query(CRMAccount).filter(
            CRMAccount.id == data.account_id, CRMAccount.organization_id == org_id
        ).first()
        if not account:
            raise HTTPException(status_code=400, detail="Account not found in this organization")

    contact = CRMContact(
        id=str(uuid.uuid4()),
        organization_id=org_id,
        account_id=data.account_id,
        salutation=data.salutation,
        first_name=data.first_name,
        middle_name=data.middle_name,
        last_name=data.last_name,
        suffix=data.suffix,
        title=data.title,
        department=data.department,
        email=data.email,
        phone=data.phone,
        mobile=data.mobile,
        fax=data.fax,
        gclid=data.gclid,
        reports_to_contact_id=data.reports_to_contact_id,
        mailing_street=data.mailing_street,
        mailing_city=data.mailing_city,
        mailing_state=data.mailing_state,
        mailing_zip=data.mailing_zip,
        mailing_country=data.mailing_country,
        nurture_stage=data.nurture_stage or 'cold',
        source=data.source or 'manual',
        tags=data.tags or [],
        description=data.description,
        next_activity_at=data.next_activity_at,
        owner_user_id=data.owner_user_id or (user.id if user else None),
        created_by_user_id=user.id if user else None,
        email_hash=compute_pii_hash(data.email, "email") if data.email else None,
        phone_hash=compute_crm_phone_hash(data.phone),
    )
    db.add(contact)
    db.commit()
    db.refresh(contact)

    log_audit(
        db, org_id, user.id if user else None, ACTION_CREATE, "crm_contact",
        resource_id=contact.id, ip_address=get_client_ip(request),
    )
    return _to_response(contact)


@router.get("/contacts/{contact_id}", response_model=ContactResponse)
async def get_contact(
    contact_id: str = Path(...),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Get one contact by ID."""
    org_id = get_org_id_for_user(user, app_db)
    contact = get_contact_or_403(contact_id, org_id, db)
    account_name = None
    if contact.account_id:
        acc = db.query(CRMAccount).filter(CRMAccount.id == contact.account_id).first()
        account_name = acc.name if acc else None
    return _to_response(contact, account_name)


@router.patch("/contacts/{contact_id}", response_model=ContactResponse)
async def update_contact(
    request: Request,
    contact_id: str = Path(...),
    data: ContactUpdate = ...,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Patch a contact — updates only fields provided."""
    org_id = get_org_id_for_user(user, app_db)
    require_org_for_writer(user, org_id)
    contact = get_contact_or_403(contact_id, org_id, db)

    payload = data.model_dump(exclude_unset=True)

    if 'email' in payload:
        contact.email_hash = compute_pii_hash(payload['email'], "email") if payload['email'] else None
    if 'phone' in payload:
        contact.phone_hash = compute_crm_phone_hash(payload['phone'])

    for key, value in payload.items():
        setattr(contact, key, value)

    db.commit()
    db.refresh(contact)

    log_audit(
        db, org_id, user.id if user else None, ACTION_UPDATE, "crm_contact",
        resource_id=contact.id, ip_address=get_client_ip(request),
    )
    return _to_response(contact)


@router.delete("/contacts/{contact_id}", status_code=204)
async def delete_contact(
    request: Request,
    contact_id: str = Path(...),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Soft delete — flips is_deleted, keeps row for restore."""
    org_id = get_org_id_for_user(user, app_db)
    require_org_for_writer(user, org_id)
    contact = get_contact_or_403(contact_id, org_id, db, exclude_deleted=False)
    if contact.is_deleted:
        return
    contact.is_deleted = True
    contact.deleted_at = datetime.utcnow()
    contact.deleted_by_user_id = user.id if user else None
    db.commit()
    log_audit(
        db, org_id, user.id if user else None, ACTION_DELETE, "crm_contact",
        resource_id=contact.id, ip_address=get_client_ip(request),
    )


@router.post("/contacts/{contact_id}/restore", response_model=ContactResponse)
async def restore_contact(
    request: Request,
    contact_id: str = Path(...),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Restore a soft-deleted contact."""
    org_id = get_org_id_for_user(user, app_db)
    require_org_for_writer(user, org_id)
    contact = get_contact_or_403(contact_id, org_id, db, exclude_deleted=False)
    contact.is_deleted = False
    contact.deleted_at = None
    contact.deleted_by_user_id = None
    db.commit()
    db.refresh(contact)
    log_audit(
        db, org_id, user.id if user else None, ACTION_UPDATE, "crm_contact",
        resource_id=contact.id, ip_address=get_client_ip(request),
    )
    return _to_response(contact)


@router.post("/contacts/{contact_id}/convert-to-lead", response_model=ConvertToLeadResponse)
async def convert_to_lead(
    request: Request,
    contact_id: str = Path(...),
    data: ConvertToLeadRequest = ConvertToLeadRequest(),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """Promote a nurture contact into the active lead pipeline.

    Creates a new CRMLead row, copies fields, and links back via
    contact.converted_to_lead_id. Salesforce-style: the contact remains so the
    historical relationship is preserved.
    """
    org_id = get_org_id_for_user(user, app_db)
    require_org_for_writer(user, org_id)
    contact = get_contact_or_403(contact_id, org_id, db)
    if contact.converted_to_lead_id:
        raise HTTPException(status_code=409, detail="Contact already converted to a prospect")

    contact_name = _full_name(contact)
    # Resolve facility_id (Epic 12 Phase 3.7) — promoted leads belong to
    # the current facility scope.
    resolved_facility_id = resolve_write_facility_id(facility_ctx, None)
    lead = CRMLead(
        organization_id=contact.organization_id,
        facility_id=resolved_facility_id,
        lead_id=f"contact-{contact.id[:8]}",
        gclid=contact.gclid,
        status='new',  # 2026-06-01: unified intake default (reverted from 'open')
        lead_source=data.lead_source or 'nurture_conversion',
        lead_created_at=datetime.utcnow(),
        contact_name=contact_name,
        contact_phone=contact.phone or contact.mobile,
        contact_email=contact.email,
        contact_state=contact.mailing_state,
        contact_phone_hash=contact.phone_hash,
        contact_email_hash=contact.email_hash,
        is_manual_entry=True,
        created_by_user_id=user.id if user else None,
        notes=data.notes,
        assigned_to_user_id=contact.owner_user_id,
    )
    db.add(lead)
    db.flush()  # populate lead.id

    contact.converted_to_lead_id = lead.id
    contact.converted_at = datetime.utcnow()
    contact.last_activity_at = datetime.utcnow()
    contact.activity_count = (contact.activity_count or 0) + 1
    db.commit()

    log_audit(
        db, org_id, user.id if user else None, ACTION_CREATE, "crm_lead",
        resource_id=str(lead.id), ip_address=get_client_ip(request),
    )
    logger.info(f"Converted contact {contact.id} → lead {lead.id}")
    return ConvertToLeadResponse(
        lead_id=lead.id, contact_id=contact.id, converted_at=contact.converted_at
    )


# =============================================================================
# BULK OPERATIONS
# =============================================================================


@router.post("/contacts/bulk/assign-label", response_model=BulkLabelResponse)
async def bulk_assign_label(
    request: Request,
    data: BulkLabelRequest,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Add a tag to many contacts at once (matches "Assign Label" button)."""
    org_id = get_org_id_for_user(user, app_db)
    require_org_for_writer(user, org_id)
    if not data.contact_ids:
        return BulkLabelResponse(updated_count=0)

    query = db.query(CRMContact).filter(CRMContact.id.in_(data.contact_ids))
    if org_id:
        query = query.filter(CRMContact.organization_id == org_id)

    contacts = query.all()
    updated = 0
    for c in contacts:
        existing = list(c.tags) if c.tags else []
        if data.tag not in existing:
            existing.append(data.tag)
            c.tags = existing
            updated += 1
    db.commit()
    log_audit(
        db, org_id, user.id if user else None, ACTION_UPDATE, "crm_contact",
        resource_id=f"bulk:{len(contacts)}", ip_address=get_client_ip(request),
    )
    return BulkLabelResponse(updated_count=updated)


@router.post("/contacts/bulk/send-email", response_model=BulkEmailResponse)
async def bulk_send_email(
    request: Request,
    data: BulkEmailRequest,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Send a branded email blast to selected contacts via SES SMTP.

    Skips contacts without email or with nurture_stage='do_not_contact'.
    SMTP calls are dispatched in a thread pool so the async handler is not blocked.
    """
    import asyncio
    from app.services.email_service import email_service

    org_id = get_org_id_for_user(user, app_db)
    if not data.contact_ids:
        return BulkEmailResponse(sent_count=0, failed_count=0, skipped_no_email=0)

    query = db.query(CRMContact).filter(CRMContact.id.in_(data.contact_ids))
    if org_id:
        query = query.filter(CRMContact.organization_id == org_id)
    contacts = query.all()

    now = datetime.utcnow()
    skipped = 0
    send_list = []

    for c in contacts:
        if not c.email:
            skipped += 1
            continue
        if c.nurture_stage == 'do_not_contact':
            skipped += 1
            continue
        send_list.append(c)

    sent = failed = 0
    emails = [c.email for c in send_list]
    if emails:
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
            logger.warning(f"[bulk_send_email] {failed} failed: {result.get('failed_emails', [])}")

    for c in send_list:
        c.last_activity_at = now
        c.activity_count = (c.activity_count or 0) + 1
    db.commit()

    logger.info(
        f"[bulk_send_email] sent={sent} failed={failed} skipped={skipped} "
        f"subject={data.subject!r}"
    )
    log_audit(
        db, org_id, user.id if user else None, ACTION_UPDATE, "crm_contact",
        resource_id=f"bulk_email:{sent}", ip_address=get_client_ip(request),
        changes={"sent": sent, "failed": failed, "skipped": skipped},
    )
    return BulkEmailResponse(sent_count=sent, failed_count=failed, skipped_no_email=skipped)


# =============================================================================
# CSV IMPORT
# =============================================================================


@router.post("/contacts/import", response_model=ImportSummary)
async def import_contacts(
    request: Request,
    file: UploadFile = File(...),
    source: str = Query('import'),
    nurture_stage: str = Query('cold', pattern=NURTURE_STAGE_PATTERN),
    mode: str = Query('insert', pattern='^(insert|update|upsert)$'),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Bulk CSV import — matches the wizard in screenshot 4.

    Modes:
      - insert: only create new rows; skip duplicates (matched by email_hash or phone_hash)
      - update: only update existing rows; skip rows with no match
      - upsert: update existing, create new

    Expected headers (case-insensitive, * = required): last_name*, first_name,
    email, phone, mobile, title, department, account_name, mailing_city,
    mailing_state, mailing_zip, gclid, tags (semicolon-separated).
    """
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        raise HTTPException(status_code=400, detail="Organization context required")

    content = await file.read()
    try:
        text = content.decode('utf-8-sig')
    except UnicodeDecodeError:
        text = content.decode('latin-1')

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise HTTPException(status_code=400, detail="CSV file has no header row")

    headers = {h.lower().strip(): h for h in reader.fieldnames}
    if 'last_name' not in headers and 'last name' not in headers:
        raise HTTPException(status_code=400, detail="CSV must include a 'last_name' column")

    def _h(row: dict, *names: str) -> Optional[str]:
        for n in names:
            v = row.get(headers.get(n, n)) or row.get(headers.get(n.replace('_', ' '), n))
            if v and str(v).strip():
                return str(v).strip()
        return None

    # Pre-load existing accounts so we can match by name (org-scoped)
    account_lookup = {
        a.name.lower(): a.id
        for a in db.query(CRMAccount).filter(CRMAccount.organization_id == org_id).all()
    }

    created = 0
    updated = 0
    skipped = 0
    errors: List[str] = []

    for idx, row in enumerate(reader, start=2):  # row 1 is header
        try:
            last_name = _h(row, 'last_name', 'last name')
            if not last_name:
                errors.append(f"Row {idx}: missing last_name")
                continue

            email = _h(row, 'email')
            phone = _h(row, 'phone')
            email_hash = compute_pii_hash(email, "email") if email else None
            phone_hash = compute_crm_phone_hash(phone)

            # Look up existing match by hash
            existing = None
            if email_hash or phone_hash:
                dupe_q = db.query(CRMContact).filter(CRMContact.organization_id == org_id)
                if email_hash and phone_hash:
                    dupe_q = dupe_q.filter(
                        or_(CRMContact.email_hash == email_hash, CRMContact.phone_hash == phone_hash)
                    )
                elif email_hash:
                    dupe_q = dupe_q.filter(CRMContact.email_hash == email_hash)
                else:
                    dupe_q = dupe_q.filter(CRMContact.phone_hash == phone_hash)
                existing = dupe_q.first()

            account_id = None
            account_name = _h(row, 'account_name', 'account name')
            if account_name:
                key = account_name.lower()
                if key in account_lookup:
                    account_id = account_lookup[key]
                else:
                    new_acc = CRMAccount(
                        id=str(uuid.uuid4()),
                        organization_id=org_id,
                        name=account_name,
                        account_type='referral_source',
                        created_by_user_id=user.id if user else None,
                    )
                    db.add(new_acc)
                    db.flush()
                    account_lookup[key] = new_acc.id
                    account_id = new_acc.id

            tags_raw = _h(row, 'tags')
            tags_list = [t.strip() for t in tags_raw.split(';') if t.strip()] if tags_raw else []

            row_fields = dict(
                first_name=_h(row, 'first_name', 'first name'),
                middle_name=_h(row, 'middle_name', 'middle name'),
                last_name=last_name,
                title=_h(row, 'title'),
                department=_h(row, 'department'),
                email=email,
                phone=phone,
                mobile=_h(row, 'mobile'),
                gclid=_h(row, 'gclid'),
                mailing_city=_h(row, 'mailing_city', 'city'),
                mailing_state=_h(row, 'mailing_state', 'state'),
                mailing_zip=_h(row, 'mailing_zip', 'zip'),
                email_hash=email_hash,
                phone_hash=phone_hash,
            )

            if existing:
                if mode == 'insert':
                    skipped += 1
                    continue
                # update / upsert: patch non-null fields onto existing row
                for k, v in row_fields.items():
                    if v is not None:
                        setattr(existing, k, v)
                if account_id:
                    existing.account_id = account_id
                if tags_list:
                    merged = list(existing.tags) if existing.tags else []
                    for t in tags_list:
                        if t not in merged:
                            merged.append(t)
                    existing.tags = merged
                updated += 1
            else:
                if mode == 'update':
                    skipped += 1
                    continue
                contact = CRMContact(
                    id=str(uuid.uuid4()),
                    organization_id=org_id,
                    account_id=account_id,
                    nurture_stage=nurture_stage,
                    source=source,
                    tags=tags_list,
                    created_by_user_id=user.id if user else None,
                    owner_user_id=user.id if user else None,
                    **row_fields,
                )
                db.add(contact)
                created += 1
        except Exception as e:
            errors.append(f"Row {idx}: {e}")

    db.commit()

    log_audit(
        db, org_id, user.id if user else None, ACTION_EXPORT, "crm_contact_import",
        resource_id=f"created:{created}/updated:{updated}", ip_address=get_client_ip(request),
    )
    logger.info(
        f"Contact import [{mode}]: created={created} updated={updated} skipped={skipped} errors={len(errors)}"
    )
    return ImportSummary(
        created=created, updated=updated, skipped_duplicates=skipped, errors=errors[:50]
    )


# =============================================================================
# ACCOUNTS
# =============================================================================


@router.get("/accounts", response_model=List[AccountResponse])
async def list_accounts(
    search: Optional[str] = Query(None),
    account_type: Optional[str] = Query(None, description="Filter by account_type (e.g. referral_source)"),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """List accounts in this org."""
    org_id = get_org_id_for_user(user, app_db)
    query = db.query(CRMAccount)
    if org_id:
        query = query.filter(CRMAccount.organization_id == org_id)
    if account_type:
        query = query.filter(CRMAccount.account_type == account_type)
    if search:
        query = query.filter(CRMAccount.name.ilike(f"%{search}%"))

    accounts = query.order_by(CRMAccount.name.asc()).limit(500).all()
    if not accounts:
        return []

    counts = dict(
        db.query(CRMContact.account_id, func.count(CRMContact.id))
        .filter(CRMContact.account_id.in_([a.id for a in accounts]))
        .filter(or_(CRMContact.is_deleted == False, CRMContact.is_deleted.is_(None)))
        .group_by(CRMContact.account_id)
        .all()
    )

    return [
        AccountResponse(
            id=a.id, name=a.name, account_type=a.account_type, industry=a.industry,
            website=a.website, phone=a.phone, billing_address=a.billing_address,
            billing_city=a.billing_city, billing_state=a.billing_state,
            billing_zip=a.billing_zip, description=a.description,
            contact_count=counts.get(a.id, 0), created_at=a.created_at,
        )
        for a in accounts
    ]


@router.post("/accounts", response_model=AccountResponse, status_code=201)
async def create_account(
    request: Request,
    data: AccountCreate,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Create a new parent account."""
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        raise HTTPException(status_code=400, detail="Organization context required")

    account = CRMAccount(
        id=str(uuid.uuid4()),
        organization_id=org_id,
        name=data.name,
        account_type=data.account_type,
        industry=data.industry,
        website=data.website,
        phone=data.phone,
        billing_address=data.billing_address,
        billing_city=data.billing_city,
        billing_state=data.billing_state,
        billing_zip=data.billing_zip,
        description=data.description,
        owner_user_id=user.id if user else None,
        created_by_user_id=user.id if user else None,
    )
    db.add(account)
    db.commit()
    db.refresh(account)

    log_audit(
        db, org_id, user.id if user else None, ACTION_CREATE, "crm_account",
        resource_id=account.id, ip_address=get_client_ip(request),
    )
    return AccountResponse(
        id=account.id, name=account.name, account_type=account.account_type,
        industry=account.industry, website=account.website, phone=account.phone,
        billing_address=account.billing_address, billing_city=account.billing_city,
        billing_state=account.billing_state, billing_zip=account.billing_zip,
        description=account.description, contact_count=0, created_at=account.created_at,
    )


# =============================================================================
# ACCOUNT IMPORT / EXPORT
# =============================================================================

@router.post("/accounts/import")
async def import_accounts_csv(
    request: Request,
    file: UploadFile = File(...),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Import accounts from CSV. Deduplicates on name + billing_city + billing_state."""
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        raise HTTPException(status_code=400, detail="Organization context required")

    content = await file.read()
    text_content = content.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text_content))

    created = 0
    skipped = 0
    errors = []

    for row_num, row in enumerate(reader, start=2):
        name = (row.get("name") or row.get("Name") or "").strip()
        if not name:
            errors.append(f"Row {row_num}: missing name")
            continue

        billing_city = (row.get("billing_city") or row.get("City") or "").strip()
        billing_state = (row.get("billing_state") or row.get("State") or "").strip()

        # Dedup check
        dup_query = db.query(CRMAccount).filter(
            CRMAccount.organization_id == org_id,
            CRMAccount.name == name,
        )
        if billing_city:
            dup_query = dup_query.filter(CRMAccount.billing_city == billing_city)
        if billing_state:
            dup_query = dup_query.filter(CRMAccount.billing_state == billing_state)

        if dup_query.first():
            skipped += 1
            continue

        account = CRMAccount(
            id=str(uuid.uuid4()),
            organization_id=org_id,
            name=name,
            account_type=(row.get("account_type") or row.get("Type") or "").strip() or None,
            industry=(row.get("industry") or row.get("Industry") or "").strip() or None,
            website=(row.get("website") or row.get("Website") or "").strip() or None,
            phone=(row.get("phone") or row.get("Phone") or "").strip() or None,
            billing_address=(row.get("billing_address") or row.get("Address") or "").strip() or None,
            billing_city=billing_city or None,
            billing_state=billing_state or None,
            billing_zip=(row.get("billing_zip") or row.get("Zip") or "").strip() or None,
            description=(row.get("description") or row.get("Description") or "").strip() or None,
            created_by_user_id=user.id if user else None,
        )
        db.add(account)
        created += 1

    db.commit()

    log_audit(
        db, org_id, user.id if user else None, ACTION_CREATE, "crm_account_import",
        ip_address=get_client_ip(request),
        changes={"created": created, "skipped": skipped, "errors": len(errors)},
    )

    return {"created": created, "skipped": skipped, "errors": errors}


@router.get("/accounts/export/csv")
async def export_accounts_csv(
    request: Request,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Export all accounts as CSV."""
    from starlette.responses import StreamingResponse

    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        raise HTTPException(status_code=400, detail="Organization context required")

    accounts = db.query(CRMAccount).filter(CRMAccount.organization_id == org_id).all()

    def generate():
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow([
            "name", "account_type", "industry", "website", "phone",
            "billing_address", "billing_city", "billing_state", "billing_zip",
            "description", "created_at",
        ])
        yield output.getvalue()
        output.seek(0)
        output.truncate(0)

        for acct in accounts:
            writer.writerow([
                acct.name, acct.account_type, acct.industry, acct.website, acct.phone,
                acct.billing_address, acct.billing_city, acct.billing_state, acct.billing_zip,
                acct.description, str(acct.created_at) if acct.created_at else "",
            ])
            yield output.getvalue()
            output.seek(0)
            output.truncate(0)

    log_audit(
        db, org_id, user.id if user else None, "export", "crm_account",
        ip_address=get_client_ip(request),
    )

    return StreamingResponse(
        generate(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=accounts_export.csv"},
    )


# =============================================================================
# REFERRAL ACTIVITY (for ContactDetail dashboard)
# =============================================================================

class ReferralLeadItem(BaseModel):
    lead_id: int
    lead_name: Optional[str] = None
    direction: str  # 'out' = we referred to this org, 'in' = they referred to us
    referral_org: Optional[str] = None
    date: Optional[str] = None

    class Config:
        from_attributes = True


class ReferralActivityResponse(BaseModel):
    referred_out_count: int
    referred_in_count: int
    leads: List[ReferralLeadItem]


@router.get("/contacts/{contact_id}/referral-activity", response_model=ReferralActivityResponse)
async def get_contact_referral_activity(
    request: Request,
    contact_id: str = Path(...),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user=Depends(get_user_or_api_key),
):
    """
    Get referral activity for a contact — how many leads were referred
    OUT to this contact's org, and how many were referred IN from them.
    Matches on the contact's account name against lead.outbound_referral_org.
    """
    org_id = get_org_id_for_user(user, app_db)
    contact = get_contact_or_403(contact_id, org_id, db)

    # Resolve the account name for this contact
    account_name = None
    if contact.account_id:
        account = db.query(CRMAccount.name).filter(CRMAccount.id == contact.account_id).first()
        if account:
            account_name = account.name

    # Also try the contact's own name as a fallback for matching
    contact_name = f"{contact.first_name or ''} {contact.last_name or ''}".strip()

    leads_out: list = []
    leads_in: list = []

    if account_name:
        # Leads referred OUT to this account's org
        out_query = db.query(CRMLead).filter(
            CRMLead.organization_id == org_id,
            CRMLead.is_refer_out == True,
            func.lower(CRMLead.outbound_referral_org) == account_name.lower(),
        ).order_by(desc(CRMLead.last_activity_at)).limit(25).all()

        leads_out = [
            ReferralLeadItem(
                lead_id=l.id,
                lead_name=l.contact_name or l.patient_name or f"Prospect #{l.id}",
                direction="out",
                referral_org=l.outbound_referral_org,
                date=l.last_activity_at.isoformat() if l.last_activity_at else None,
            )
            for l in out_query
        ]

    # Leads referred IN from this contact (contact is the referral source)
    # Match via lead.referred_by or lead.referral_source containing contact name/account
    match_terms = [t for t in [account_name, contact_name] if t]
    if match_terms:
        in_conditions = [
            func.lower(func.coalesce(CRMLead.referred_by, '')).contains(t.lower())
            for t in match_terms
        ]
        in_query = db.query(CRMLead).filter(
            CRMLead.organization_id == org_id,
            or_(*in_conditions),
        ).order_by(desc(CRMLead.last_activity_at)).limit(25).all()

        leads_in = [
            ReferralLeadItem(
                lead_id=l.id,
                lead_name=l.contact_name or l.patient_name or f"Prospect #{l.id}",
                direction="in",
                referral_org=account_name,
                date=l.last_activity_at.isoformat() if l.last_activity_at else None,
            )
            for l in in_query
        ]

    return ReferralActivityResponse(
        referred_out_count=len(leads_out),
        referred_in_count=len(leads_in),
        leads=leads_out + leads_in,
    )


# =============================================================================
# Contact Roles — linked prospects for a given contact
# =============================================================================


class LinkedProspectItem(BaseModel):
    role_id: str
    lead_id: int
    lead_name: Optional[str] = None
    relationship_type: str
    is_primary: bool = False
    notes: Optional[str] = None
    lead_status: Optional[str] = None
    lead_facility: Optional[str] = None


class LinkedProspectsResponse(BaseModel):
    linked_prospects: List[LinkedProspectItem]
    total: int


@router.get("/contacts/{contact_id}/linked-prospects", response_model=LinkedProspectsResponse)
async def get_contact_linked_prospects(
    contact_id: str = Path(...),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user=Depends(get_user_or_api_key),
):
    """
    Get all prospects (leads) linked to a contact via OpportunityContactRole.

    The roles table links contacts to opportunities — for lead-backed opportunities
    the opportunity_id is the string form of the lead's integer id.
    """
    from app.models.sqlalchemy_models import OpportunityContactRole

    org_id = get_org_id_for_user(user, app_db)
    get_contact_or_403(contact_id, org_id, db)

    roles = (
        db.query(OpportunityContactRole)
        .filter(
            OpportunityContactRole.contact_id == contact_id,
            OpportunityContactRole.organization_id == org_id,
        )
        .order_by(OpportunityContactRole.is_primary.desc(), OpportunityContactRole.created_at)
        .all()
    )

    items: list[LinkedProspectItem] = []
    for role in roles:
        # Resolve lead from opportunity_id (lead-backed opps use the lead's int id as string)
        lead = None
        lead_id_int = 0
        try:
            lead_id_int = int(role.opportunity_id)
            lead = db.query(CRMLead).filter(CRMLead.id == lead_id_int).first()
        except (ValueError, TypeError):
            pass

        items.append(LinkedProspectItem(
            role_id=str(role.id),
            lead_id=lead_id_int,
            lead_name=(lead.contact_name or lead.patient_name or f"Prospect #{lead.id}") if lead else f"Opportunity {role.opportunity_id}",
            relationship_type=role.relationship_type or "other",
            is_primary=role.is_primary or False,
            notes=role.notes,
            lead_status=lead.status if lead else None,
            lead_facility=lead.facility_name if lead else None,
        ))

    return LinkedProspectsResponse(linked_prospects=items, total=len(items))


# =============================================================================
# Internal helpers
# =============================================================================


def sa_text_type():
    """Return Text() instance once — used to cast JSON columns for LIKE search."""
    from sqlalchemy import Text as _Text
    return _Text()
