"""
CRM Unified Activity Timeline — merges notes, tasks, VOB records, and stage changes
into a single chronological feed.

Implementation uses a SQL UNION ALL so pagination and sorting happen in the database.
This avoids loading unbounded result sets into Python memory (the original approach
would OOM on leads with years of history).
"""

from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Path, Request
from loguru import logger
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from .helpers import (
    get_user_or_api_key,
    get_org_id_for_user,
    get_lead_or_403,
    get_contact_or_403,
    get_optional_facility_context,
    check_lead_facility_id_access,
)
from app.core.facility_context import FacilityContext
from app.db.session import get_db
from app.models.sqlalchemy_models import User


router = APIRouter(tags=["CRM - Timeline"])


# =============================================================================
# SCHEMAS
# =============================================================================

class TimelineEntry(BaseModel):
    id: str
    entry_type: str  # note, task, vob, stage_change
    timestamp: datetime
    summary: str
    user_id: Optional[int] = None
    user_name: Optional[str] = None
    metadata: Optional[dict] = None

    class Config:
        from_attributes = True


class TimelineResponse(BaseModel):
    entries: List[TimelineEntry]
    total: int
    has_more: bool


# =============================================================================
# SQL UNION HELPERS
# =============================================================================

# Common projection for every UNION branch:
#   id_str      TEXT  — prefixed composite key ('note_42', 'task_7', ...)
#   entry_type  TEXT  — one of: note, task, vob, stage_change
#   ts          TIMESTAMP — canonical sort column
#   summary     TEXT  — human-readable one-liner
#   user_id     INT   — nullable author/assignee
#   meta_1      TEXT  — type-specific field 1 (note_type, status, ...)
#   meta_2      TEXT  — type-specific field 2 (priority, facility_name, ...)

_LEAD_TIMELINE_SQL = text("""
    SELECT
        'note_' || id::text                                   AS id_str,
        'note'                                                AS entry_type,
        created_at                                            AS ts,
        LEFT(COALESCE(content, ''), 200)                      AS summary,
        user_id,
        note_type                                             AS meta_1,
        CASE WHEN is_pinned THEN 'true' ELSE 'false' END      AS meta_2
    FROM crm_lead_notes
    WHERE lead_id = :lead_id
      AND (is_deleted IS NULL OR is_deleted = false)
      AND (:org_id IS NULL OR organization_id = :org_id)

    UNION ALL

    SELECT
        'task_' || id::text,
        'task',
        created_at,
        'Task: ' || LEFT(COALESCE(task_text, ''), 150),
        user_id,
        status,
        priority
    FROM tasks
    WHERE lead_id = :lead_id
      AND (is_deleted IS NULL OR is_deleted = false)
      AND (:org_id IS NULL OR organization_id = :org_id)

    UNION ALL

    SELECT
        'task_done_' || id::text,
        'task',
        completed_at,
        'Completed: ' || LEFT(COALESCE(task_text, ''), 150),
        COALESCE(assignee_id, user_id),
        'done',
        NULL
    FROM tasks
    WHERE lead_id = :lead_id
      AND (is_deleted IS NULL OR is_deleted = false)
      AND completed_at IS NOT NULL
      AND (:org_id IS NULL OR organization_id = :org_id)

    UNION ALL

    SELECT
        'vob_' || id::text,
        'vob',
        created_at,
        'VOB: ' || COALESCE(insurance_name, 'Unknown') || ' — ' || COALESCE(status, ''),
        pulled_by_user_id,
        status,
        facility_name
    FROM crm_vob_records
    WHERE lead_id = :lead_id
      AND (:org_id IS NULL OR organization_id = :org_id)

    UNION ALL

    SELECT
        'stage_' || id::text,
        'stage_change',
        transitioned_at,
        'Stage: ' || COALESCE(from_stage_status, '(none)') || ' → ' || COALESCE(to_stage_status, ''),
        NULL,
        from_stage_status,
        to_stage_status
    FROM lead_stage_transitions
    WHERE lead_id = :lead_id

    ORDER BY ts DESC NULLS LAST
    LIMIT :lim OFFSET :off
""")

_LEAD_TIMELINE_COUNT_SQL = text("""
    SELECT COUNT(*) FROM (
        SELECT 1 FROM crm_lead_notes
        WHERE lead_id = :lead_id
          AND (is_deleted IS NULL OR is_deleted = false)
          AND (:org_id IS NULL OR organization_id = :org_id)

        UNION ALL

        SELECT 1 FROM tasks
        WHERE lead_id = :lead_id
          AND (is_deleted IS NULL OR is_deleted = false)
          AND (:org_id IS NULL OR organization_id = :org_id)

        UNION ALL

        SELECT 1 FROM tasks
        WHERE lead_id = :lead_id
          AND (is_deleted IS NULL OR is_deleted = false)
          AND completed_at IS NOT NULL
          AND (:org_id IS NULL OR organization_id = :org_id)

        UNION ALL

        SELECT 1 FROM crm_vob_records
        WHERE lead_id = :lead_id
          AND (:org_id IS NULL OR organization_id = :org_id)

        UNION ALL

        SELECT 1 FROM lead_stage_transitions
        WHERE lead_id = :lead_id
    ) AS combined
""")

_CONTACT_TIMELINE_SQL = text("""
    SELECT
        'note_' || id::text                                   AS id_str,
        'note'                                                AS entry_type,
        created_at                                            AS ts,
        LEFT(COALESCE(content, ''), 200)                      AS summary,
        user_id,
        note_type                                             AS meta_1,
        CASE WHEN is_pinned THEN 'true' ELSE 'false' END      AS meta_2
    FROM crm_lead_notes
    WHERE contact_id = :contact_id
      AND (is_deleted IS NULL OR is_deleted = false)
      AND (:org_id IS NULL OR organization_id = :org_id)

    UNION ALL

    SELECT
        'task_' || id::text,
        'task',
        created_at,
        'Task: ' || LEFT(COALESCE(task_text, ''), 150),
        user_id,
        status,
        priority
    FROM tasks
    WHERE contact_id = :contact_id
      AND (is_deleted IS NULL OR is_deleted = false)
      AND (:org_id IS NULL OR organization_id = :org_id)

    ORDER BY ts DESC NULLS LAST
    LIMIT :lim OFFSET :off
""")

_CONTACT_TIMELINE_COUNT_SQL = text("""
    SELECT COUNT(*) FROM (
        SELECT 1 FROM crm_lead_notes
        WHERE contact_id = :contact_id
          AND (is_deleted IS NULL OR is_deleted = false)
          AND (:org_id IS NULL OR organization_id = :org_id)

        UNION ALL

        SELECT 1 FROM tasks
        WHERE contact_id = :contact_id
          AND (is_deleted IS NULL OR is_deleted = false)
          AND (:org_id IS NULL OR organization_id = :org_id)
    ) AS combined
""")


def _rows_to_entries(rows) -> List[TimelineEntry]:
    entries = []
    for row in rows:
        if row.ts is None:
            continue  # skip task_done rows where completed_at is NULL (shouldn't happen, but guard)

        meta: Optional[dict] = None
        et = row.entry_type
        if et == "note":
            meta = {"note_type": row.meta_1, "is_pinned": row.meta_2 == "true"}
        elif et == "task":
            meta = {"status": row.meta_1, "priority": row.meta_2}
        elif et == "vob":
            meta = {"status": row.meta_1, "facility": row.meta_2}
        elif et == "stage_change":
            meta = {"from_stage": row.meta_1, "to_stage": row.meta_2}

        entries.append(TimelineEntry(
            id=row.id_str,
            entry_type=et,
            timestamp=row.ts,
            summary=row.summary or "",
            user_id=row.user_id,
            metadata=meta,
        ))
    return entries


def _build_lead_timeline(
    db: Session, lead_id: int, org_id: Optional[str], page: int, page_size: int
) -> TimelineResponse:
    params = {"lead_id": lead_id, "org_id": org_id, "lim": page_size, "off": (page - 1) * page_size}
    rows = db.execute(_LEAD_TIMELINE_SQL, params).fetchall()
    total = db.execute(_LEAD_TIMELINE_COUNT_SQL, {"lead_id": lead_id, "org_id": org_id}).scalar() or 0
    entries = _rows_to_entries(rows)
    offset = (page - 1) * page_size
    return TimelineResponse(entries=entries, total=total, has_more=(offset + page_size) < total)


def _build_contact_timeline(
    db: Session, contact_id: str, org_id: Optional[str], page: int, page_size: int
) -> TimelineResponse:
    params = {"contact_id": contact_id, "org_id": org_id, "lim": page_size, "off": (page - 1) * page_size}
    rows = db.execute(_CONTACT_TIMELINE_SQL, params).fetchall()
    total = db.execute(_CONTACT_TIMELINE_COUNT_SQL, {"contact_id": contact_id, "org_id": org_id}).scalar() or 0
    entries = _rows_to_entries(rows)
    offset = (page - 1) * page_size
    return TimelineResponse(entries=entries, total=total, has_more=(offset + page_size) < total)


# =============================================================================
# ENDPOINTS
# =============================================================================

@router.get("/leads/{lead_id}/timeline", response_model=TimelineResponse)
async def get_lead_timeline(
    request: Request,
    lead_id: int = Path(...),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
    facility_ctx: Optional[FacilityContext] = Depends(get_optional_facility_context),
):
    """Get unified activity timeline for a lead. Sorted newest-first, paginated."""
    org_id = get_org_id_for_user(user, app_db)
    lead = get_lead_or_403(lead_id, org_id, db)
    check_lead_facility_id_access(lead, facility_ctx)
    try:
        return _build_lead_timeline(db, lead_id, org_id, page, page_size)
    except Exception as e:
        logger.exception(f"Lead timeline failed for lead {lead_id}: {e}")
        raise HTTPException(status_code=500, detail="Timeline query failed")


@router.get("/contacts/{contact_id}/timeline", response_model=TimelineResponse)
async def get_contact_timeline(
    request: Request,
    contact_id: str = Path(...),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Get unified activity timeline for a contact. Sorted newest-first, paginated."""
    org_id = get_org_id_for_user(user, app_db)
    get_contact_or_403(contact_id, org_id, db)
    try:
        return _build_contact_timeline(db, contact_id, org_id, page, page_size)
    except Exception as e:
        logger.exception(f"Contact timeline failed for contact {contact_id}: {e}")
        raise HTTPException(status_code=500, detail="Timeline query failed")
