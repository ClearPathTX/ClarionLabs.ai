from typing import TYPE_CHECKING, Optional

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from app.core.security import get_api_key, get_current_user
from app.db.session import get_db
from app.models.sqlalchemy_models import User, OrganizationMember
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
    """
    if user is None:
        return None
    member = db.query(OrganizationMember).filter(
        OrganizationMember.user_id == user.id
    ).first()
    if member:
        return member.organization_id
    return None
