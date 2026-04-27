from typing import TYPE_CHECKING, Optional

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from sqlalchemy import or_

from app.core.security import get_api_key, get_current_user
from app.db.session import get_db
from app.db.crm_session import get_crm_db
from app.models.sqlalchemy_models import User, OrganizationMember
from app.models.crm_models import CRMLead, CRMContact
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter

if TYPE_CHECKING:
    pass

security = HTTPBearer(auto_error=False)


async def get_user_or_api_key(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
    app_db: Session = Depends(get_db)
) -> Optional[User]:
    """
    Accept either JWT token (for user auth) or API key (legacy).
    Returns User object if JWT is valid, None if API key is used.
    """
    if credentials:
        try:
            # Try JWT authentication - use app_db for user lookup
            user = await get_current_user(request=request, credentials=credentials, db=app_db)
            return user
        except:
            # If JWT fails, try API key
            pass

    # Fall back to API key authentication
    try:
        await get_api_key(credentials.credentials if credentials else None)
        return None  # API key auth - no user restrictions
    except:
        raise HTTPException(
            status_code=401,
            detail="Invalid authentication credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )


def get_org_id_for_user(user: Optional[User], db: Session) -> Optional[str]:
    """
    Resolve organization_id for a CRM user.
    Returns None for API-key auth (no org filtering).

    NOTE: This queries the main DB (clarion_postgres) because
    organizations and organization_members live there.
    """
    if user is None:
        return None
    member = db.query(OrganizationMember).filter(
        OrganizationMember.user_id == user.id
    ).first()
    if member:
        return member.organization_id
    return None


def get_lead_or_403(
    lead_id: int,
    org_id: Optional[str],
    crm_db: Session,
    *,
    exclude_deleted: bool = False,
) -> CRMLead:
    """Fetch a lead from CRM DB, enforcing org isolation. Raises 404 if not found, 403 if cross-org.

    Always raise 403 (not 404) when a lead exists but belongs to another org —
    returning 404 in that case leaks existence on probing.
    """
    query = crm_db.query(CRMLead).filter(CRMLead.id == lead_id)
    if exclude_deleted:
        query = query.filter(
            or_(CRMLead.is_deleted == False, CRMLead.is_deleted.is_(None))
        )
    lead = query.first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    if org_id and lead.organization_id != org_id:
        raise HTTPException(status_code=403, detail="Access denied")
    return lead


def get_contact_or_403(
    contact_id: str,
    org_id: Optional[str],
    crm_db: Session,
    *,
    exclude_deleted: bool = True,
) -> CRMContact:
    """Fetch a nurture contact from CRM DB, enforcing org isolation. 404 if absent, 403 if cross-org."""
    query = crm_db.query(CRMContact).filter(CRMContact.id == contact_id)
    if exclude_deleted:
        query = query.filter(
            or_(CRMContact.is_deleted == False, CRMContact.is_deleted.is_(None))
        )
    contact = query.first()
    if not contact:
        raise HTTPException(status_code=404, detail="Contact not found")
    if org_id and contact.organization_id != org_id:
        raise HTTPException(status_code=403, detail="Access denied")
    return contact
