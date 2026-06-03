"""CRM My Facilities — returns the facilities accessible to the current user.

Admins see all active facilities in their org.
Non-admin users see only their assigned facilities.
"""

from typing import List

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .helpers import get_user_or_api_key, get_org_id_for_user, is_admin_user, get_rep_facility_names
from app.db.session import get_db
from app.models.sqlalchemy_models import DialerFacility, User

router = APIRouter(tags=["CRM - Facilities"])


@router.get("/my-facilities", response_model=List[str])
async def get_my_facilities(
    db: Session = Depends(get_db),
    auth=Depends(get_user_or_api_key),
):
    """Return facility names the current user can access."""
    org_id = get_org_id_for_user(auth, db)

    if is_admin_user(auth, db):
        rows = db.query(DialerFacility.name).filter(
            DialerFacility.organization_id == org_id,
            DialerFacility.is_active == True,
        ).order_by(DialerFacility.name).all()
        return [r.name for r in rows]

    return get_rep_facility_names(auth.id, db)
