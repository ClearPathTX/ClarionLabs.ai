"""
Rep assignment cleanup helpers.

When a user is offboarded (org membership status flipped to 'removed', or
users.is_active toggled off), their dialer rep-assignments need to follow —
otherwise the AutoDialer modal will show a phantom assigned-count without
being able to display or unselect the rep (the modal filters its rep list to
active org members, so the deactivated rep is silently dropped from the UI
while the assignment row keeps is_active=True in the DB).

Two tables track these assignments and both must be kept in sync:

- `facility_reps`               — current, keyed by facility_id
- `facility_rep_assignments`    — legacy, keyed by facility_name string

This helper is called from saas_invitation_api.remove_member and exists as
a standalone utility so a one-off backfill script can call the same logic.
"""
from loguru import logger
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import (
    FacilityRep,
    FacilityRepAssignmentDB,
)


def deactivate_assignments_for_member(
    db: Session, user_id: int, organization_id: str
) -> dict:
    """Set is_active=False on every active rep assignment for the given user
    within the given organization, across BOTH the current and legacy tables.

    Caller is responsible for committing.

    Returns counts for audit / logging.
    """
    fr_result = db.execute(
        update(FacilityRep)
        .where(
            FacilityRep.rep_id == user_id,
            FacilityRep.organization_id == organization_id,
            FacilityRep.is_active.is_(True),
        )
        .values(is_active=False)
    )

    fra_result = db.execute(
        update(FacilityRepAssignmentDB)
        .where(
            FacilityRepAssignmentDB.rep_id == user_id,
            FacilityRepAssignmentDB.organization_id == organization_id,
            FacilityRepAssignmentDB.is_active.is_(True),
        )
        .values(is_active=False)
    )

    counts = {
        "facility_reps_deactivated": fr_result.rowcount or 0,
        "facility_rep_assignments_deactivated": fra_result.rowcount or 0,
    }

    if counts["facility_reps_deactivated"] or counts["facility_rep_assignments_deactivated"]:
        logger.info(
            f"[rep-assignment-cleanup] user_id={user_id} org_id={organization_id} "
            f"deactivated facility_reps={counts['facility_reps_deactivated']} "
            f"facility_rep_assignments={counts['facility_rep_assignments_deactivated']}"
        )

    return counts
