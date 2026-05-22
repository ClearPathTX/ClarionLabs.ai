"""Pydantic schemas for the rotation engine APIs."""
from __future__ import annotations

from datetime import date, datetime, time
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


# ---------------------------------------------------------------------------
# Constraint profile
# ---------------------------------------------------------------------------


class ConstraintProfileBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    is_default: bool = False
    target_headcount: dict[str, dict[str, int]] = Field(default_factory=dict)
    priority_tiers: dict[str, list[str]] = Field(default_factory=dict)
    require_2_consecutive_off: bool = True
    forbid_e_to_m_turnaround: bool = True
    require_director_daily: bool = True
    forbid_directors_off_same_day: bool = True
    max_shifts_per_week: int = Field(5, ge=1, le=7)
    shift_hours: int = Field(8, ge=1, le=24)
    tier1_anchor_days: list[str] = Field(default_factory=list)
    pair_new_hires_with_tier1: bool = True
    allowed_off_patterns: list[str] = Field(default_factory=list)


class ConstraintProfileCreate(ConstraintProfileBase):
    pass


class ConstraintProfileUpdate(BaseModel):
    name: Optional[str] = None
    is_default: Optional[bool] = None
    target_headcount: Optional[dict[str, dict[str, int]]] = None
    priority_tiers: Optional[dict[str, list[str]]] = None
    require_2_consecutive_off: Optional[bool] = None
    forbid_e_to_m_turnaround: Optional[bool] = None
    require_director_daily: Optional[bool] = None
    forbid_directors_off_same_day: Optional[bool] = None
    max_shifts_per_week: Optional[int] = Field(None, ge=1, le=7)
    shift_hours: Optional[int] = Field(None, ge=1, le=24)
    tier1_anchor_days: Optional[list[str]] = None
    pair_new_hires_with_tier1: Optional[bool] = None
    allowed_off_patterns: Optional[list[str]] = None


class ConstraintProfileRead(ConstraintProfileBase):
    id: str
    organization_id: str
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# Rep attributes
# ---------------------------------------------------------------------------


Tier = Literal["anchor", "closer", "regular", "trainee"]
PreferredShift = Literal["M", "E", "either"]
RotationGroup = Literal["A", "B", "auto"]


class RepAttributeBase(BaseModel):
    tier: Tier = "regular"
    is_director: bool = False
    preferred_shift: PreferredShift = "either"
    eligible_shifts: list[str] = Field(default_factory=lambda: ["M", "E"])
    rotation_group: RotationGroup = "auto"
    notes: Optional[str] = None


class RepAttributeUpdate(BaseModel):
    tier: Optional[Tier] = None
    is_director: Optional[bool] = None
    preferred_shift: Optional[PreferredShift] = None
    eligible_shifts: Optional[list[str]] = None
    rotation_group: Optional[RotationGroup] = None
    notes: Optional[str] = None


class RepAttributeRead(RepAttributeBase):
    id: str
    user_id: int
    user_name: Optional[str] = None
    user_email: Optional[str] = None
    organization_id: str

    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# Rotation
# ---------------------------------------------------------------------------


RotationStatus = Literal["draft", "active", "archived"]
ShiftType = Literal["M", "E", "OFF"]


class RotationSlotInput(BaseModel):
    week_index: int = Field(..., ge=0, le=51)
    weekday: int = Field(..., ge=0, le=6)
    user_id: int
    shift_type: ShiftType


class RotationSlotRead(BaseModel):
    id: str
    week_index: int
    weekday: int
    user_id: int
    shift_type: ShiftType

    model_config = ConfigDict(from_attributes=True)


class RotationCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: Optional[str] = None
    period_weeks: int = Field(2, ge=1, le=8)
    effective_start: date
    end_date: Optional[date] = None
    constraint_profile_id: Optional[str] = None
    constraint_overrides: dict[str, Any] = Field(default_factory=dict)
    morning_start: time = time(9, 0)
    morning_end: time = time(17, 0)
    evening_start: time = time(13, 0)
    evening_end: time = time(21, 0)
    timezone: str = "America/New_York"
    pick_mode: Literal["assigned", "open_claim"] = "assigned"


class RotationUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    period_weeks: Optional[int] = Field(None, ge=1, le=8)
    effective_start: Optional[date] = None
    end_date: Optional[date] = None
    constraint_profile_id: Optional[str] = None
    constraint_overrides: Optional[dict[str, Any]] = None
    morning_start: Optional[time] = None
    morning_end: Optional[time] = None
    evening_start: Optional[time] = None
    evening_end: Optional[time] = None
    timezone: Optional[str] = None
    pick_mode: Optional[Literal["assigned", "open_claim"]] = None


class RotationRead(BaseModel):
    id: str
    organization_id: str
    name: str
    description: Optional[str] = None
    status: RotationStatus
    period_weeks: int
    effective_start: date
    end_date: Optional[date] = None
    constraint_profile_id: Optional[str] = None
    constraint_overrides: dict[str, Any] = Field(default_factory=dict)
    morning_start: time
    morning_end: time
    evening_start: time
    evening_end: time
    timezone: str
    pick_mode: str
    activated_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class RotationDetail(RotationRead):
    slots: list[RotationSlotRead] = Field(default_factory=list)


class RotationSlotsReplaceRequest(BaseModel):
    """Replace the entire slot grid for a rotation in one atomic call.

    `expected_updated_at` enables optimistic locking — if the rotation's
    server-side `updated_at` doesn't match, the write is rejected (409).
    Frontend passes the timestamp it last loaded; second editor gets a
    conflict instead of silently overwriting the first editor's work.
    """
    slots: list[RotationSlotInput]
    expected_updated_at: Optional[datetime] = None


# ---------------------------------------------------------------------------
# Validate / auto-fill
# ---------------------------------------------------------------------------


class ViolationRead(BaseModel):
    rule: str
    severity: Literal["error", "warning"]
    message: str
    rep_id: Optional[int] = None
    week_index: Optional[int] = None
    weekday: Optional[int] = None


class RepSummaryEntry(BaseModel):
    shifts: int
    hours: int
    shift_type: str


class ValidationResponse(BaseModel):
    is_valid: bool
    errors: list[ViolationRead]
    warnings: list[ViolationRead]
    # coverage[week_index_str][weekday_str] = {"M": n, "E": n, "total": n}
    coverage: dict[str, dict[str, dict[str, int]]]
    # rep_summaries[user_id_str][week_index_str] = RepSummaryEntry
    rep_summaries: dict[str, dict[str, RepSummaryEntry]]


class AutoFillRequest(BaseModel):
    """Optional inputs to scope auto-fill. Empty = fill all unassigned slots."""
    only_unassigned: bool = True


class AutoFillResponse(BaseModel):
    proposed_slots: list[RotationSlotInput]
    validation: ValidationResponse


# ---------------------------------------------------------------------------
# Activate
# ---------------------------------------------------------------------------


class ActivateRotationRequest(BaseModel):
    """Materialize this many weeks of shifts on activation. Defaults to 4."""
    horizon_weeks: int = Field(4, ge=1, le=26)


class TemplateConflict(BaseModel):
    date: str
    shift_id: str
    template_id: Optional[str] = None
    name: str
    start_time: Optional[str] = None


class ActivateRotationResponse(BaseModel):
    rotation_id: str
    shifts_created: int
    slots_created: int
    horizon_end: date
    template_conflicts: list[TemplateConflict] = Field(default_factory=list)
