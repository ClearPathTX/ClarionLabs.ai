"""
Schedule rep endpoints.

Phase 1: week view (my assigned slots + claimable open slots).
Phase 3: claim.
Phase 5: weekly cap + request-drop replaces the self-release endpoint.
"""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.capability_gate import require_capability
from app.core.tenant import TenantContext
from app.db.session import get_db
from app.routes.schedule.schemas import (
    DropRequestCreate,
    DropRequestRead,
    RepWeekResponse,
    RepWeekUsage,
    SlotRead,
)
from app.services import schedule_service
from app.services.schedule_service import ConflictError


router = APIRouter()


@router.get("/me/week", response_model=RepWeekResponse)
def get_my_week(
    start: date = Query(..., description="Inclusive range start (YYYY-MM-DD)"),
    end: date = Query(..., description="Inclusive range end (YYYY-MM-DD)"),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("schedule.view")),
) -> RepWeekResponse:
    """The rep's own assignments + open claimable slots in the date range."""
    if end < start:
        raise HTTPException(status_code=400, detail="end must be on or after start")
    shifts = schedule_service.list_rep_week(db, ctx, start, end)
    return RepWeekResponse(start=start, end=end, shifts=shifts)


@router.get("/me/week-usage", response_model=RepWeekUsage)
def get_my_week_usage(
    anchor: date = Query(..., description="Any date within the week of interest (YYYY-MM-DD)"),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("schedule.view")),
) -> RepWeekUsage:
    """Returns the rep's `claims_used / max_per_week` for the week containing `anchor`."""
    return schedule_service.get_rep_week_usage(db, ctx, anchor)


@router.post("/slots/{slot_id}/claim", response_model=SlotRead)
def claim_slot(
    slot_id: str,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("schedule.view")),
) -> SlotRead:
    """Atomically claim an open slot. 409 if another rep got there first or
    if the caller has already hit their weekly cap."""
    try:
        return schedule_service.claim_slot(db, ctx, slot_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="slot_not_found")
    except ConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/slots/{slot_id}/request-drop", response_model=DropRequestRead, status_code=201)
def request_drop(
    slot_id: str,
    payload: DropRequestCreate,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("schedule.view")),
) -> DropRequestRead:
    """Rep submits a drop request — an admin must approve before the slot is released."""
    try:
        return schedule_service.request_drop(db, ctx, slot_id, payload)
    except LookupError:
        raise HTTPException(status_code=404, detail="slot_not_found")
    except PermissionError:
        raise HTTPException(status_code=403, detail="not_slot_owner")
    except ConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/slots/{slot_id}/clock-in", response_model=SlotRead)
def clock_in(
    slot_id: str,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("schedule.view")),
) -> SlotRead:
    """Rep punches in on their slot for today's shift. Admins get notified."""
    try:
        return schedule_service.clock_in(db, ctx, slot_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="slot_not_found")
    except PermissionError:
        raise HTTPException(status_code=403, detail="not_slot_owner")
    except ConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/slots/{slot_id}/clock-out", response_model=SlotRead)
def clock_out(
    slot_id: str,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("schedule.view")),
) -> SlotRead:
    """Rep punches out. Requires a prior clock-in."""
    try:
        return schedule_service.clock_out(db, ctx, slot_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="slot_not_found")
    except PermissionError:
        raise HTTPException(status_code=403, detail="not_slot_owner")
    except ConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
