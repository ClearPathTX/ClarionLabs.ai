"""
GDPR/CCPA Data Export & Deletion Request Service

Handles:
- Full user data export (Article 15 / CCPA right to know)
- Sole-owner check (block deletion if user is only org owner)

Note: Actual data deletion/anonymization/purge logic is not yet implemented.
Deletion requests are tracked via user.deletion_status but no data is removed.
"""
from datetime import datetime

from loguru import logger
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import (
    User, OrganizationMember, Organization, Conversation, Message,
    Notification, CampaignAlert, UserEmailPreference, Task,
    FacilityService, ProspectorFolder, ProspectorCustomColumn,
    ProspectorSearch, DirectMessage, AuditLog, UserPreferences,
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

    # Organization memberships.
    # Per-table column lists are explicit so the export is robust to any schema
    # drift on environments that may have extra columns the model knows about
    # but the DB doesn't (e.g. staging). Also reduces accidental data exposure
    # if new columns are added to models in the future.
    memberships = []
    org_rows = db.query(OrganizationMember.organization_id, OrganizationMember.role,
                        OrganizationMember.status, OrganizationMember.created_at) \
                 .filter(OrganizationMember.user_id == user.id).all()
    for m in org_rows:
        org = db.query(Organization.name).filter(Organization.id == m.organization_id).first()
        memberships.append({
            "organization_name": org.name if org else None,
            "organization_id": m.organization_id,
            "role": m.role,
            "status": m.status,
            "joined_at": _dt(m.created_at),
        })

    # Conversations + messages
    conversations = []
    conv_rows = db.query(Conversation.id, Conversation.title, Conversation.created_at) \
                  .filter(Conversation.user_id == user.id).all()
    for conv in conv_rows:
        messages = [
            {"role": msg.role, "content": msg.content, "created_at": _dt(msg.created_at)}
            for msg in db.query(Message.role, Message.content, Message.created_at)
                         .filter(Message.conversation_id == conv.id)
                         .order_by(Message.created_at).all()
        ]
        conversations.append({
            "id": conv.id,
            "title": conv.title,
            "created_at": _dt(conv.created_at),
            "messages": messages,
        })

    # Notifications
    notifications = [
        {"id": n.id, "title": n.title, "message": n.message, "created_at": _dt(n.created_at)}
        for n in db.query(Notification.id, Notification.title, Notification.message,
                          Notification.created_at)
                   .filter(Notification.user_id == user.id).all()
    ]

    # Campaign alerts
    alerts = [
        {"id": a.id, "alert_type": a.alert_type, "threshold_value": a.threshold_value,
         "comparison_operator": a.comparison_operator, "created_at": _dt(a.created_at)}
        for a in db.query(CampaignAlert.id, CampaignAlert.alert_type, CampaignAlert.threshold_value,
                          CampaignAlert.comparison_operator, CampaignAlert.created_at)
                   .filter(CampaignAlert.user_id == user.id).all()
    ]

    # Email preferences
    prefs = [
        {"email": p.email,
         "email_notifications_enabled": p.email_notifications_enabled,
         "campaign_alerts_enabled": p.campaign_alerts_enabled,
         "weekly_digest_enabled": p.weekly_digest_enabled}
        for p in db.query(UserEmailPreference.email,
                          UserEmailPreference.email_notifications_enabled,
                          UserEmailPreference.campaign_alerts_enabled,
                          UserEmailPreference.weekly_digest_enabled)
                   .filter(UserEmailPreference.user_id == user.id).all()
    ]

    # Tasks
    tasks = [
        {"id": t.id, "task_text": t.task_text, "status": t.status, "created_at": _dt(t.created_at)}
        for t in db.query(Task.id, Task.task_text, Task.status, Task.created_at)
                   .filter(Task.user_id == user.id).all()
    ]

    # Facility services
    services = [
        {"service_code": s.service_code, "service_name": s.service_name, "service_category": s.service_category}
        for s in db.query(FacilityService.service_code, FacilityService.service_name,
                          FacilityService.service_category)
                   .filter(FacilityService.user_id == user.id).all()
    ]

    # Prospector folders
    folders = [
        {"id": f.id, "name": f.name, "created_at": _dt(f.created_at)}
        for f in db.query(ProspectorFolder.id, ProspectorFolder.name, ProspectorFolder.created_at)
                   .filter(ProspectorFolder.user_id == user.id).all()
    ]

    # Prospector custom columns
    columns = [
        {"id": c.id, "name": c.name, "column_order": c.column_order}
        for c in db.query(ProspectorCustomColumn.id, ProspectorCustomColumn.name,
                          ProspectorCustomColumn.column_order)
                   .filter(ProspectorCustomColumn.user_id == user.id).all()
    ]

    # Prospector searches
    searches = [
        {"id": s.id, "business_type": s.business_type, "location": s.location, "created_at": _dt(s.created_at)}
        for s in db.query(ProspectorSearch.id, ProspectorSearch.business_type,
                          ProspectorSearch.location, ProspectorSearch.created_at)
                   .filter(ProspectorSearch.user_id == user.id).all()
    ]

    # Direct messages (sent + received)
    sent_dms = [
        {"id": d.id, "recipient_id": d.recipient_id, "content": d.content, "created_at": _dt(d.created_at)}
        for d in db.query(DirectMessage.id, DirectMessage.recipient_id,
                          DirectMessage.content, DirectMessage.created_at)
                   .filter(DirectMessage.sender_id == user.id).all()
    ]
    received_dms = [
        {"id": d.id, "sender_id": d.sender_id, "content": d.content, "created_at": _dt(d.created_at)}
        for d in db.query(DirectMessage.id, DirectMessage.sender_id,
                          DirectMessage.content, DirectMessage.created_at)
                   .filter(DirectMessage.recipient_id == user.id).all()
    ]

    # Audit log summary (action + resource_type + timestamp only — no changes to avoid leaking other users)
    audit_entries = [
        {"action": a.action, "resource_type": a.resource_type, "created_at": _dt(a.created_at)}
        for a in db.query(AuditLog.action, AuditLog.resource_type, AuditLog.created_at)
                   .filter(AuditLog.user_id == user.id).all()
    ]

    # User preferences (one row per user, may not exist yet for users who never
    # touched the Preferences tab)
    user_preferences = None
    pref_row = db.query(
        UserPreferences.locale, UserPreferences.reduced_motion,
        UserPreferences.default_date_range, UserPreferences.auto_refresh,
        UserPreferences.export_format, UserPreferences.digest_frequency,
        UserPreferences.quiet_hours, UserPreferences.muted_notification_types,
        UserPreferences.updated_at,
    ).filter(UserPreferences.user_id == user.id).first()
    if pref_row is not None:
        user_preferences = {
            "locale": pref_row.locale,
            "reduced_motion": pref_row.reduced_motion,
            "default_date_range": pref_row.default_date_range,
            "auto_refresh": pref_row.auto_refresh,
            "export_format": pref_row.export_format,
            "digest_frequency": pref_row.digest_frequency,
            "quiet_hours": pref_row.quiet_hours,
            "muted_notification_types": pref_row.muted_notification_types,
            "updated_at": _dt(pref_row.updated_at),
        }

    return {
        "export_generated_at": datetime.utcnow().isoformat(),
        "profile": profile,
        "organization_memberships": memberships,
        "conversations": conversations,
        "notifications": notifications,
        "campaign_alerts": alerts,
        "email_preferences": prefs,
        "user_preferences": user_preferences,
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


def _dt(val) -> str | None:
    """Convert datetime to ISO string or None."""
    return val.isoformat() if val else None
