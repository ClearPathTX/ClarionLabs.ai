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

# Sensitive fields to mask in change diffs
SENSITIVE_FIELDS = {
    "ssn", "social_security", "password", "password_hash",
    "access_token", "refresh_token", "api_key", "secret",
    "access_token_encrypted", "refresh_token_encrypted",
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
):
    """
    Write an audit entry to the same db session.

    Commits atomically with the caller's data mutation.
    Wrapped in try/except so audit failure never blocks operations.
    """
    try:
        entry = AuditLog(
            organization_id=org_id,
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
