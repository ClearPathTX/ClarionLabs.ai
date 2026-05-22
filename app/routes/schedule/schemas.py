"""Pydantic request/response models for the Schedule API."""
from __future__ import annotations

from datetime import date, datetime, time
from typing import Literal, Optional

from pydantic import BaseModel, Field, ConfigDict


PickMode = Literal["open_claim", "assigned"]
ShiftStatus = Literal["draft", "published", "cancelled"]
SlotStatus = Literal["open", "claimed", "assigned", "released", "cancelled"]


# ---------------------------------------------------------------------------
# Slot blueprint (inputs to a shift) and slot reads
# ---------------------------------------------------------------------------

class SlotInput(BaseModel):
    """Input for a slot when creating/editing a shift."""
    task_name: str = Field(..., min_length=1, max_length=120)
    count: int = Field(1, ge=1, le=50)
    notes: Optional[str] = None


class TemplateSlotInput(BaseModel):
    """Input for a slot when creating/editing a *template*.

    Extends SlotInput with an optional `assigned_user_id` — when set, the
    materialized slots are created with status='assigned' and the rep
    pre-filled. Useful for recurring shifts that always belong to the
    same person (e.g. "Monday intake = always Alice").
    """
    task_name: str = Field(..., min_length=1, max_length=120)
    count: int = Field(1, ge=1, le=50)
    notes: Optional[str] = None
    assigned_user_id: Optional[int] = None


class SlotRead(BaseModel):
    """One materialized slot in a shift."""
    model_config = ConfigDict(from_attributes=True)

    id: str
    shift_id: str
    task_name: str
    assigned_user_id: Optional[int] = None
    assigned_user_name: Optional[str] = None
    status: SlotStatus
    claimed_at: Optional[datetime] = None
    assigned_at: Optional[datetime] = None
    notes: Optional[str] = None
    # Clock-in / clock-out punches. Both null = not started; clocked_in only
    # = currently on the clock; both set = shift complete.
    clocked_in_at: Optional[datetime] = None
    clocked_out_at: Optional[datetime] = None


# ---------------------------------------------------------------------------
# Shift (one-off or template-generated instance)
# ---------------------------------------------------------------------------

class ShiftCreateRequest(BaseModel):
    """Admin-side input for a one-off shift."""
    name: str = Field(..., min_length=1, max_length=120)
    description: Optional[str] = None
    shift_date: date
    start_time: time
    end_time: time
    timezone: str = "America/New_York"
    pick_mode: PickMode = "open_claim"
    slots: list[SlotInput] = Field(..., min_length=1)


class ShiftRead(BaseModel):
    """A shift with its slots embedded — primary admin/rep view payload."""
    model_config = ConfigDict(from_attributes=True)

    id: str
    template_id: Optional[str] = None
    name: str
    description: Optional[str] = None
    shift_date: date
    start_time: time
    end_time: time
    timezone: str
    pick_mode: PickMode
    status: ShiftStatus
    published_at: Optional[datetime] = None
    created_at: datetime
    slots: list[SlotRead] = []


class ShiftListResponse(BaseModel):
    """Week-range query response."""
    start: date
    end: date
    shifts: list[ShiftRead]


# ---------------------------------------------------------------------------
# Templates (recurring shift definitions)
# ---------------------------------------------------------------------------

TemplateStatus = Literal["active", "archived"]


class TemplateCreateRequest(BaseModel):
    """Admin input for a new recurring template."""
    name: str = Field(..., min_length=1, max_length=120)
    description: Optional[str] = None
    pick_mode: PickMode = "open_claim"
    recurrence_rule: str = Field(..., min_length=1)  # iCal RRULE body
    start_date: date
    end_date: Optional[date] = None
    start_time: time
    end_time: time
    timezone: str = "America/New_York"
    slots: list[TemplateSlotInput] = Field(..., min_length=1)


class TemplateUpdateRequest(BaseModel):
    """Partial update. Already-materialized shifts are not retroactively changed."""
    name: Optional[str] = Field(None, min_length=1, max_length=120)
    description: Optional[str] = None
    pick_mode: Optional[PickMode] = None
    recurrence_rule: Optional[str] = None
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    start_time: Optional[time] = None
    end_time: Optional[time] = None
    timezone: Optional[str] = None
    # When provided, replaces the template's slot blueprint wholesale.
    slots: Optional[list[TemplateSlotInput]] = None


class TemplateSlotRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    task_name: str
    count: int
    notes: Optional[str] = None
    assigned_user_id: Optional[int] = None
    assigned_user_name: Optional[str] = None


class TemplateRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    description: Optional[str] = None
    pick_mode: PickMode
    recurrence_rule: str
    start_date: date
    end_date: Optional[date] = None
    start_time: time
    end_time: time
    timezone: str
    status: TemplateStatus
    created_at: datetime
    slots: list[TemplateSlotRead] = []


class TemplateExpandRequest(BaseModel):
    """Expansion horizon for `POST /templates/{id}/expand`."""
    until: date


class TemplateExpandResponse(BaseModel):
    template_id: str
    generated_shifts: int
    skipped_existing: int
    horizon_end: date


# ---------------------------------------------------------------------------
# Publish / cancel / assign payloads
# ---------------------------------------------------------------------------

class AssignSlotRequest(BaseModel):
    user_id: int


# ---------------------------------------------------------------------------
# Drop requests (rep-submitted, admin-resolved)
# ---------------------------------------------------------------------------

DropRequestStatus = Literal["pending", "approved", "denied", "cancelled"]


class DropRequestCreate(BaseModel):
    reason: Optional[str] = Field(None, max_length=2000)


class DropRequestRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    slot_id: str
    shift_id: str
    shift_name: str
    shift_date: date
    task_name: str
    rep_user_id: int
    rep_name: Optional[str] = None
    reason: Optional[str] = None
    status: DropRequestStatus
    resolved_by_user_id: Optional[int] = None
    resolved_at: Optional[datetime] = None
    created_at: datetime


class DropRequestListResponse(BaseModel):
    pending_count: int
    requests: list[DropRequestRead]


class RepWeekUsage(BaseModel):
    """Counter exposed to the rep view so the UI can render 'X / 5 this week'."""
    week_start: date
    week_end: date
    claims_used: int
    max_per_week: int
    has_pending_drop_request: bool = False


# ---------------------------------------------------------------------------
# Audit log
# ---------------------------------------------------------------------------

class ShiftEventLogEntry(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    action: str
    actor_user_id: Optional[int] = None
    actor_name: Optional[str] = None
    slot_id: Optional[str] = None
    payload: Optional[dict] = None
    created_at: datetime


class ShiftEventLogResponse(BaseModel):
    shift_id: str
    events: list[ShiftEventLogEntry]


# ---------------------------------------------------------------------------
# Rep week-view payload — combines my slots + open slots in the org
# ---------------------------------------------------------------------------

class RepWeekResponse(BaseModel):
    start: date
    end: date
    # All shifts in the range that the rep can see: their own assignments
    # plus open slots in shifts published with pick_mode='open_claim'.
    shifts: list[ShiftRead]
