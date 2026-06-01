"""
CRM Picklists — org-configurable dropdown values.

Replaces hardcoded frontend constants (LEAD_STATUSES, DISPOSITIONS,
LEAD_SOURCES, QUALIFYING_FACTORS, etc.) with per-org, API-driven values.

Endpoints:
  GET    /picklists              — list values for one or more picklists
  POST   /picklists              — create a picklist value
  PATCH  /picklists/{id}         — update a picklist value
  DELETE /picklists/{id}         — deactivate a picklist value
  POST   /picklists/seed         — seed default values for the org (idempotent)
  GET    /picklists/names        — list distinct picklist names for the org
"""

import uuid
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Path, Request
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from .helpers import get_user_or_api_key, get_org_id_for_user, require_role
from app.db.session import get_db
from app.models.crm_models import CRMPicklistValue
from app.models.sqlalchemy_models import User
from app.services.audit_service import log_audit, get_client_ip, ACTION_CREATE, ACTION_UPDATE, ACTION_DELETE
from app.services.cache_service import cache_get, cache_set, cache_delete


# 2026-05-29 Win 3 — Smart seed cache.
#
# Every CRM page mount hits GET /picklists which unconditionally invokes
# seed_org_picklists(). On an already-seeded org, that function does ~150
# rows of DB reads, walks all 19 default picklists, checks renames /
# deactivates / default-flips, and returns without writing anything. At
# Flagler scale this adds ~100ms to every page navigation in the CRM.
#
# Caching strategy: after seed_org_picklists() runs and concludes no
# changes were needed, set a Redis flag "this org's picklists are at
# canonical state" with a 5-minute TTL. Next call short-circuits the
# whole function before touching the DB.
#
# Cache is invalidated explicitly by any picklist mutation route (POST /
# PATCH / DELETE / /seed) so admin edits take effect immediately, and
# implicitly by the TTL so out-of-band DB edits self-heal within 5 min.
_PICKLIST_SEED_FRESH_TTL_SECONDS = 300


def _picklist_seed_fresh_key(org_id: str) -> str:
    return f"crm_picklist_seed_fresh:{org_id}"


def invalidate_picklist_seed_cache(org_id: Optional[str]) -> None:
    """Bust the 'this org is already at canonical state' marker.

    Called by every picklist mutation endpoint. Safe to call with
    org_id=None — turns into a no-op.
    """
    if not org_id:
        return
    try:
        cache_delete(_picklist_seed_fresh_key(org_id))
    except Exception as exc:
        logger.warning(f"[picklists] cache invalidate failed for org {org_id}: {exc}")


router = APIRouter(tags=["CRM - Picklists"])


# =============================================================================
# DEFAULT PICKLIST DEFINITIONS
# =============================================================================

# These are seeded for every new org. is_system=True means the org can rename
# the label but cannot delete the value (it may be referenced in existing data).

DEFAULT_PICKLISTS: dict[str, list[dict]] = {
    "lead_status": [
        # ----- 2026-06-01: default flipped back to `new` (replaces the
        # 2026-05-29 `open` default). Freshly-intaken/created leads land at
        # "New" — the rep hasn't touched them yet — which maps to the new
        # "New" canonical pipeline stage (CANONICAL_PIPELINE_STAGES in
        # opportunities.py). Reps move them to "Needs F/U" once they've
        # attempted contact. `open` is deactivated (kept in the table for
        # historical rows, hidden from the dropdown).
        {"value": "new", "label": "New", "is_default": True, "is_system": True, "color": "bg-blue-500/15 text-blue-300", "metadata_json": None},
        {"value": "open", "label": "Open", "is_active": False, "is_system": True, "color": "bg-cyan-500/15 text-cyan-300", "metadata_json": None},
        {"value": "needs_followup", "label": "Needs F/U", "is_system": True, "color": "bg-yellow-500/15 text-yellow-300", "metadata_json": None},
        {"value": "needs_assessment", "label": "Needs Assessment", "is_system": True, "color": "bg-cyan-500/15 text-cyan-300", "metadata_json": None},
        {"value": "pending_vob", "label": "Pending VOB", "is_system": True, "color": "bg-amber-500/15 text-amber-300", "metadata_json": None},
        {"value": "approved_for_admission", "label": "Approved for Admission", "is_system": True, "color": "bg-emerald-500/15 text-emerald-300", "metadata_json": None},
        {"value": "pending_admit", "label": "Pending Admit", "is_system": True, "color": "bg-blue-500/15 text-blue-300", "metadata_json": None},
        {"value": "rebook", "label": "Rebook", "is_system": True, "color": "bg-purple-500/15 text-purple-300", "metadata_json": None},
        {"value": "admitted", "label": "Admitted", "is_system": True, "color": "bg-emerald-600/20 text-emerald-200", "metadata_json": None},
        {"value": "referred_out", "label": "Referred Out", "is_system": True, "color": "bg-violet-500/15 text-violet-300", "metadata_json": None},
        {"value": "long_term_follow_up", "label": "Long Term Follow Up", "is_system": True, "color": "bg-teal-500/15 text-teal-300", "metadata_json": None},
        {"value": "closed", "label": "Closed", "is_system": True, "color": "bg-slate-500/15 text-slate-300", "metadata_json": None},
        # ----- Legacy stages kept active for backward compat with existing data. ---
        # These pre-date the F9 canonical list. Orgs can deactivate them via
        # CRMSettings if they don't use them. Migration 219 backfills the new
        # values above into all existing orgs.
        # ("new" moved to the top of this list 2026-06-01 — it's the default
        # intake status again.)
        {"value": "contacted", "label": "Contacted", "is_system": True, "color": "bg-indigo-500/15 text-indigo-300", "metadata_json": None},
        {"value": "needs_follow_up", "label": "Needs Follow Up (legacy)", "is_system": False, "color": "bg-amber-500/15 text-amber-300", "metadata_json": None},
        {"value": "ltfu_potential", "label": "LTFU Potential", "is_system": False, "color": "bg-orange-500/15 text-orange-300", "metadata_json": None},
        {"value": "long_term_sober", "label": "Long Term Sober", "is_system": False, "color": "bg-teal-500/15 text-teal-300", "metadata_json": None},
        {"value": "qualified", "label": "Qualified", "is_system": True, "color": "bg-emerald-500/15 text-emerald-300", "metadata_json": None},
        {"value": "vob", "label": "VOB (legacy)", "is_system": True, "color": "bg-purple-500/15 text-purple-300", "metadata_json": None},
        {"value": "lost", "label": "Lost", "is_system": True, "color": "bg-red-500/15 text-red-300", "metadata_json": None},
    ],
    "disposition": [
        # ----- 2026-05-27: client-canonical 17-value disposition list (F9) ---
        # Replaces the prior call-outcome-only set. Drives the Disposition
        # dropdown on Lead Detail. is_default = "needs_followup" so a freshly
        # created lead lands here until a rep changes it.
        {"value": "needs_followup", "label": "Needs F/U", "is_default": True, "is_system": True, "color": None, "metadata_json": None},
        {"value": "needs_assessment", "label": "Needs Assessment", "is_system": True, "color": None, "metadata_json": None},
        {"value": "pending_vob", "label": "Pending VOB", "is_system": True, "color": None, "metadata_json": None},
        {"value": "approved_for_admission", "label": "Approved for Admission", "is_system": True, "color": None, "metadata_json": None},
        {"value": "pending_admit", "label": "Pending Admit", "is_system": True, "color": None, "metadata_json": None},
        {"value": "rebook", "label": "Rebook", "is_system": True, "color": None, "metadata_json": None},
        {"value": "admitted", "label": "Admitted", "is_system": True, "color": None, "metadata_json": None},
        {"value": "referred_out", "label": "Referred Out", "is_system": True, "color": None, "metadata_json": None},
        {"value": "long_term_follow_up", "label": "Long Term Follow Up", "is_system": True, "color": None, "metadata_json": None},
        {"value": "do_not_call", "label": "Do not call", "is_system": True, "color": None, "metadata_json": None},
        {"value": "waiting_on_direction", "label": "Waiting On Direction", "is_system": True, "color": None, "metadata_json": None},
        {"value": "clinically_denied", "label": "Clinically/Medically Denied", "is_system": True, "color": None, "metadata_json": None},
        {"value": "financially_declined", "label": "Financially Declined", "is_system": True, "color": None, "metadata_json": None},
        {"value": "no_coverage", "label": "No Coverage/State Insurance", "is_system": True, "color": None, "metadata_json": None},
        {"value": "unqualified", "label": "Unqualified", "is_system": True, "color": None, "metadata_json": None},
        {"value": "dwa", "label": "DWA", "is_system": True, "color": None, "metadata_json": None},
        {"value": "mhs_facility_call", "label": "MHS Facility Call", "is_system": True, "color": None, "metadata_json": None},
    ],
    "lead_source": [
        {"value": "manual", "label": "Manual Entry", "is_default": True, "is_system": False, "color": None, "metadata_json": None},
        {"value": "referral", "label": "Referral", "is_system": False, "color": None, "metadata_json": None},
        {"value": "phone_call", "label": "Phone Call", "is_system": False, "color": None, "metadata_json": None},
        {"value": "walk_in", "label": "Walk-In", "is_system": False, "color": None, "metadata_json": None},
        {"value": "website", "label": "Website Form", "is_system": False, "color": None, "metadata_json": None},
        {"value": "social_media", "label": "Social Media", "is_system": False, "color": None, "metadata_json": None},
        {"value": "google_ads", "label": "Google Ads", "is_system": True, "color": None, "metadata_json": None},
        {"value": "meta_ads", "label": "Meta/Facebook Ads", "is_system": True, "color": None, "metadata_json": None},
        {"value": "other", "label": "Other", "is_system": False, "color": None, "metadata_json": None},
    ],
    "qualifying_factor": [
        {"value": "calling_for_self", "label": "Calling for Self", "is_system": False, "color": None, "metadata_json": None},
        {"value": "calling_for_loved_one", "label": "Calling for Loved One", "is_system": False, "color": None, "metadata_json": None},
        {"value": "wants_inpatient", "label": "Wants Inpatient", "is_system": False, "color": None, "metadata_json": None},
        {"value": "wants_outpatient", "label": "Wants Outpatient", "is_system": False, "color": None, "metadata_json": None},
        {"value": "wants_local", "label": "Wants Local", "is_system": False, "color": None, "metadata_json": None},
        {"value": "insurance_through_employer", "label": "Insurance through Employer", "is_system": False, "color": None, "metadata_json": None},
        {"value": "insurance_through_marketplace", "label": "Insurance through Marketplace", "is_system": False, "color": None, "metadata_json": None},
        {"value": "insurance_through_medicaid", "label": "Insurance through Medicaid", "is_system": False, "color": None, "metadata_json": None},
        {"value": "insurance_through_medicare", "label": "Insurance through Medicare", "is_system": False, "color": None, "metadata_json": None},
        {"value": "self_pay", "label": "Self-Pay", "is_system": False, "color": None, "metadata_json": None},
        {"value": "needs_detox", "label": "Needs Detox", "is_system": False, "color": None, "metadata_json": None},
        {"value": "needs_mental_health", "label": "Needs Mental Health", "is_system": False, "color": None, "metadata_json": None},
        {"value": "needs_dual_diagnosis", "label": "Needs Dual Diagnosis", "is_system": False, "color": None, "metadata_json": None},
    ],
    "nurture_stage": [
        {"value": "cold", "label": "Cold", "is_default": True, "is_system": True, "color": "bg-blue-500/15 text-blue-300", "metadata_json": None},
        {"value": "warm", "label": "Warm", "is_system": True, "color": "bg-amber-500/15 text-amber-300", "metadata_json": None},
        {"value": "engaged", "label": "Engaged", "is_system": True, "color": "bg-emerald-500/15 text-emerald-300", "metadata_json": None},
        {"value": "re_engagement", "label": "Re-engagement", "is_system": False, "color": "bg-purple-500/15 text-purple-300", "metadata_json": None},
        {"value": "do_not_contact", "label": "Do Not Contact", "is_system": True, "color": "bg-red-500/15 text-red-300", "metadata_json": None},
    ],
    "pipeline_stage": [
        # 2026-06-01: "New" added as the first pipeline stage. Maps to the
        # `new` lead_status (freshly-intaken, unworked). is_default moved here
        # from pending_vob so the kanban/picklist surface matches the canonical
        # stepper (CANONICAL_PIPELINE_STAGES in opportunities.py).
        {"value": "new", "label": "New", "is_default": True, "is_system": True,
         "color": "bg-blue-500/15 text-blue-300 border-blue-500/30",
         "metadata_json": {"maps_to_status": "new", "probability": 5, "border_color": "border-blue-500/30"}},
        {"value": "pending_vob", "label": "Pending VOB", "is_system": True,
         "color": "bg-amber-500/15 text-amber-300 border-amber-500/30",
         "metadata_json": {"maps_to_status": "pending_vob", "probability": 10, "border_color": "border-amber-500/30"}},
        {"value": "needs_assessment", "label": "Needs Assessment", "is_system": True,
         "color": "bg-cyan-500/15 text-cyan-300 border-cyan-500/30",
         "metadata_json": {"maps_to_status": "contacted", "probability": 20, "border_color": "border-cyan-500/30"}},
        {"value": "approved_to_admit", "label": "Approved to Admit", "is_system": True,
         "color": "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
         "metadata_json": {"maps_to_status": "vob_verified", "probability": 50, "border_color": "border-emerald-500/30"}},
        {"value": "rebook", "label": "Rebook", "is_system": False,
         "color": "bg-purple-500/15 text-purple-300 border-purple-500/30",
         "metadata_json": {"maps_to_status": "follow_up", "probability": 30, "border_color": "border-purple-500/30"}},
        {"value": "pending_admit", "label": "Pending Admit", "is_system": True,
         "color": "bg-blue-500/15 text-blue-300 border-blue-500/30",
         "metadata_json": {"maps_to_status": "qualified", "probability": 70, "border_color": "border-blue-500/30"}},
        {"value": "admitted", "label": "Admitted", "is_system": True,
         "color": "bg-emerald-600/20 text-emerald-200 border-emerald-600/30",
         "metadata_json": {"maps_to_status": "admitted", "probability": 100, "is_closed": True, "is_won": True, "border_color": "border-emerald-600/30"}},
        {"value": "long_term_follow_up", "label": "Long Term Follow Up", "is_system": True,
         "color": "bg-teal-500/15 text-teal-300 border-teal-500/30",
         "metadata_json": {"maps_to_status": "long_term_follow_up", "probability": 100, "is_closed": True, "border_color": "border-teal-500/30"}},
    ],
    "referral_source": [
        {"value": "family", "label": "Family Member", "is_system": False, "color": None, "metadata_json": None},
        {"value": "friend", "label": "Friend", "is_system": False, "color": None, "metadata_json": None},
        {"value": "therapist", "label": "Therapist / Counselor", "is_system": False, "color": None, "metadata_json": None},
        {"value": "doctor", "label": "Doctor / Physician", "is_system": False, "color": None, "metadata_json": None},
        {"value": "hospital", "label": "Hospital / ER", "is_system": False, "color": None, "metadata_json": None},
        {"value": "alumni", "label": "Alumni", "is_system": False, "color": None, "metadata_json": None},
        {"value": "insurance", "label": "Insurance Company", "is_system": False, "color": None, "metadata_json": None},
        {"value": "other_facility", "label": "Other Treatment Facility", "is_system": False, "color": None, "metadata_json": None},
        {"value": "online", "label": "Online / Website", "is_system": False, "color": None, "metadata_json": None},
        {"value": "other", "label": "Other", "is_system": False, "color": None, "metadata_json": None},
    ],
    "alumni_stage": [
        {"value": "active", "label": "Active Alumni", "is_system": False, "color": None, "metadata_json": None},
        {"value": "engaged", "label": "Engaged", "is_system": False, "color": None, "metadata_json": None},
        {"value": "at_risk", "label": "At Risk", "is_system": False, "color": None, "metadata_json": None},
        {"value": "lost_contact", "label": "Lost Contact", "is_system": False, "color": None, "metadata_json": None},
        {"value": "readmitted", "label": "Readmitted", "is_system": False, "color": None, "metadata_json": None},
    ],
    # ---------------------------------------------------------------------
    # Bundle 4 additions — categories the frontend was hardcoding inline.
    # Values mirror the existing UI strings exactly so we don't have to
    # translate between picklist key and tab label anywhere in the SPA.
    # ---------------------------------------------------------------------
    "vob_priority": [
        {"value": "low", "label": "Low", "is_system": False, "color": "bg-slate-500/15 text-slate-300", "metadata_json": None},
        {"value": "normal", "label": "Normal", "is_default": True, "is_system": True, "color": "bg-blue-500/15 text-blue-300", "metadata_json": None},
        {"value": "high", "label": "High", "is_system": False, "color": "bg-amber-500/15 text-amber-300", "metadata_json": None},
        {"value": "urgent", "label": "Urgent", "is_system": False, "color": "bg-red-500/15 text-red-300", "metadata_json": None},
    ],
    "vob_status": [
        # Values mirror the VOB Queue tab labels in the SPA. is_system=True
        # everywhere because the 6-stage state machine in
        # app/services/vob_status_service.py refers to these by value.
        {"value": "sent", "label": "Sent", "is_default": True, "is_system": True, "color": "bg-blue-500/15 text-blue-300", "metadata_json": None},
        {"value": "in_progress", "label": "In Progress", "is_system": True, "color": "bg-cyan-500/15 text-cyan-300", "metadata_json": None},
        {"value": "pending_approval", "label": "Pending Approval", "is_system": True, "color": "bg-amber-500/15 text-amber-300", "metadata_json": None},
        {"value": "approved", "label": "Approved", "is_system": True, "color": "bg-emerald-500/15 text-emerald-300", "metadata_json": None},
        {"value": "approved_with_funds", "label": "Approved w/ Funds", "is_system": True, "color": "bg-emerald-600/20 text-emerald-200", "metadata_json": None},
        {"value": "denied", "label": "Denied", "is_system": True, "color": "bg-red-500/15 text-red-300", "metadata_json": None},
        {"value": "expired", "label": "Expired", "is_system": True, "color": "bg-slate-500/15 text-slate-300", "metadata_json": None},
    ],
    "insurance_picklist": [
        # US payer-type set. Mirrors the categories in
        # app/services/insurance_normalizer.py so the picklist value and
        # the normalizer's plan-type bucket match.
        {"value": "hmo", "label": "HMO", "is_system": True, "color": None, "metadata_json": None},
        {"value": "ppo", "label": "PPO", "is_system": True, "color": None, "metadata_json": None},
        {"value": "epo", "label": "EPO", "is_system": True, "color": None, "metadata_json": None},
        {"value": "pos", "label": "POS", "is_system": True, "color": None, "metadata_json": None},
        {"value": "hmo_pos", "label": "HMO-POS", "is_system": True, "color": None, "metadata_json": None},
        {"value": "indemnity", "label": "Indemnity", "is_system": True, "color": None, "metadata_json": None},
        {"value": "medicare", "label": "Medicare", "is_system": True, "color": None, "metadata_json": None},
        {"value": "medicaid", "label": "Medicaid", "is_system": True, "color": None, "metadata_json": None},
        {"value": "tricare", "label": "Tricare", "is_system": True, "color": None, "metadata_json": None},
        {"value": "self_pay", "label": "Self-Pay", "is_system": True, "color": None, "metadata_json": None},
    ],
    "willing_to_travel": [
        # 3-state on purpose — "unknown" is clinically distinct from "no"
        # (rep hasn't asked vs. patient refused). Matches the underlying
        # String(20) column in crm_enhancement (sqlalchemy_models.py:439).
        {"value": "yes", "label": "Yes", "is_system": True, "color": "bg-emerald-500/15 text-emerald-300", "metadata_json": None},
        {"value": "no", "label": "No", "is_system": True, "color": "bg-red-500/15 text-red-300", "metadata_json": None},
        {"value": "unknown", "label": "Unknown", "is_default": True, "is_system": True, "color": "bg-slate-500/15 text-slate-300", "metadata_json": None},
    ],
    # ---------------------------------------------------------------------
    # F10 Manager-section picklists (added 2026-05-27)
    # Backing columns added in migration 220.
    # ---------------------------------------------------------------------
    # vob_approval — Flagler 2026-05-28 testing feedback (Issue 15) expanded
    # the option set from 3 to 6. Order below is the display order requested by
    # the tester: Approved / Pending / Approved with Funds / Soft Check Approval
    # / Denied / Needs Info. Pending remains the default for new VOBs.
    # `vob_approval` is included in _RESEED_REORDERS so existing org rows get
    # their display_order rewritten on re-seed (otherwise Flagler's existing
    # 3 rows would keep their old positions and the 3 new ones append at the
    # end, breaking the requested order).
    "vob_approval": [
        {"value": "approved", "label": "Approved", "is_system": True, "color": "bg-emerald-500/15 text-emerald-300", "metadata_json": None},
        {"value": "pending", "label": "Pending", "is_default": True, "is_system": True, "color": "bg-amber-500/15 text-amber-300", "metadata_json": None},
        {"value": "approved_with_funds", "label": "Approved with Funds", "is_system": True, "color": "bg-emerald-500/15 text-emerald-300", "metadata_json": None},
        {"value": "soft_check_approval", "label": "Soft Check Approval", "is_system": True, "color": "bg-cyan-500/15 text-cyan-300", "metadata_json": None},
        {"value": "denied", "label": "Denied", "is_system": True, "color": "bg-red-500/15 text-red-300", "metadata_json": None},
        {"value": "needs_info", "label": "Needs Info", "is_system": True, "color": "bg-violet-500/15 text-violet-300", "metadata_json": None},
    ],
    "pa_approval_status": [
        {"value": "pending", "label": "Pending Review", "is_default": True, "is_system": True, "color": "bg-amber-500/15 text-amber-300", "metadata_json": None},
        {"value": "approved", "label": "Approved", "is_system": True, "color": "bg-emerald-500/15 text-emerald-300", "metadata_json": None},
        {"value": "denied", "label": "Denied", "is_system": True, "color": "bg-red-500/15 text-red-300", "metadata_json": None},
    ],
    "program": [
        {"value": "detox", "label": "Detox", "is_system": True, "color": None, "metadata_json": None},
        {"value": "residential", "label": "Residential", "is_system": True, "color": None, "metadata_json": None},
        {"value": "php", "label": "PHP", "is_system": True, "color": None, "metadata_json": None},
        {"value": "iop", "label": "IOP", "is_system": True, "color": None, "metadata_json": None},
        {"value": "op", "label": "OP", "is_system": True, "color": None, "metadata_json": None},
    ],
    "file_priority": [
        {"value": "high", "label": "High", "is_system": True, "color": "bg-red-500/15 text-red-300", "metadata_json": None},
        {"value": "medium", "label": "Medium", "is_default": True, "is_system": True, "color": "bg-amber-500/15 text-amber-300", "metadata_json": None},
        {"value": "low", "label": "Low", "is_system": True, "color": "bg-slate-500/15 text-slate-300", "metadata_json": None},
    ],
}


# =============================================================================
# SCHEMAS
# =============================================================================

class PicklistValueResponse(BaseModel):
    id: str
    picklist_name: str
    value: str
    label: str
    display_order: int
    color: Optional[str] = None
    is_default: bool
    is_active: bool
    is_system: bool
    metadata_json: Optional[dict] = None

    class Config:
        from_attributes = True


class PicklistValueCreate(BaseModel):
    picklist_name: str = Field(..., min_length=1, max_length=50, pattern="^[a-z][a-z0-9_]*$")
    value: str = Field(..., min_length=1, max_length=100, pattern="^[a-z][a-z0-9_]*$")
    label: str = Field(..., min_length=1, max_length=255)
    display_order: int = Field(default=0)
    color: Optional[str] = None
    is_default: bool = False
    is_system: bool = False
    metadata_json: Optional[dict] = None


class PicklistValueUpdate(BaseModel):
    label: Optional[str] = Field(None, min_length=1, max_length=255)
    display_order: Optional[int] = None
    color: Optional[str] = None
    is_default: Optional[bool] = None
    is_active: Optional[bool] = None
    metadata_json: Optional[dict] = None


class PicklistBulkResponse(BaseModel):
    """Response for GET /picklists — grouped by picklist_name."""
    picklists: dict[str, list[PicklistValueResponse]]


# =============================================================================
# SEED HELPER
# =============================================================================

def seed_org_picklists(db: Session, org_id: str) -> int:
    """Seed default picklist values for an org. Idempotent — skips existing values.

    Also upgrades pipeline_stage picklists for existing orgs:
    - Deactivates stages no longer in DEFAULT_PICKLISTS
    - Renames stages whose value key changed (pending_transport → pending_admit)
    - Inserts new stages that don't exist yet

    Picklists in _RESEED_REORDERS (pipeline_stage, vob_approval) additionally
    have their existing rows' display_order rewritten from the canonical seed
    position. Used when the seed order is load-bearing for UI ordering.

    Returns the number of new values inserted.

    Short-circuit (2026-05-29 Win 3): if Redis says this org is already at
    canonical state (set 5 min ago after a no-op run), we skip every DB
    read and return 0. Any picklist mutation route invalidates this flag
    so admin edits take effect immediately.
    """
    if cache_get(_picklist_seed_fresh_key(org_id)) is not None:
        return 0

    existing = (
        db.query(CRMPicklistValue)
        .filter(CRMPicklistValue.organization_id == org_id)
        .all()
    )
    existing_keys = {(r.picklist_name, r.value) for r in existing}
    existing_by_key = {(r.picklist_name, r.value): r for r in existing}

    # --- Upgrade pipeline_stage for existing orgs ---
    # Rename old value keys to new ones (preserves the row, updates value + label)
    _PIPELINE_RENAMES = {
        "pending_transport": "pending_admit",  # value key rename
        "closed_won": "admitted",              # old "Closed Won" → "Admitted"
        "closed": "long_term_follow_up",       # old "Closed" → "Long Term Follow Up"
    }
    # Old pipeline_stage values to deactivate (removed from the stage list)
    _PIPELINE_DEACTIVATE = {"waiting_on", "already_in_tx", "spanish_only"}

    # ----- 2026-05-27: client canonical disposition set (F9). Previous
    # call-outcome defaults are removed from the active dropdown. They stay
    # in the table for historical data continuity but is_active=False so they
    # don't appear in the dropdown. The new 17-value set is the active list.
    _DISPOSITION_DEACTIVATE = {
        "no_answer", "left_voicemail", "contacted", "callback_scheduled",
        "not_interested", "wrong_number", "not_qualified", "spam",
        "duplicate", "insurance_issue", "qualified", "appointment_set",
    }

    # ----- 2026-06-01: lead_status default flip back to `new` ---
    # Reverses the 2026-05-29 `open` flip. Freshly imported/created prospects
    # should land at "New" (rep hasn't touched yet) which maps to the new
    # "New" canonical pipeline stage. Reps move them to "Needs F/U" once
    # they've attempted contact. Applied to existing orgs (not just on first
    # seed) so they pick it up on the next lazy-seed without a manual call.
    # Format is (new_default, old_default).
    _LEAD_STATUS_DEFAULT_FLIP = ("new", "open")
    # lead_status values to deactivate — `open` is replaced by `new` as the
    # intake default and hidden from the dropdown (kept in the table for the
    # rows still at that value until the 232 backfill rewrites them).
    _LEAD_STATUS_DEACTIVATE = {"open"}

    for old_val, new_val in _PIPELINE_RENAMES.items():
        old_key = ("pipeline_stage", old_val)
        new_key = ("pipeline_stage", new_val)
        if old_key in existing_by_key and new_key not in existing_by_key:
            row = existing_by_key[old_key]
            # Find the new definition to pull label/color/metadata
            new_def = next(
                (d for d in DEFAULT_PICKLISTS.get("pipeline_stage", []) if d["value"] == new_val),
                None,
            )
            if new_def:
                row.value = new_val
                row.label = new_def["label"]
                row.color = new_def.get("color")
                row.metadata_json = new_def.get("metadata_json")
                row.is_system = new_def.get("is_system", False)
                row.is_active = True
                # Update lookup maps so the insert loop doesn't re-insert
                existing_keys.discard(old_key)
                existing_keys.add(new_key)
                existing_by_key[new_key] = row
                logger.info(f"Renamed pipeline_stage '{old_val}' → '{new_val}' for org {org_id}")

    for deactivate_val in _PIPELINE_DEACTIVATE:
        key = ("pipeline_stage", deactivate_val)
        if key in existing_by_key:
            row = existing_by_key[key]
            if row.is_active:
                row.is_active = False
                logger.info(f"Deactivated pipeline_stage '{deactivate_val}' for org {org_id}")

    # ----- Deactivate legacy disposition values (replaced by F9 canonical set) ---
    for deactivate_val in _DISPOSITION_DEACTIVATE:
        key = ("disposition", deactivate_val)
        if key in existing_by_key:
            row = existing_by_key[key]
            if row.is_active:
                row.is_active = False
                logger.info(f"Deactivated disposition '{deactivate_val}' for org {org_id}")

    # ----- Deactivate `open` lead_status (replaced by `new` default 2026-06-01) ---
    # Hidden from the dropdown so reps can't pick it; existing rows at this
    # value are rewritten to `new` by migration 232.
    for deactivate_val in _LEAD_STATUS_DEACTIVATE:
        key = ("lead_status", deactivate_val)
        if key in existing_by_key:
            row = existing_by_key[key]
            if row.is_active:
                row.is_active = False
                logger.info(f"Deactivated lead_status '{deactivate_val}' for org {org_id}")

    # ----- Flip lead_status default new <- open (2026-06-01) ---
    # Only flips if the current default is the old value — orgs that already
    # picked a different default (manual admin override) are left alone.
    new_default, old_default = _LEAD_STATUS_DEFAULT_FLIP
    new_row = existing_by_key.get(("lead_status", new_default))
    old_row = existing_by_key.get(("lead_status", old_default))
    if new_row and old_row and old_row.is_default and not new_row.is_default:
        old_row.is_default = False
        new_row.is_default = True
        logger.info(
            f"Flipped lead_status default from '{old_default}' to '{new_default}' for org {org_id}"
        )

    # --- Insert missing values for all picklists ---
    # Picklists in _RESEED_REORDERS get their existing rows' display_order
    # rewritten on every re-seed. Without this, new values appended to
    # DEFAULT_PICKLISTS land at the end of the org's dropdown regardless of
    # their intended position. Used when the canonical seed order is
    # load-bearing (pipeline_stage drives kanban columns; vob_approval was
    # reordered by Flagler client feedback 2026-05-28).
    _RESEED_REORDERS = {"pipeline_stage", "vob_approval", "lead_status"}
    inserted = 0
    for picklist_name, values in DEFAULT_PICKLISTS.items():
        for i, item in enumerate(values):
            key = (picklist_name, item["value"])
            if key in existing_keys:
                # Update display_order, color, metadata for existing rows
                # so re-seeding also fixes ordering and styling.
                if picklist_name in _RESEED_REORDERS:
                    row = existing_by_key.get(key)
                    if row:
                        row.display_order = i * 10
                        row.color = item.get("color")
                        row.metadata_json = item.get("metadata_json")
                        row.is_active = True
                continue
            db.add(CRMPicklistValue(
                id=str(uuid.uuid4()),
                organization_id=org_id,
                picklist_name=picklist_name,
                value=item["value"],
                label=item["label"],
                display_order=i * 10,
                color=item.get("color"),
                is_default=item.get("is_default", False),
                is_active=True,
                is_system=item.get("is_system", False),
                metadata_json=item.get("metadata_json"),
            ))
            inserted += 1

    if inserted or db.dirty:
        db.commit()
        logger.info(f"Seeded {inserted} new picklist values for org {org_id} (+ pipeline upgrades)")
    else:
        # Nothing changed — mark this org "fresh" so the next 5 minutes
        # of GET /picklists requests skip the whole seed pass. Any
        # mutation route (POST/PATCH/DELETE/seed) calls
        # invalidate_picklist_seed_cache() to bust this immediately.
        try:
            cache_set(
                _picklist_seed_fresh_key(org_id),
                "1",
                ttl_seconds=_PICKLIST_SEED_FRESH_TTL_SECONDS,
            )
        except Exception as exc:
            logger.warning(f"[picklists] cache write failed for org {org_id}: {exc}")

    return inserted


# =============================================================================
# ENDPOINTS
# =============================================================================

@router.get("/picklists", response_model=PicklistBulkResponse)
async def list_picklist_values(
    request: Request,
    names: Optional[str] = Query(None, description="Comma-separated picklist names to fetch"),
    include_inactive: bool = Query(False),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """List picklist values for the org, optionally filtered by picklist name(s).

    Returns values grouped by picklist_name, ordered by display_order.
    Pass ?names=disposition,lead_status to fetch specific picklists.
    """
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        return PicklistBulkResponse(picklists={})

    # Lazy seed/upgrade: ensures new orgs get defaults and existing orgs
    # pick up pipeline_stage renames (e.g. closed_won → admitted) without
    # requiring a manual POST /picklists/seed call.
    seed_org_picklists(db, org_id)

    query = db.query(CRMPicklistValue).filter(
        CRMPicklistValue.organization_id == org_id,
    )

    if names:
        name_list = [n.strip() for n in names.split(",") if n.strip()]
        if name_list:
            query = query.filter(CRMPicklistValue.picklist_name.in_(name_list))

    if not include_inactive:
        query = query.filter(CRMPicklistValue.is_active == True)

    rows = query.order_by(CRMPicklistValue.picklist_name, CRMPicklistValue.display_order).all()

    grouped: dict[str, list] = {}
    for row in rows:
        grouped.setdefault(row.picklist_name, []).append(PicklistValueResponse.model_validate(row))

    return PicklistBulkResponse(picklists=grouped)


@router.get("/picklists/names", response_model=List[str])
async def list_picklist_names(
    request: Request,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """List distinct picklist names that exist for this org."""
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        return []

    rows = (
        db.query(CRMPicklistValue.picklist_name)
        .filter(CRMPicklistValue.organization_id == org_id)
        .distinct()
        .order_by(CRMPicklistValue.picklist_name)
        .all()
    )
    return [r.picklist_name for r in rows]


class FacilityOptionResponse(BaseModel):
    """Slim shape for facility dropdowns. `value` is the slug used in
    crm_enhancement.facility_name; `label` is the display name."""
    value: str
    label: str


@router.get("/picklists/facility-options", response_model=List[FacilityOptionResponse])
async def list_facility_options(
    request: Request,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Org-scoped facility list, formatted as picklist-shaped options.

    Sourced from the `facilities` table rather than `crm_picklist_values`
    because facilities are a first-class entity per the FacilityRegistry
    architecture (CLAUDE.md memory + facility_registry.py): seeding the
    list into the picklist table would drift on every facility add/remove.

    Returns active facilities only, alphabetized by display name. The
    `value` field uses the facility name verbatim — matches how
    crm_enhancement.facility_name is written today, so existing rows
    round-trip through the dropdown without a migration. SaaS admins
    can still manage display names via the Facility CRUD endpoints; the
    label updates here on next page load.
    """
    from app.models.sqlalchemy_models import Facility

    org_id = get_org_id_for_user(user, db)
    if not org_id:
        return []

    rows = (
        db.query(Facility.name)
        .filter(
            Facility.organization_id == org_id,
            Facility.is_active == True,  # noqa: E712 — SQLAlchemy idiom
        )
        .order_by(Facility.name.asc())
        .all()
    )
    return [FacilityOptionResponse(value=name, label=name) for (name,) in rows]


@router.post("/picklists", response_model=PicklistValueResponse, status_code=201)
async def create_picklist_value(
    request: Request,
    data: PicklistValueCreate,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Create a new picklist value for the org."""
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        raise HTTPException(status_code=403, detail="Organization required")
    require_role(user, org_id, app_db, 'admin', capability='crm.picklist.manage')  # RBAC: picklist changes require admin

    existing = db.query(CRMPicklistValue).filter(
        CRMPicklistValue.organization_id == org_id,
        CRMPicklistValue.picklist_name == data.picklist_name,
        CRMPicklistValue.value == data.value,
    ).first()
    if existing:
        raise HTTPException(status_code=409, detail=f"Value '{data.value}' already exists in picklist '{data.picklist_name}'")

    # If this is marked as default, unset any existing default in same picklist
    if data.is_default:
        db.query(CRMPicklistValue).filter(
            CRMPicklistValue.organization_id == org_id,
            CRMPicklistValue.picklist_name == data.picklist_name,
            CRMPicklistValue.is_default == True,
        ).update({"is_default": False})

    row = CRMPicklistValue(
        id=str(uuid.uuid4()),
        organization_id=org_id,
        picklist_name=data.picklist_name,
        value=data.value,
        label=data.label,
        display_order=data.display_order,
        color=data.color,
        is_default=data.is_default,
        is_active=True,
        is_system=data.is_system,
        metadata_json=data.metadata_json,
    )
    db.add(row)
    db.commit()
    db.refresh(row)

    # Bust the "this org is at canonical state" cache so the next GET
    # /picklists re-reads from DB and picks up this new value.
    invalidate_picklist_seed_cache(org_id)

    log_audit(db, org_id, user.id if user else None,
              ACTION_CREATE, "picklist_value", resource_id=row.id,
              ip_address=get_client_ip(request),
              changes={"picklist_name": data.picklist_name, "value": data.value})

    return row


@router.patch("/picklists/{picklist_id}", response_model=PicklistValueResponse)
async def update_picklist_value(
    request: Request,
    picklist_id: str = Path(...),
    data: PicklistValueUpdate = ...,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Update a picklist value. System values can be relabeled but not deactivated."""
    org_id = get_org_id_for_user(user, app_db)

    row = db.query(CRMPicklistValue).filter(CRMPicklistValue.id == picklist_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Picklist value not found")
    if org_id and row.organization_id != org_id:
        raise HTTPException(status_code=403, detail="Access denied")

    # System values cannot be deactivated
    if row.is_system and data.is_active is False:
        raise HTTPException(status_code=422, detail="System picklist values cannot be deactivated")

    changes = {}
    if data.label is not None:
        changes["label"] = {"from": row.label, "to": data.label}
        row.label = data.label
    if data.display_order is not None:
        row.display_order = data.display_order
    if data.color is not None:
        row.color = data.color
    if data.is_active is not None:
        row.is_active = data.is_active
    if data.metadata_json is not None:
        row.metadata_json = data.metadata_json
    if data.is_default is not None:
        if data.is_default:
            # Unset other defaults in same picklist
            db.query(CRMPicklistValue).filter(
                CRMPicklistValue.organization_id == row.organization_id,
                CRMPicklistValue.picklist_name == row.picklist_name,
                CRMPicklistValue.is_default == True,
                CRMPicklistValue.id != row.id,
            ).update({"is_default": False})
        row.is_default = data.is_default

    row.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(row)

    # Bust the seed-fresh cache so the next GET picks up the new state.
    invalidate_picklist_seed_cache(row.organization_id)

    if changes:
        log_audit(db, org_id, user.id if user else None,
                  ACTION_UPDATE, "picklist_value", resource_id=row.id,
                  ip_address=get_client_ip(request), changes=changes)

    return row


@router.delete("/picklists/{picklist_id}", status_code=204)
async def delete_picklist_value(
    request: Request,
    picklist_id: str = Path(...),
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Deactivate a picklist value. System values cannot be deleted."""
    org_id = get_org_id_for_user(user, app_db)

    row = db.query(CRMPicklistValue).filter(CRMPicklistValue.id == picklist_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Picklist value not found")
    if org_id and row.organization_id != org_id:
        raise HTTPException(status_code=403, detail="Access denied")
    if row.is_system:
        raise HTTPException(status_code=422, detail="System picklist values cannot be deleted")

    row.is_active = False
    row.updated_at = datetime.utcnow()
    db.commit()

    # Deactivation counts as a state change — invalidate seed-fresh cache.
    invalidate_picklist_seed_cache(row.organization_id)

    log_audit(db, org_id, user.id if user else None,
              ACTION_DELETE, "picklist_value", resource_id=row.id,
              ip_address=get_client_ip(request))


@router.post("/picklists/seed", response_model=dict)
async def seed_picklists(
    request: Request,
    app_db: Session = Depends(get_db),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_user_or_api_key),
):
    """Seed default picklist values for the org. Idempotent — skips existing values."""
    org_id = get_org_id_for_user(user, app_db)
    if not org_id:
        raise HTTPException(status_code=403, detail="Organization required")

    # Force a fresh seed run — bypass the seed-fresh cache. After this
    # explicit /seed call the function will re-mark fresh if no changes
    # were needed, but right now we want it to actually run.
    invalidate_picklist_seed_cache(org_id)
    count = seed_org_picklists(db, org_id)
    return {"seeded": count, "organization_id": org_id}
