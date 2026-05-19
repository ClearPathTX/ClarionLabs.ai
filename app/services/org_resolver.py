from __future__ import annotations

"""
Organization resolver for unauthenticated lead ingestion.

Resolves organization_id from contextual lead data when no user session
is available (e.g., webhook ingestion from AWS cron job / Zapier).
"""
import logging
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import DialerFacility

logger = logging.getLogger(__name__)

# Fixed UUID for ClearPath Solutions org (seeded by migration 036)
CLEARPATH_ORG_ID = '00000000-0000-4000-a000-000000000001'


def resolve_organization_id(db: Session, facility_name: str | None) -> str:
    """
    Resolve organization_id from facility name.
    Falls back to ClearPath default org if facility not found or has no org.
    """
    if facility_name:
        facility = db.query(DialerFacility).filter(
            DialerFacility.name == facility_name,
            DialerFacility.organization_id.isnot(None),
        ).first()
        if facility:
            return facility.organization_id

    logger.warning(
        f"Could not resolve org for facility '{facility_name}', "
        f"using default ClearPath org {CLEARPATH_ORG_ID}"
    )
    return CLEARPATH_ORG_ID
