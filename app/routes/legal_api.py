"""
Legal Documents API

Provides endpoints to serve Terms of Service, Privacy Policy, and Cookie Policy.
Includes cookie consent management for GDPR/CCPA compliance.
"""

import os
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from loguru import logger
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.sqlalchemy_models import User, OrganizationMember

router = APIRouter(prefix="/legal", tags=["Legal"])

# Path to legal documents
LEGAL_DOCS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
    "docs", "legal"
)


class LegalDocumentResponse(BaseModel):
    """Legal document response"""
    title: str
    content: str
    last_updated: str
    version: str


@router.get("/terms-of-service", response_model=LegalDocumentResponse)
async def get_terms_of_service():
    """
    Get the Terms of Service document.

    Returns the current Terms of Service in markdown format.
    """
    tos_path = os.path.join(LEGAL_DOCS_DIR, "TERMS_OF_SERVICE.md")

    if not os.path.exists(tos_path):
        raise HTTPException(status_code=404, detail="Terms of Service not found")

    with open(tos_path, "r") as f:
        content = f.read()

    return LegalDocumentResponse(
        title="Terms of Service",
        content=content,
        last_updated="2026-02-02",
        version="1.0"
    )


@router.get("/privacy-policy", response_model=LegalDocumentResponse)
async def get_privacy_policy():
    """
    Get the Privacy Policy document.

    Returns the current Privacy Policy in markdown format.
    """
    policy_path = os.path.join(LEGAL_DOCS_DIR, "PRIVACY_POLICY.md")

    if not os.path.exists(policy_path):
        raise HTTPException(status_code=404, detail="Privacy Policy not found")

    with open(policy_path, "r") as f:
        content = f.read()

    return LegalDocumentResponse(
        title="Privacy Policy",
        content=content,
        last_updated="2026-02-02",
        version="1.0"
    )


@router.get("/cookie-policy", response_model=LegalDocumentResponse)
async def get_cookie_policy():
    """
    Get the Cookie Policy document.

    Returns the current Cookie Policy in markdown format.
    """
    cookie_path = os.path.join(LEGAL_DOCS_DIR, "COOKIE_POLICY.md")

    if not os.path.exists(cookie_path):
        raise HTTPException(status_code=404, detail="Cookie Policy not found")

    with open(cookie_path, "r") as f:
        content = f.read()

    return LegalDocumentResponse(
        title="Cookie Policy",
        content=content,
        last_updated="2026-03-23",
        version="1.0"
    )


@router.get("/acceptance-required")
async def check_acceptance_required():
    """
    Check if the user needs to accept updated legal documents.

    Returns the latest versions and whether acceptance is required.
    """
    return {
        "terms_of_service": {
            "version": "1.0",
            "last_updated": "2026-02-02",
            "url": "/api/v1/legal/terms-of-service"
        },
        "privacy_policy": {
            "version": "1.0",
            "last_updated": "2026-02-02",
            "url": "/api/v1/legal/privacy-policy"
        },
        "cookie_policy": {
            "version": "1.0",
            "last_updated": "2026-03-23",
            "url": "/api/v1/legal/cookie-policy"
        }
    }


# =============================================================================
# COOKIE CONSENT MANAGEMENT
# =============================================================================

class CookieConsentRequest(BaseModel):
    """Cookie consent preferences from the user."""
    necessary: bool = True  # Always true, cannot be disabled
    analytics: bool = False
    marketing: bool = False


class CookieConsentResponse(BaseModel):
    """Cookie consent state."""
    necessary: bool
    analytics: bool
    marketing: bool
    consented_at: Optional[str] = None


def _get_optional_user(request: Request, db: Session) -> Optional[User]:
    """Try to extract the current user from the Authorization header, return None if not authenticated."""
    from app.core.security import decode_access_token
    auth_header = request.headers.get("authorization")
    if not auth_header or not auth_header.startswith("Bearer "):
        return None
    token = auth_header[7:]
    try:
        payload = decode_access_token(token)
        if not payload:
            return None
        user_id = payload.get("sub")
        if not user_id:
            return None
        return db.query(User).filter(User.id == user_id, User.is_active == True).first()
    except Exception:
        return None


@router.post("/cookie-consent", response_model=CookieConsentResponse)
async def save_cookie_consent(
    body: CookieConsentRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """
    Save cookie consent preferences.

    Works for both authenticated and unauthenticated users.
    For authenticated users, the consent is logged in the audit trail.
    """
    from app.services.audit_service import log_audit, ACTION_CREATE, get_client_ip

    # Always enforce necessary cookies
    body.necessary = True

    user = _get_optional_user(request, db)
    ip = get_client_ip(request)
    now = datetime.utcnow()

    consent_data = {
        "necessary": body.necessary,
        "analytics": body.analytics,
        "marketing": body.marketing,
        "consented_at": now.isoformat(),
        "ip_address": ip,
        "user_agent": request.headers.get("user-agent", "unknown"),
    }

    if user:
        _m = db.query(OrganizationMember).filter(
            OrganizationMember.user_id == user.id
        ).first()
        org_id = _m.organization_id if _m else "unknown"

        log_audit(
            db, org_id, user.id, ACTION_CREATE, "cookie_consent",
            ip_address=ip, changes=consent_data,
        )
        db.commit()
        logger.info(f"Cookie consent saved for user {user.id}: analytics={body.analytics}, marketing={body.marketing}")
    else:
        logger.info(f"Cookie consent saved (unauthenticated) from {ip}: analytics={body.analytics}, marketing={body.marketing}")

    return CookieConsentResponse(
        necessary=body.necessary,
        analytics=body.analytics,
        marketing=body.marketing,
        consented_at=now.isoformat(),
    )
