from typing import Optional

from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from app.core.security import get_api_key, get_current_user
from app.db.session import get_app_db
from app.models.sqlalchemy_models import User

security = HTTPBearer(auto_error=False)


async def get_user_or_api_key(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
    app_db: Session = Depends(get_app_db)
) -> Optional[User]:
    """
    Accept either JWT token (for user auth) or API key (legacy).
    Returns User object if JWT is valid, None if API key is used.
    """
    if credentials:
        try:
            # Try JWT authentication - use app_db for user lookup
            user = await get_current_user(credentials, app_db)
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
