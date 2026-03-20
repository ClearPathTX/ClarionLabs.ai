"""
GDPR/CCPA Data Export & Deletion Service

Handles:
- Full user data export (Article 15 / CCPA right to know)
- Sole-owner check (block deletion if user is only org owner)
- User anonymization (replace PII with [DELETED])
- User purge (hard-delete with manual cleanup of non-cascade tables)
"""
import secrets
from datetime import datetime

from loguru import logger
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import (
    User, OrganizationMember, Organization, Conversation, Message,
    Notification, CampaignAlert, UserEmailPreference, Task,
    FacilityService, ProspectorFolder, ProspectorCustomColumn,
    ProspectorSearch, DirectMessage, AuditLog,
)


def export_user_data(db: Session, user: User) -> dict:
    """
    Collect all user data into a JSON-serializable dict for GDPR export.

    Encrypted fields auto-decrypt via EncryptedString column type.
    AuditLog entries are summarized (no `changes` field to avoid leaking other users' data).
    """
    # Profile
    profile = {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "company_name": user.company_name,
        "role": user.role,
        "user_type": user.user_type,
        "timezone": user.timezone,
        "is_active": user.is_active,
        "is_email_verified": user.is_email_verified,
        "created_at": _dt(user.created_at),
        "last_login": _dt(user.last_login),
        "facility_name": user.facility_name,
        "facility_npi": user.facility_npi,
        "facility_taxonomy": user.facility_taxonomy,
        "facility_address": user.facility_address,
        "facility_phone": user.facility_phone,
        "facility_tax_id": user.facility_tax_id,
        "facility_service_codes": user.facility_service_codes,
    }

    # Organization memberships
    memberships = []
    for m in db.query(OrganizationMember).filter(OrganizationMember.user_id == user.id).all():
        org = db.query(Organization).filter(Organization.id == m.organization_id).first()
        memberships.append({
            "organization_name": org.name if org else None,
            "organization_id": m.organization_id,
            "role": m.role,
            "status": m.status,
            "joined_at": _dt(m.created_at),
        })

    # Conversations + messages
    conversations = []
    for conv in db.query(Conversation).filter(Conversation.user_id == user.id).all():
        messages = []
        for msg in db.query(Message).filter(Message.conversation_id == conv.id).order_by(Message.created_at).all():
            messages.append({
                "role": msg.role,
                "content": msg.content,
                "created_at": _dt(msg.created_at),
            })
        conversations.append({
            "id": conv.id,
            "title": conv.title,
            "created_at": _dt(conv.created_at),
            "messages": messages,
        })

    # Notifications
    notifications = [
        {"id": n.id, "title": n.title, "message": n.message, "created_at": _dt(n.created_at)}
        for n in db.query(Notification).filter(Notification.user_id == user.id).all()
    ]

    # Campaign alerts
    alerts = [
        {"id": a.id, "alert_type": a.alert_type, "threshold_value": a.threshold_value,
         "comparison_operator": a.comparison_operator, "created_at": _dt(a.created_at)}
        for a in db.query(CampaignAlert).filter(CampaignAlert.user_id == user.id).all()
    ]

    # Email preferences
    prefs = []
    for p in db.query(UserEmailPreference).filter(UserEmailPreference.user_id == user.id).all():
        prefs.append({
            "email": p.email,
            "email_notifications_enabled": p.email_notifications_enabled,
            "campaign_alerts_enabled": p.campaign_alerts_enabled,
            "weekly_digest_enabled": p.weekly_digest_enabled,
        })

    # Tasks
    tasks = [
        {"id": t.id, "task_text": t.task_text, "status": t.status, "created_at": _dt(t.created_at)}
        for t in db.query(Task).filter(Task.user_id == user.id).all()
    ]

    # Facility services
    services = [
        {"service_code": s.service_code, "service_name": s.service_name, "service_category": s.service_category}
        for s in db.query(FacilityService).filter(FacilityService.user_id == user.id).all()
    ]

    # Prospector folders
    folders = [
        {"id": f.id, "name": f.name, "created_at": _dt(f.created_at)}
        for f in db.query(ProspectorFolder).filter(ProspectorFolder.user_id == user.id).all()
    ]

    # Prospector custom columns
    columns = [
        {"id": c.id, "name": c.name, "column_order": c.column_order}
        for c in db.query(ProspectorCustomColumn).filter(ProspectorCustomColumn.user_id == user.id).all()
    ]

    # Prospector searches
    searches = [
        {"id": s.id, "business_type": s.business_type, "location": s.location, "created_at": _dt(s.created_at)}
        for s in db.query(ProspectorSearch).filter(ProspectorSearch.user_id == user.id).all()
    ]

    # Direct messages (sent + received)
    sent_dms = [
        {"id": d.id, "recipient_id": d.recipient_id, "content": d.content, "created_at": _dt(d.created_at)}
        for d in db.query(DirectMessage).filter(DirectMessage.sender_id == user.id).all()
    ]
    received_dms = [
        {"id": d.id, "sender_id": d.sender_id, "content": d.content, "created_at": _dt(d.created_at)}
        for d in db.query(DirectMessage).filter(DirectMessage.recipient_id == user.id).all()
    ]

    # Audit log summary (action + resource_type + timestamp only — no changes to avoid leaking other users)
    audit_entries = [
        {"action": a.action, "resource_type": a.resource_type, "created_at": _dt(a.created_at)}
        for a in db.query(AuditLog).filter(AuditLog.user_id == user.id).all()
    ]

    return {
        "export_generated_at": datetime.utcnow().isoformat(),
        "profile": profile,
        "organization_memberships": memberships,
        "conversations": conversations,
        "notifications": notifications,
        "campaign_alerts": alerts,
        "email_preferences": prefs,
        "tasks": tasks,
        "facility_services": services,
        "prospector_folders": folders,
        "prospector_custom_columns": columns,
        "prospector_searches": searches,
        "direct_messages_sent": sent_dms,
        "direct_messages_received": received_dms,
        "audit_log_summary": audit_entries,
    }


def check_sole_owner(db: Session, user: User) -> list:
    """
    Return list of {org_id, org_name} where user is the ONLY active owner.

    Non-empty result = block deletion (user must transfer ownership first).
    """
    memberships = db.query(OrganizationMember).filter(
        OrganizationMember.user_id == user.id,
        OrganizationMember.role == 'owner',
        OrganizationMember.status == 'active',
    ).all()

    sole_owner_orgs = []
    for m in memberships:
        other_owners = db.query(OrganizationMember).filter(
            OrganizationMember.organization_id == m.organization_id,
            OrganizationMember.role == 'owner',
            OrganizationMember.status == 'active',
            OrganizationMember.user_id != user.id,
        ).count()

        if other_owners == 0:
            org = db.query(Organization).filter(Organization.id == m.organization_id).first()
            sole_owner_orgs.append({
                "org_id": m.organization_id,
                "org_name": org.name if org else "Unknown",
            })

    return sole_owner_orgs


def anonymize_user(db: Session, user: User):
    """
    Replace all PII with [DELETED] for GDPR anonymization.

    User row is preserved but rendered non-identifiable and non-loginable.
    """
    user.email = "[DELETED]"
    user.full_name = "[DELETED]"
    user.first_name = "[DELETED]"
    user.last_name = "[DELETED]"
    user.company_name = "[DELETED]"
    user.email_hash = None
    user.hashed_password = secrets.token_hex(32)  # random hash prevents login
    user.facility_name = "[DELETED]"
    user.facility_address = "[DELETED]"
    user.facility_phone = "[DELETED]"
    user.facility_tax_id = "[DELETED]"
    user.is_active = False
    user.tokens_invalidated_at = datetime.utcnow()
    user.deletion_status = "anonymized"

    logger.info(f"User {user.id} anonymized (PII replaced with [DELETED])")


def purge_user(db: Session, user: User) -> dict:
    """
    Hard-delete user with manual cleanup of non-cascade FK tables.

    AuditLog rows cannot be deleted (HIPAA immutable trigger) — user_id is NULLed instead.
    Returns summary of tables cleaned and rows affected.
    """
    user_id = user.id
    summary = {"tables_cleaned": [], "rows_nulled": {}}

    def _null_column(table: str, column: str):
        """NULL out a user FK column. Uses SAVEPOINT so errors don't poison the transaction."""
        try:
            nested = db.begin_nested()
            result = db.execute(
                text(f"UPDATE {table} SET {column} = NULL WHERE {column} = :uid"),
                {"uid": user_id}
            )
            nested.commit()
            key = f"{table}.{column}" if column != "user_id" else table
            if result.rowcount > 0:
                summary["rows_nulled"][key] = result.rowcount
            if table not in summary["tables_cleaned"]:
                summary["tables_cleaned"].append(table)
        except Exception as e:
            logger.warning(f"purge_user: skipping {table}.{column} — {e}")

    # 1. AuditLog — NULL out user_id (cannot delete due to immutable trigger)
    _null_column("audit_log", "user_id")

    # 2. CRMEnhancement — NULL out user FK columns (no CASCADE on these)
    for col in ["assigned_to_user_id", "created_by_user_id", "deleted_by_user_id",
                "closer_user_id", "lead_owner_user_id"]:
        _null_column("crm_enhancement", col)

    # 3. OrganizationOAuthConnection
    _null_column("organization_oauth_connections", "connected_by_user_id")

    # 4. BAAAcceptance
    _null_column("baa_acceptances", "accepted_by_user_id")

    # 5. OrganizationInvitation
    _null_column("organization_invitations", "invited_by_user_id")

    # 6. MLModelVersion
    _null_column("ml_model_versions", "created_by_user_id")

    # 7. MLABTest
    _null_column("ml_ab_tests", "created_by_user_id")

    # 8. SecurityEvent
    _null_column("security_events", "user_id")
    _null_column("security_events", "resolved_by")

    # 9. Prospect
    _null_column("prospects", "user_id")

    # 10. Delete user — CASCADE handles ~18 remaining tables
    # Use raw SQL to avoid ORM relationship traversal (which may query tables
    # not in scope). The DB-level CASCADE FKs handle dependent row deletion.
    db.execute(text("DELETE FROM users WHERE id = :uid"), {"uid": user_id})
    db.expire_all()

    logger.warning(f"User {user_id} purged. Summary: {summary}")
    return summary


def _dt(val) -> str | None:
    """Convert datetime to ISO string or None."""
    return val.isoformat() if val else None
