"""
Schedule admin endpoints.

Phase 1: create one-off shift + admin week view.
Phase 2: templates (CRUD + expansion) + publish / cancel / assign / unassign.
Phase 3: nothing here — claim/release lands in rep.py.
"""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.capability_gate import require_capability
from app.core.tenant import TenantContext
from app.db.session import get_db
from app.routes.schedule.schemas import (
    AssignSlotRequest,
    DropRequestListResponse,
    DropRequestRead,
    ShiftCreateRequest,
    ShiftEventLogResponse,
    ShiftListResponse,
    ShiftRead,
    SlotRead,
    TemplateCreateRequest,
    TemplateExpandRequest,
    TemplateExpandResponse,
    TemplateRead,
    TemplateUpdateRequest,
)
from app.services import schedule_service


router = APIRouter()


# ---------------------------------------------------------------------------
# Shifts (one-off + range query)
# ---------------------------------------------------------------------------

@router.post("/shifts", response_model=ShiftRead, status_code=201)
def create_shift(
    payload: ShiftCreateRequest,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("schedule.admin")),
) -> ShiftRead:
    """Create a one-off draft shift with its slot blueprint materialized."""
    try:
        return schedule_service.create_one_off_shift(db, ctx, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/admin/shifts", response_model=ShiftListResponse)
def list_admin_shifts(
    start: date = Query(..., description="Inclusive range start (YYYY-MM-DD)"),
    end: date = Query(..., description="Inclusive range end (YYYY-MM-DD)"),
    include_cancelled: bool = Query(False, description="Surface cancelled shifts (default: hidden)"),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("schedule.admin")),
) -> ShiftListResponse:
    """All non-cancelled shifts in the org within the date range, with slots embedded."""
    if end < start:
        raise HTTPException(status_code=400, detail="end must be on or after start")
    shifts = schedule_service.list_admin_shifts(db, ctx, start, end, include_cancelled=include_cancelled)
    return ShiftListResponse(start=start, end=end, shifts=shifts)


@router.post("/shifts/{shift_id}/publish", response_model=ShiftRead)
def publish_shift(
    shift_id: str,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("schedule.admin")),
) -> ShiftRead:
    try:
        return schedule_service.publish_shift(db, ctx, shift_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="shift_not_found")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/shifts/{shift_id}/cancel", response_model=ShiftRead)
def cancel_shift(
    shift_id: str,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("schedule.admin")),
) -> ShiftRead:
    try:
        return schedule_service.cancel_shift(db, ctx, shift_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="shift_not_found")


@router.get("/shifts/{shift_id}/events", response_model=ShiftEventLogResponse)
def get_shift_events(
    shift_id: str,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("schedule.admin")),
) -> ShiftEventLogResponse:
    """Audit trail for a single shift, newest first."""
    try:
        events = schedule_service.list_shift_events(db, ctx, shift_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="shift_not_found")
    return ShiftEventLogResponse(shift_id=shift_id, events=events)


# ---------------------------------------------------------------------------
# Slot assignment (admin-side; rep self-claim is in rep.py)
# ---------------------------------------------------------------------------

@router.post("/slots/{slot_id}/assign", response_model=SlotRead)
def assign_slot(
    slot_id: str,
    payload: AssignSlotRequest,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("schedule.admin")),
) -> SlotRead:
    try:
        return schedule_service.assign_slot(db, ctx, slot_id, payload)
    except LookupError:
        raise HTTPException(status_code=404, detail="slot_not_found")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.delete("/slots/{slot_id}/assign", response_model=SlotRead)
def unassign_slot(
    slot_id: str,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("schedule.admin")),
) -> SlotRead:
    try:
        return schedule_service.unassign_slot(db, ctx, slot_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="slot_not_found")


# ---------------------------------------------------------------------------
# Templates
# ---------------------------------------------------------------------------

@router.post("/templates", response_model=TemplateRead, status_code=201)
def create_template(
    payload: TemplateCreateRequest,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("schedule.admin")),
) -> TemplateRead:
    try:
        return schedule_service.create_template(db, ctx, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/templates", response_model=list[TemplateRead])
def list_templates(
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("schedule.admin")),
) -> list[TemplateRead]:
    return schedule_service.list_templates(db, ctx)


@router.get("/templates/{template_id}", response_model=TemplateRead)
def get_template(
    template_id: str,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("schedule.admin")),
) -> TemplateRead:
    try:
        return schedule_service.get_template(db, ctx, template_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="template_not_found")


@router.patch("/templates/{template_id}", response_model=TemplateRead)
def update_template(
    template_id: str,
    payload: TemplateUpdateRequest,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("schedule.admin")),
) -> TemplateRead:
    try:
        return schedule_service.update_template(db, ctx, template_id, payload)
    except LookupError:
        raise HTTPException(status_code=404, detail="template_not_found")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/templates/{template_id}/archive", response_model=TemplateRead)
def archive_template(
    template_id: str,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("schedule.admin")),
) -> TemplateRead:
    try:
        return schedule_service.archive_template(db, ctx, template_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="template_not_found")


@router.post("/templates/{template_id}/expand", response_model=TemplateExpandResponse)
def expand_template(
    template_id: str,
    payload: TemplateExpandRequest,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("schedule.admin")),
) -> TemplateExpandResponse:
    try:
        return schedule_service.expand_template(db, ctx, template_id, payload.until)
    except LookupError:
        raise HTTPException(status_code=404, detail="template_not_found")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# ---------------------------------------------------------------------------
# Drop requests
# ---------------------------------------------------------------------------

@router.get("/admin/drop-requests", response_model=DropRequestListResponse)
def list_drop_requests(
    status: str | None = Query(None, description="Optional status filter: pending|approved|denied|cancelled"),
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("schedule.admin")),
) -> DropRequestListResponse:
    requests = schedule_service.list_drop_requests(db, ctx, status=status)
    pending = sum(1 for r in requests if r.status == "pending")
    return DropRequestListResponse(pending_count=pending, requests=requests)


@router.post("/admin/drop-requests/{request_id}/approve", response_model=DropRequestRead)
def approve_drop_request(
    request_id: str,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("schedule.admin")),
) -> DropRequestRead:
    try:
        return schedule_service.approve_drop_request(db, ctx, request_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="drop_request_not_found")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/admin/drop-requests/{request_id}/deny", response_model=DropRequestRead)
def deny_drop_request(
    request_id: str,
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_capability("schedule.admin")),
) -> DropRequestRead:
    try:
        return schedule_service.deny_drop_request(db, ctx, request_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="drop_request_not_found")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
