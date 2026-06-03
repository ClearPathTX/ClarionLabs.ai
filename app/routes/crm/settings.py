"""
CRM Settings API — notification preferences, org CRM config, and email templates.

Endpoints:
  GET    /settings/notification-prefs              — current user's notification prefs
  PATCH  /settings/notification-prefs              — upsert notification prefs for current user
  PATCH  /settings/org-config                      — update org-level CRM config (admin)
  GET    /settings/email-templates                 — list email templates for the org
  POST   /settings/email-templates                 — create a template (admin)
  PATCH  /settings/email-templates/{template_id}   — update a template (admin)
  DELETE /settings/email-templates/{template_id}   — delete a template (admin)
  POST   /settings/email-templates/seed            — seed default templates (admin)
  POST   /settings/email-templates/admin-seed      — seed defaults for any org (X-Admin-API-Key)
  POST   /settings/email-templates/{template_id}/preview — render a template with lead data
  GET    /settings/admin/membership                — inspect a user's org/role (X-Admin-API-Key)
  POST   /settings/admin/membership                — set a user's org/role (X-Admin-API-Key)
  POST   /settings/admin/unclaim-org-vobs          — bulk-null pulled_by_user_id (X-Admin-API-Key)
"""

from datetime import datetime
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Path
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .helpers import get_user_or_api_key, get_org_id_for_user, require_role
from app.core.config import settings as app_settings
from app.db.session import get_db
from app.models.sqlalchemy_models import (
    CRMEmailTemplate,
    CRMEnhancement,
    Organization,
    OrganizationMember,
    User,
)
from app.models.crm_models import CRMNotificationPref, CRMVOBRecord
from app.services.crm_notification_service import CRM_EVENT_TYPES, DEFAULT_PREFS


router = APIRouter(tags=["CRM - Settings"])


# =============================================================================
# SCHEMAS — Notification Preferences
# =============================================================================

class NotificationPrefItem(BaseModel):
    event_type: str
    in_app_enabled: bool
    email_enabled: bool
    is_default: bool


class NotificationPrefUpdate(BaseModel):
    event_type: str
    in_app_enabled: Optional[bool] = None
    email_enabled: Optional[bool] = None


class NotificationPrefsUpdateRequest(BaseModel):
    prefs: List[NotificationPrefUpdate]


# =============================================================================
# SCHEMAS — Org CRM Config
# =============================================================================

VALID_ORG_CONFIG_KEYS = {
    "skip_prospect_stage",
    "disable_lead_delete",
    "facility_contact_email",
    "business_development_email",
    "quarterly_admit_target",
}


class OrgConfigUpdateRequest(BaseModel):
    """Flat dict of CRM config keys to merge into org.settings['crm']."""
    skip_prospect_stage: Optional[bool] = None
    disable_lead_delete: Optional[bool] = None
    facility_contact_email: Optional[str] = None
    # BD inbox emailed automatically on every Refer Out. Empty/null disables.
    business_development_email: Optional[str] = None
    quarterly_admit_target: Optional[int] = None


# =============================================================================
# SCHEMAS — Email Templates
# =============================================================================

class EmailTemplateCreate(BaseModel):
    template_type: str = Field(..., max_length=50)
    facility_name: Optional[str] = Field(None, max_length=255)
    subject: str = Field(..., max_length=500)
    body_html: str


class EmailTemplateUpdate(BaseModel):
    subject: Optional[str] = Field(None, max_length=500)
    body_html: Optional[str] = None
    facility_name: Optional[str] = Field(None, max_length=255)
    is_active: Optional[bool] = None


class EmailTemplateResponse(BaseModel):
    id: int
    organization_id: str
    template_type: str
    facility_name: Optional[str] = None
    subject: str
    body_html: str
    is_active: bool
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class EmailTemplatePreviewRequest(BaseModel):
    lead_id: int


class EmailTemplatePreviewResponse(BaseModel):
    subject: str
    body_html: str


# =============================================================================
# NOTIFICATION PREFERENCES
# =============================================================================

@router.get("/settings/notification-prefs", response_model=List[NotificationPrefItem])
async def get_notification_prefs(
    user: User = Depends(get_user_or_api_key),
    db: Session = Depends(get_db),
):
    """Return the current user's notification preferences for every CRM event type."""
    if user is None:
        raise HTTPException(status_code=401, detail="User authentication required")

    org_id = get_org_id_for_user(user, db)

    # Fetch all existing pref rows for this user
    existing = db.query(CRMNotificationPref).filter(
        CRMNotificationPref.user_id == user.id,
    ).all()
    pref_map = {p.event_type: p for p in existing}

    result = []
    for event_type in CRM_EVENT_TYPES:
        if event_type in pref_map:
            p = pref_map[event_type]
            result.append(NotificationPrefItem(
                event_type=event_type,
                in_app_enabled=p.in_app_enabled,
                email_enabled=p.email_enabled,
                is_default=False,
            ))
        else:
            defaults = DEFAULT_PREFS.get(event_type, {"in_app": True, "email": False})
            result.append(NotificationPrefItem(
                event_type=event_type,
                in_app_enabled=defaults["in_app"],
                email_enabled=defaults["email"],
                is_default=True,
            ))

    return result


@router.patch("/settings/notification-prefs", response_model=List[NotificationPrefItem])
async def update_notification_prefs(
    body: NotificationPrefsUpdateRequest,
    user: User = Depends(get_user_or_api_key),
    db: Session = Depends(get_db),
):
    """Upsert notification preferences for the current user."""
    if user is None:
        raise HTTPException(status_code=401, detail="User authentication required")

    org_id = get_org_id_for_user(user, db)

    for item in body.prefs:
        if item.event_type not in CRM_EVENT_TYPES:
            raise HTTPException(
                status_code=422,
                detail=f"Unknown event type: {item.event_type}",
            )

        existing = db.query(CRMNotificationPref).filter(
            CRMNotificationPref.user_id == user.id,
            CRMNotificationPref.event_type == item.event_type,
        ).first()

        if existing:
            if item.in_app_enabled is not None:
                existing.in_app_enabled = item.in_app_enabled
            if item.email_enabled is not None:
                existing.email_enabled = item.email_enabled
        else:
            defaults = DEFAULT_PREFS.get(item.event_type, {"in_app": True, "email": False})
            pref = CRMNotificationPref(
                organization_id=org_id or "",
                user_id=user.id,
                event_type=item.event_type,
                in_app_enabled=item.in_app_enabled if item.in_app_enabled is not None else defaults["in_app"],
                email_enabled=item.email_enabled if item.email_enabled is not None else defaults["email"],
            )
            db.add(pref)

    db.commit()
    logger.info(f"Updated {len(body.prefs)} notification pref(s) for user {user.id}")

    # Return the full updated list
    return await get_notification_prefs(user=user, db=db)


# =============================================================================
# ORG CRM CONFIG
# =============================================================================

@router.patch("/settings/org-config")
async def update_org_config(
    body: OrgConfigUpdateRequest,
    user: User = Depends(get_user_or_api_key),
    db: Session = Depends(get_db),
):
    """Update CRM-specific settings on the organization. Admin only."""
    if user is None:
        raise HTTPException(status_code=401, detail="User authentication required")

    org_id = get_org_id_for_user(user, db)
    if not org_id:
        raise HTTPException(status_code=404, detail="No organization found")

    require_role(user, org_id, db, min_role="admin", capability="crm.settings.edit")

    org = db.query(Organization).filter(Organization.id == org_id).first()
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")

    # Merge ONLY the keys the user explicitly included in the request
    # (exclude_unset=True). An included key with value None or "" means
    # "clear this setting" — we pop the key from crm_config so a
    # subsequent GET /crm/config returns the schema default rather than
    # the stale stored value. Previously this used exclude_none=True,
    # which silently dropped explicit clears and made it impossible to
    # un-set an org email via the Settings UI (the field looked saved
    # but the value persisted on the next reload).
    settings = dict(org.settings or {})
    crm_config = dict(settings.get("crm", {}))

    updates = body.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=422, detail="No config fields provided")

    for key, value in updates.items():
        if value is None or value == "":
            crm_config.pop(key, None)
        else:
            crm_config[key] = value

    settings["crm"] = crm_config
    org.settings = settings
    # Force SQLAlchemy to detect JSONB mutation
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(org, "settings")

    db.commit()
    db.refresh(org)

    logger.info(f"Updated org CRM config for org {org_id}: {list(updates.keys())}")
    return (org.settings or {}).get("crm", {})


# =============================================================================
# EMAIL TEMPLATES
# =============================================================================

def _template_to_dict(t: CRMEmailTemplate) -> dict:
    return {
        "id": t.id,
        "organization_id": t.organization_id,
        "template_type": t.template_type,
        "facility_name": t.facility_name,
        "subject": t.subject,
        "body_html": t.body_html,
        "is_active": t.is_active,
        "created_at": t.created_at.isoformat() if t.created_at else None,
        "updated_at": t.updated_at.isoformat() if t.updated_at else None,
    }


@router.get("/settings/email-templates")
async def list_email_templates(
    type: Optional[str] = Query(None, description="Filter by template_type"),
    user: User = Depends(get_user_or_api_key),
    db: Session = Depends(get_db),
):
    """List all email templates for the current user's organization."""
    org_id = get_org_id_for_user(user, db)
    if not org_id:
        return []

    q = db.query(CRMEmailTemplate).filter(
        CRMEmailTemplate.organization_id == org_id,
    )
    if type:
        q = q.filter(CRMEmailTemplate.template_type == type)

    q = q.order_by(CRMEmailTemplate.template_type, CRMEmailTemplate.facility_name.nullsfirst())
    templates = q.all()
    return [_template_to_dict(t) for t in templates]


@router.post("/settings/email-templates")
async def create_email_template(
    body: EmailTemplateCreate,
    user: User = Depends(get_user_or_api_key),
    db: Session = Depends(get_db),
):
    """Create a new email template. Admin only."""
    if user is None:
        raise HTTPException(status_code=401, detail="User authentication required")

    org_id = get_org_id_for_user(user, db)
    if not org_id:
        raise HTTPException(status_code=404, detail="No organization found")

    require_role(user, org_id, db, min_role="admin", capability="crm.settings.edit")

    template = CRMEmailTemplate(
        organization_id=org_id,
        template_type=body.template_type,
        facility_name=body.facility_name,
        subject=body.subject,
        body_html=body.body_html,
        is_active=True,
    )
    db.add(template)
    db.commit()
    db.refresh(template)

    logger.info(f"Created email template {template.id} ({body.template_type}) for org {org_id}")
    return _template_to_dict(template)


@router.patch("/settings/email-templates/{template_id}")
async def update_email_template(
    template_id: int = Path(...),
    body: EmailTemplateUpdate = None,
    user: User = Depends(get_user_or_api_key),
    db: Session = Depends(get_db),
):
    """Update an existing email template. Admin only."""
    if user is None:
        raise HTTPException(status_code=401, detail="User authentication required")

    org_id = get_org_id_for_user(user, db)
    if not org_id:
        raise HTTPException(status_code=404, detail="No organization found")

    require_role(user, org_id, db, min_role="admin", capability="crm.settings.edit")

    template = db.query(CRMEmailTemplate).filter(
        CRMEmailTemplate.id == template_id,
        CRMEmailTemplate.organization_id == org_id,
    ).first()
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")

    updates = body.model_dump(exclude_none=True) if body else {}
    if not updates:
        raise HTTPException(status_code=422, detail="No fields provided to update")

    for key, value in updates.items():
        setattr(template, key, value)

    template.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(template)

    logger.info(f"Updated email template {template_id} for org {org_id}")
    return _template_to_dict(template)


@router.delete("/settings/email-templates/{template_id}")
async def delete_email_template(
    template_id: int = Path(...),
    user: User = Depends(get_user_or_api_key),
    db: Session = Depends(get_db),
):
    """Hard-delete an email template. Admin only."""
    if user is None:
        raise HTTPException(status_code=401, detail="User authentication required")

    org_id = get_org_id_for_user(user, db)
    if not org_id:
        raise HTTPException(status_code=404, detail="No organization found")

    require_role(user, org_id, db, min_role="admin", capability="crm.settings.edit")

    template = db.query(CRMEmailTemplate).filter(
        CRMEmailTemplate.id == template_id,
        CRMEmailTemplate.organization_id == org_id,
    ).first()
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")

    db.delete(template)
    db.commit()

    logger.info(f"Deleted email template {template_id} for org {org_id}")
    return {"ok": True, "deleted_id": template_id}


@router.post("/settings/email-templates/seed")
async def seed_email_templates(
    user: User = Depends(get_user_or_api_key),
    db: Session = Depends(get_db),
):
    """Seed default welcome_letter and admin_alert templates. Admin only. Idempotent."""
    if user is None:
        raise HTTPException(status_code=401, detail="User authentication required")

    org_id = get_org_id_for_user(user, db)
    if not org_id:
        raise HTTPException(status_code=404, detail="No organization found")

    require_role(user, org_id, db, min_role="admin", capability="crm.settings.edit")

    from app.services.crm_email_template_service import seed_default_templates
    inserted = seed_default_templates(db, org_id)

    return {"ok": True, "inserted": inserted}


class AdminSeedRequest(BaseModel):
    org_id: Optional[str] = None
    admin_email: Optional[str] = None


@router.post("/settings/email-templates/admin-seed")
async def admin_seed_email_templates(
    body: AdminSeedRequest,
    x_admin_api_key: Optional[str] = Header(None, alias="X-Admin-API-Key"),
    db: Session = Depends(get_db),
):
    """
    Internal admin endpoint to seed default email templates for any org.

    Authenticates via X-Admin-API-Key header (matches settings.API_KEY).
    Used for ops/seeding workflows that can't use a normal admin JWT
    (e.g. seeding a client's templates from a deploy task or back-office tool).

    Idempotent — falls through to seed_default_templates which skips
    templates that already exist for the org.

    Resolution order for target org:
      1. org_id (if provided directly)
      2. admin_email → OrganizationMember → Organization
    """
    if not x_admin_api_key or x_admin_api_key != app_settings.API_KEY:
        raise HTTPException(status_code=401, detail="Invalid admin API key")

    target_org_id = body.org_id
    if not target_org_id and body.admin_email:
        user = db.query(User).filter(User.email == body.admin_email).first()
        if not user:
            raise HTTPException(status_code=404, detail=f"No user found with email {body.admin_email}")
        member = (
            db.query(OrganizationMember)
            .filter(
                OrganizationMember.user_id == user.id,
                OrganizationMember.status == "active",
            )
            .order_by(OrganizationMember.created_at.asc())
            .first()
        )
        if not member:
            raise HTTPException(
                status_code=404,
                detail=f"User {body.admin_email} has no active organization membership",
            )
        target_org_id = member.organization_id

    if not target_org_id:
        raise HTTPException(status_code=400, detail="Must provide org_id or admin_email")

    org = db.query(Organization).filter(Organization.id == target_org_id).first()
    if not org:
        raise HTTPException(status_code=404, detail=f"Organization {target_org_id} not found")

    from app.services.crm_email_template_service import seed_default_templates
    inserted = seed_default_templates(db, target_org_id)

    facility_email_set = bool(
        (org.settings or {}).get("crm", {}).get("facility_contact_email")
    )

    logger.info(
        f"Admin-seeded {inserted} template(s) for org {org.name} ({target_org_id}); "
        f"facility_contact_email_set={facility_email_set}"
    )

    return {
        "ok": True,
        "org_id": target_org_id,
        "org_name": org.name,
        "inserted": inserted,
        "facility_contact_email_configured": facility_email_set,
    }


@router.post("/settings/email-templates/{template_id}/preview", response_model=EmailTemplatePreviewResponse)
async def preview_email_template(
    body: EmailTemplatePreviewRequest,
    template_id: int = Path(...),
    user: User = Depends(get_user_or_api_key),
    db: Session = Depends(get_db),
):
    """Render a template with a specific lead's data and return the preview HTML."""
    org_id = get_org_id_for_user(user, db)
    if not org_id:
        raise HTTPException(status_code=404, detail="No organization found")

    template = db.query(CRMEmailTemplate).filter(
        CRMEmailTemplate.id == template_id,
        CRMEmailTemplate.organization_id == org_id,
    ).first()
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")

    lead = db.query(CRMEnhancement).filter(
        CRMEnhancement.id == body.lead_id,
        CRMEnhancement.organization_id == org_id,
    ).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")

    from app.services.crm_email_template_service import render_template, render_subject

    rendered_html = render_template(template.body_html, lead)
    rendered_subject = render_subject(template.subject, lead)

    return EmailTemplatePreviewResponse(
        subject=rendered_subject,
        body_html=rendered_html,
    )


# =============================================================================
# Admin membership ops — locked behind X-Admin-API-Key for ops/seed workflows
# (creating biller users, repairing role assignments without ECS exec, etc.)
# =============================================================================


class AdminMembershipQuery(BaseModel):
    email: str = Field(..., max_length=254)


class AdminMembershipSet(BaseModel):
    email: str = Field(..., max_length=254)
    organization_id: str = Field(..., max_length=36)
    role: str = Field(..., pattern="^(owner|admin|member|viewer|rep|biller)$")
    create_if_missing: bool = False
    password: Optional[str] = Field(None, min_length=8, max_length=128)
    full_name: Optional[str] = Field(None, max_length=255)


def _require_admin_key(x_admin_api_key: Optional[str]):
    if not x_admin_api_key or x_admin_api_key != app_settings.API_KEY:
        raise HTTPException(status_code=401, detail="Invalid admin API key")


@router.get("/settings/admin/membership")
async def admin_inspect_membership(
    email: str = Query(..., max_length=254),
    x_admin_api_key: Optional[str] = Header(None, alias="X-Admin-API-Key"),
    db: Session = Depends(get_db),
):
    """Inspect a user's account + organization memberships. Read-only."""
    _require_admin_key(x_admin_api_key)

    user = db.query(User).filter(User.email == email.strip().lower()).first()
    if not user:
        return {"found": False, "email": email}

    memberships = (
        db.query(OrganizationMember, Organization.name)
        .join(Organization, Organization.id == OrganizationMember.organization_id)
        .filter(OrganizationMember.user_id == user.id)
        .all()
    )

    return {
        "found": True,
        "user": {
            "id": user.id,
            "email": user.email,
            "user_type": user.user_type,
            "is_active": user.is_active,
            "is_email_verified": user.is_email_verified,
        },
        "memberships": [
            {
                "organization_id": m.organization_id,
                "organization_name": name,
                "role": m.role,
                "status": m.status,
            }
            for m, name in memberships
        ],
    }


@router.post("/settings/admin/membership")
async def admin_set_membership(
    body: AdminMembershipSet,
    x_admin_api_key: Optional[str] = Header(None, alias="X-Admin-API-Key"),
    db: Session = Depends(get_db),
):
    """
    Upsert a SaaS user and their role on the given organization.

    - If the user doesn't exist and ``create_if_missing`` is True, creates them
      with ``user_type='saas'``, email-verified, active, hashing the provided
      password.
    - Upserts a row in ``organization_members`` with the given role and
      status='active'.

    Idempotent. Used to onboard external billing-company staff (role='biller')
    without needing ECS exec or psql.
    """
    _require_admin_key(x_admin_api_key)

    email_l = body.email.strip().lower()
    user = db.query(User).filter(User.email == email_l).first()

    org = db.query(Organization).filter(Organization.id == body.organization_id).first()
    if not org:
        raise HTTPException(status_code=404, detail=f"Organization {body.organization_id} not found")

    created_user = False
    if not user:
        if not body.create_if_missing:
            raise HTTPException(status_code=404, detail=f"User {email_l} not found and create_if_missing=False")
        if not body.password:
            raise HTTPException(status_code=400, detail="password required when create_if_missing=True")
        from app.core.saas_security import get_password_hash
        name_parts = (body.full_name or "").strip().split(" ", 1)
        first = name_parts[0] if name_parts and name_parts[0] else "User"
        last = name_parts[1] if len(name_parts) > 1 else ""
        user = User(
            email=email_l,
            hashed_password=get_password_hash(body.password),
            full_name=(body.full_name or email_l),
            first_name=first,
            last_name=last,
            company_name=org.name,
            user_type='saas',
            is_email_verified=True,
            is_active=True,
        )
        db.add(user)
        db.flush()  # populate user.id
        created_user = True

    # Upsert membership row
    member = (
        db.query(OrganizationMember)
        .filter(
            OrganizationMember.user_id == user.id,
            OrganizationMember.organization_id == body.organization_id,
        )
        .first()
    )
    role_before = member.role if member else None
    if member:
        member.role = body.role
        member.status = 'active'
    else:
        import uuid as _uuid
        member = OrganizationMember(
            id=str(_uuid.uuid4()),
            user_id=user.id,
            organization_id=body.organization_id,
            role=body.role,
            status='active',
        )
        db.add(member)

    db.commit()
    db.refresh(user)
    db.refresh(member)

    logger.info(
        f"admin_set_membership: email={email_l} org={body.organization_id} "
        f"role {role_before!r} -> {body.role!r} created_user={created_user}"
    )

    return {
        "ok": True,
        "created_user": created_user,
        "user_id": user.id,
        "email": user.email,
        "organization_id": member.organization_id,
        "organization_name": org.name,
        "role_before": role_before,
        "role_after": member.role,
    }


class AdminUnclaimOrgVOBs(BaseModel):
    organization_id: str = Field(..., max_length=36)
    statuses: Optional[List[str]] = Field(default=None, description="Limit to these statuses; default: sent, in_progress")
    dry_run: bool = False


@router.post("/settings/admin/unclaim-org-vobs")
async def admin_unclaim_org_vobs(
    body: AdminUnclaimOrgVOBs,
    x_admin_api_key: Optional[str] = Header(None, alias="X-Admin-API-Key"),
    db: Session = Depends(get_db),
):
    """
    Bulk-null ``pulled_by_user_id`` on an org's open VOBs so the org's biller
    can pick them up via the biller portal. One-shot helper for orgs that have
    existing VOBs created BEFORE the auto-unclaim change shipped.

    Only touches in-flight VOBs (default statuses: sent, in_progress). Never
    touches approved/denied/expired records.
    """
    _require_admin_key(x_admin_api_key)

    org = db.query(Organization).filter(Organization.id == body.organization_id).first()
    if not org:
        raise HTTPException(status_code=404, detail=f"Organization {body.organization_id} not found")

    statuses = body.statuses or ["sent", "in_progress"]

    q = db.query(CRMVOBRecord).filter(
        CRMVOBRecord.organization_id == body.organization_id,
        CRMVOBRecord.status.in_(statuses),
        CRMVOBRecord.pulled_by_user_id.isnot(None),
    )

    affected = q.all()
    summary = [
        {
            "vob_id": v.id,
            "status": v.status,
            "previous_pulled_by_user_id": v.pulled_by_user_id,
        }
        for v in affected
    ]

    if not body.dry_run:
        for v in affected:
            v.pulled_by_user_id = None
            v.pulled_at = None
        db.commit()
        logger.info(
            f"admin_unclaim_org_vobs: org={body.organization_id} statuses={statuses} unclaimed={len(affected)}"
        )

    return {
        "ok": True,
        "org_id": body.organization_id,
        "org_name": org.name,
        "statuses": statuses,
        "dry_run": body.dry_run,
        "unclaimed_count": len(affected),
        "vobs": summary,
    }
