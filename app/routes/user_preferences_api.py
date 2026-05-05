"""User preferences API — one-row-per-user settings synced across devices.

Replaces the per-device localStorage state for `defaultDateRange`,
`autoRefresh`, and `exportFormat`. Also stores Phase-3 fields
(`digest_frequency`, `quiet_hours`, `muted_notification_types`) write-only
for now; their consumers ship in Phase 3.

Single endpoint serves both internal and SaaS users — `get_current_user`
in `app.core.security` accepts both token types.
"""
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from loguru import logger

from app.db.session import get_db
from app.models.sqlalchemy_models import User, UserPreferences, OrganizationMember
from app.core.security import get_current_user
from app.routes.auth_api import ALLOWED_TIMEZONES
from app.services.audit_service import log_audit, get_client_ip, ACTION_UPDATE


router = APIRouter(prefix="/preferences", tags=["preferences"])


# Allowlists kept tight per CLAUDE.md guidance — reject unknown values at
# the boundary instead of letting them propagate into storage.
ALLOWED_DIGEST_FREQUENCIES = {"off", "daily", "weekly"}
ALLOWED_DEFAULT_DATE_RANGES = {"7", "30", "90", "365"}
ALLOWED_EXPORT_FORMATS = {"csv", "excel", "json"}
# Phase 6 — sensitivity tuning for the proactive anomaly detector.
ALLOWED_ANOMALY_SENSITIVITIES = {"low", "medium", "high"}
ANOMALY_MIN_CONFIDENCE_FLOOR = 0.4
ANOMALY_MIN_CONFIDENCE_CEILING = 0.9
# i18n catalogs aren't shipped yet; only en-US is meaningful, but we accept
# any well-formed BCP47-ish tag so future locales don't need a new release.
import re as _re
LOCALE_PATTERN = _re.compile(r"^[a-z]{2}(-[A-Z]{2})?$")


# ---------------------------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------------------------

class QuietHours(BaseModel):
    start: str = Field(..., description="HH:MM in user's local time")
    end: str = Field(..., description="HH:MM in user's local time")
    timezone: str = Field(..., description="IANA timezone identifier")

    @field_validator("start", "end")
    @classmethod
    def _hhmm(cls, v: str) -> str:
        if not _re.fullmatch(r"[0-2]\d:[0-5]\d", v or ""):
            raise ValueError("must be HH:MM (24-hour)")
        return v

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str) -> str:
        if v not in ALLOWED_TIMEZONES:
            raise ValueError(f"unsupported timezone; must be one of {sorted(ALLOWED_TIMEZONES)}")
        return v


class UserPreferencesResponse(BaseModel):
    locale: str
    reduced_motion: bool
    default_date_range: str
    auto_refresh: bool
    export_format: str
    digest_frequency: str
    quiet_hours: Optional[QuietHours] = None
    muted_notification_types: List[str]
    # Phase 6 — proactive anomaly detector gating.
    anomaly_sensitivity: str
    anomaly_min_confidence: float
    anomaly_notifications_enabled: bool
    updated_at: datetime

    class Config:
        from_attributes = True


class UserPreferencesUpdate(BaseModel):
    """Partial update — every field is optional. Unknown keys are rejected."""
    model_config = {"extra": "forbid"}

    locale: Optional[str] = None
    reduced_motion: Optional[bool] = None
    default_date_range: Optional[str] = None
    auto_refresh: Optional[bool] = None
    export_format: Optional[str] = None
    digest_frequency: Optional[str] = None
    quiet_hours: Optional[QuietHours] = None
    muted_notification_types: Optional[List[str]] = None
    # Phase 6 — proactive anomaly detector gating.
    anomaly_sensitivity: Optional[str] = None
    anomaly_min_confidence: Optional[float] = None
    anomaly_notifications_enabled: Optional[bool] = None

    @field_validator("locale")
    @classmethod
    def _locale(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        if not LOCALE_PATTERN.match(v):
            raise ValueError("locale must be a BCP47 tag like 'en-US'")
        return v

    @field_validator("default_date_range")
    @classmethod
    def _ddr(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        if v not in ALLOWED_DEFAULT_DATE_RANGES:
            raise ValueError(f"must be one of {sorted(ALLOWED_DEFAULT_DATE_RANGES)}")
        return v

    @field_validator("export_format")
    @classmethod
    def _ef(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        if v not in ALLOWED_EXPORT_FORMATS:
            raise ValueError(f"must be one of {sorted(ALLOWED_EXPORT_FORMATS)}")
        return v

    @field_validator("digest_frequency")
    @classmethod
    def _df(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        if v not in ALLOWED_DIGEST_FREQUENCIES:
            raise ValueError(f"must be one of {sorted(ALLOWED_DIGEST_FREQUENCIES)}")
        return v

    @field_validator("muted_notification_types")
    @classmethod
    def _mnt(cls, v: Optional[List[str]]) -> Optional[List[str]]:
        if v is None:
            return v
        # Don't enforce a fixed enum yet — Notification.notification_type isn't
        # finite in the codebase. Just guarantee strings and dedupe.
        if not all(isinstance(x, str) for x in v):
            raise ValueError("muted_notification_types must be a list of strings")
        return sorted(set(v))

    @field_validator("anomaly_sensitivity")
    @classmethod
    def _anomaly_sensitivity(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        if v not in ALLOWED_ANOMALY_SENSITIVITIES:
            raise ValueError(
                f"anomaly_sensitivity must be one of {sorted(ALLOWED_ANOMALY_SENSITIVITIES)}"
            )
        return v

    @field_validator("anomaly_min_confidence")
    @classmethod
    def _anomaly_min_confidence(cls, v: Optional[float]) -> Optional[float]:
        if v is None:
            return v
        # Clamp into [0.4, 0.9] rather than reject — slider UIs sometimes
        # round to the edge and a clamp is friendlier than a 422.
        if v < ANOMALY_MIN_CONFIDENCE_FLOOR:
            return ANOMALY_MIN_CONFIDENCE_FLOOR
        if v > ANOMALY_MIN_CONFIDENCE_CEILING:
            return ANOMALY_MIN_CONFIDENCE_CEILING
        return float(v)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_org_id(db: Session, user_id: int) -> Optional[str]:
    """Return the user's first active org id, or None for the sentinel default."""
    m = db.query(OrganizationMember).filter(
        OrganizationMember.user_id == user_id,
        OrganizationMember.status == "active",
    ).first()
    return m.organization_id if m else None


def _get_or_create(db: Session, current_user: User) -> UserPreferences:
    """Return the user's preferences row, creating it with defaults if missing.

    Uses the unique index on user_id to make this race-safe: if a concurrent
    request inserted while we were trying, we catch IntegrityError and re-read.
    """
    prefs = db.query(UserPreferences).filter(
        UserPreferences.user_id == current_user.id
    ).first()
    if prefs is not None:
        return prefs

    org_id = _resolve_org_id(db, current_user.id)
    new_prefs = UserPreferences(user_id=current_user.id)
    if org_id:
        new_prefs.organization_id = org_id
    db.add(new_prefs)
    try:
        db.commit()
        db.refresh(new_prefs)
        return new_prefs
    except IntegrityError:
        db.rollback()
        # Lost the race — another request created the row first. Re-read it.
        return db.query(UserPreferences).filter(
            UserPreferences.user_id == current_user.id
        ).one()


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.get("/", response_model=UserPreferencesResponse)
async def get_preferences(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return current user's preferences, creating a default row on first read."""
    return _get_or_create(db, current_user)


@router.patch("/", response_model=UserPreferencesResponse)
async def update_preferences(
    body: UserPreferencesUpdate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Partial update. Empty body is accepted and returns the current row."""
    prefs = _get_or_create(db, current_user)

    changes: dict = {}
    for field, value in body.model_dump(exclude_unset=True).items():
        if field == "quiet_hours" and value is not None:
            # Pydantic returned a QuietHours model; flatten to dict for JSONB.
            value = value if isinstance(value, dict) else value.model_dump()
        if getattr(prefs, field) != value:
            setattr(prefs, field, value)
            changes[field] = value

    if changes:
        prefs.updated_at = datetime.utcnow()
        try:
            log_audit(
                db,
                getattr(current_user, "organization_id", None) or prefs.organization_id,
                current_user.id,
                ACTION_UPDATE,
                "user_preferences",
                resource_id=str(prefs.id),
                ip_address=get_client_ip(request),
                changes=changes,
            )
        except Exception as e:  # pragma: no cover — audit failure should not block
            logger.warning(f"Failed to write audit log for preferences update: {e}")
        db.commit()
        db.refresh(prefs)
        logger.info(
            f"User preferences updated: user_id={current_user.id} "
            f"fields={list(changes.keys())}"
        )

    return prefs
