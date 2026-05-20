"""
Audit Service — HIPAA-compliant audit logging.

Writes to the `audit_log` table atomically with data mutations.
Uses the SAME db session so audit entries commit/rollback with the data change.
Never blocks operations on audit failure.
"""

from typing import Optional

from fastapi import Request
from loguru import logger
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import AuditLog

# Action constants
ACTION_VIEW = "view"
ACTION_CREATE = "create"
ACTION_UPDATE = "update"
ACTION_DELETE = "delete"
ACTION_EXPORT = "export"
ACTION_PARSE = "parse"  # ephemeral parse (no DB write) — kept for forensics
ACTION_LOGIN_SUCCESS = "login_success"
ACTION_LOGIN_FAILURE = "login_failure"

# Sensitive fields to mask in change diffs
SENSITIVE_FIELDS = {
    # Auth / OAuth
    "ssn", "social_security", "password", "password_hash",
    "access_token", "refresh_token", "api_key", "secret",
    "access_token_encrypted", "refresh_token_encrypted",
    # PII/PHI (HIPAA)
    "phone", "phone_number", "phone_raw", "contact_phone", "caller_phone",
    "ec1_phone", "ec2_phone", "facility_phone", "subscriber_phone",
    "email", "contact_email", "ec1_email", "ec2_email", "subscriber_email",
    "full_name", "contact_name", "patient_name", "first_name", "last_name",
    "ec1_name", "ec2_name", "subscriber_first_name", "subscriber_last_name",
    "subscriber_name", "dependent_name", "assistant_name",
    "date_of_birth", "patient_dob", "subscriber_dob", "dependent_dob_from_response", "birthdate",
    "ssn_last_four", "subscriber_ssn_encrypted",
    "member_id", "subscriber_member_id", "policy_number", "group_number", "group_id",
    "address_line1", "address_line2", "contact_address", "formatted_address",
    "facility_address", "facility_tax_id",
    "substance_usage", "prior_treatment", "medical_issues", "psych_issues",
    "current_medications", "current_legal_issues",
    "mailing_street", "mailing_city", "mailing_postal_code",
    "other_street", "other_city", "other_postal_code",
}


def log_audit(
    db: Session,
    org_id: str,
    user_id: Optional[int],
    action: str,
    resource_type: str,
    resource_id: Optional[str] = None,
    ip_address: Optional[str] = None,
    changes: Optional[dict] = None,
    facility_id: Optional[str] = None,
):
    """
    Write an audit entry to the same db session.

    Commits atomically with the caller's data mutation.
    Wrapped in try/except so audit failure never blocks operations.

    facility_id (Epic 12 Phase 4.6): when set, stamps the resource's
    facility on the audit row so compliance queries can filter at the
    audit_log level. Pass the *resource's* facility (e.g. lead.facility_id)
    rather than the actor's request context — bulk updates may touch
    resources across multiple facilities.
    """
    try:
        entry = AuditLog(
            organization_id=org_id,
            facility_id=facility_id,
            user_id=user_id,
            action=action,
            resource_type=resource_type,
            resource_id=str(resource_id) if resource_id is not None else None,
            ip_address=ip_address,
            changes=changes,
        )
        db.add(entry)
    except Exception as e:
        logger.warning(f"Audit log write failed (non-blocking): {e}")


def compute_changes(original: dict, updates: dict) -> dict:
    """
    Compute {field: {old, new}} diff between original and updates.

    Masks sensitive fields. Only includes fields that actually changed.
    """
    diff = {}
    for key, new_val in updates.items():
        old_val = original.get(key)
        if old_val != new_val:
            if key.lower() in SENSITIVE_FIELDS:
                diff[key] = {"old": "***", "new": "***"}
            else:
                diff[key] = {"old": old_val, "new": new_val}
    return diff


def get_client_ip(request: Request) -> str:
    """Extract client IP from proxy headers or direct connection."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()

    real_ip = request.headers.get("x-real-ip")
    if real_ip:
        return real_ip.strip()

    if request.client:
        return request.client.host

    return "unknown"
