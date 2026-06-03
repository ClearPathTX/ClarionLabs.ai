"""Per-org Salesforce stage_name → CRM status mapping.

Reads from `salesforce_stage_mappings` (seeded in migration 226). Per-org
TTL cache (5 min) to avoid re-querying the small mapping table on every
single synced row.

Falls back to the canonical `FALLBACK_STATUS_TO_LABEL`-derived defaults
when an org hasn't been seeded yet. Unknown stages return None — the
sync layer logs a warning and skips the status update for that row
rather than crashing.
"""
from __future__ import annotations

import time
import threading
from typing import Dict, Optional, Tuple

from loguru import logger
from sqlalchemy.orm import Session

from app.models.sqlalchemy_models import SalesforceStageMapping


# Global SF stages that map cleanly to canonical CRM statuses regardless
# of org — used as a fallback when no per-org mapping exists. Sourced
# from FALLBACK_STATUS_TO_LABEL in app/routes/crm/opportunities.py.
_GLOBAL_DEFAULTS: Dict[Tuple[str, str], str] = {
    # ('Opportunity', sf_stage) → crm_status
    ("Opportunity", "Pending VOB"):                  "pending_vob",
    ("Opportunity", "Approved for Admission"):       "approved_for_admission",
    ("Opportunity", "Pending Admit"):                "pending_admit",
    ("Opportunity", "Needs FU"):                     "needs_followup",
    ("Opportunity", "Follow Up Needed"):             "needs_followup",
    ("Opportunity", "Needs Assessment"):             "needs_assessment",
    ("Opportunity", "Needs Follow Up - Ins"):        "needs follow up - insurance",
    ("Opportunity", "Rebook"):                       "rebook",
    ("Opportunity", "Waiting On Direction"):         "needs_followup",
    ("Opportunity", "Referred Out"):                 "referred_out",
    ("Opportunity", "Long Term Follow Up"):          "long_term_follow_up",
    ("Opportunity", "Admitted"):                     "admitted",
    ("Opportunity", "Transfer Successful"):          "admitted",
    ("Opportunity", "Closed Lost"):                  "closed_lost",
    ("Opportunity", "Financially Declined"):         "closed_lost",
    ("Opportunity", "Clinically Denied"):            "closed_lost",
    ("Opportunity", "Medically Denied"):             "closed_lost",
    ("Opportunity", "No Coverage/State Insurance"):  "closed_lost",
    ("Opportunity", "Do not call"):                  "closed_lost",
    ("Opportunity", "No Contact Info"):              "closed_lost",
    ("Opportunity", "Medicare"):                     "closed_lost",
    ("Opportunity", "Spanish only"):                 "closed_lost",
    ("Opportunity", "DWA"):                          "closed_lost",
    ("Opportunity", "Already in tx"):                "closed_lost",

    # ('Lead', sf_stage) → crm_status
    ("Lead", "Open - Not Contacted"):                "new",
    ("Lead", "Open"):                                "new",
    ("Lead", "Working - Contacted"):                 "needs_assessment",
    ("Lead", "Closed - Converted"):                  "qualified",
    ("Lead", "Closed - Not Converted"):              "closed_lost",
    ("Lead", "Unqualified"):                         "closed_lost",
}


# Reverse map: CRM status → preferred SF stage_name for write-back.
# Used by salesforce_writeback when a Clarion user changes status on a
# row that's linked to an SF Opportunity (or Lead). Picks the most
# common/conventional SF stage for that status.
_CRM_TO_SF_OPPORTUNITY: Dict[str, str] = {
    "pending_vob":                  "Pending VOB",
    "approved_for_admission":       "Approved for Admission",
    "pending_admit":                "Pending Admit",
    "needs_followup":               "Needs FU",
    "needs_assessment":             "Needs Assessment",
    "needs follow up - insurance":  "Needs Follow Up - Ins",
    "rebook":                       "Rebook",
    "referred_out":                 "Referred Out",
    "long_term_follow_up":          "Long Term Follow Up",
    "admitted":                     "Admitted",
    "closed_lost":                  "Closed Lost",
}

_CRM_TO_SF_LEAD: Dict[str, str] = {
    "new":              "Open - Not Contacted",
    "needs_followup":   "Open - Not Contacted",
    "needs_assessment": "Working - Contacted",
    "qualified":        "Closed - Converted",
    "closed_lost":      "Closed - Not Converted",
}


# Cache: (org_id, sf_object_type) → (cached_at_epoch, {sf_stage: crm_status})
_CACHE_TTL_SECONDS = 300
_cache: Dict[Tuple[str, str], Tuple[float, Dict[str, str]]] = {}
_cache_lock = threading.Lock()


def _load_org_mappings(db: Session, organization_id: str, sf_object_type: str) -> Dict[str, str]:
    """Load all stage mappings for one org+object_type from the DB."""
    rows = (
        db.query(SalesforceStageMapping)
        .filter(
            SalesforceStageMapping.organization_id == organization_id,
            SalesforceStageMapping.sf_object_type == sf_object_type,
        )
        .all()
    )
    return {r.sf_stage_name: r.crm_status for r in rows}


def _get_cached_mappings(db: Session, organization_id: str, sf_object_type: str) -> Dict[str, str]:
    key = (organization_id, sf_object_type)
    now = time.monotonic()
    with _cache_lock:
        entry = _cache.get(key)
        if entry and (now - entry[0]) < _CACHE_TTL_SECONDS:
            return entry[1]
    # Outside the lock — DB query.
    mappings = _load_org_mappings(db, organization_id, sf_object_type)
    with _cache_lock:
        _cache[key] = (now, mappings)
    return mappings


def map_sf_stage_to_crm_status(
    db: Session,
    organization_id: str,
    sf_object_type: str,  # 'Lead' or 'Opportunity'
    sf_stage_name: Optional[str],
) -> Optional[str]:
    """Resolve SF stage → CRM status for one org.

    Precedence:
      1. Per-org mapping in salesforce_stage_mappings.
      2. Global default (this module's _GLOBAL_DEFAULTS).
      3. None — caller should log + skip the status update.
    """
    if not sf_stage_name:
        return None

    mappings = _get_cached_mappings(db, organization_id, sf_object_type)
    if sf_stage_name in mappings:
        return mappings[sf_stage_name]

    default = _GLOBAL_DEFAULTS.get((sf_object_type, sf_stage_name))
    if default:
        return default

    logger.warning(
        "SF-MAP: no mapping for org={} object={} stage={!r} — skipping status update",
        organization_id, sf_object_type, sf_stage_name,
    )
    return None


def map_crm_status_to_sf_stage(
    crm_status: Optional[str],
    sf_object_type: str,
) -> Optional[str]:
    """Reverse mapping for write-back: CRM status → SF stage_name.

    Returns None if there is no canonical reverse mapping; caller should
    skip the SF update for that field rather than send garbage.
    """
    if not crm_status:
        return None
    key = crm_status.lower()
    if sf_object_type == "Opportunity":
        return _CRM_TO_SF_OPPORTUNITY.get(key)
    if sf_object_type == "Lead":
        return _CRM_TO_SF_LEAD.get(key)
    return None


def invalidate_cache(organization_id: Optional[str] = None) -> None:
    """Drop cached mappings — call after editing salesforce_stage_mappings."""
    with _cache_lock:
        if organization_id is None:
            _cache.clear()
        else:
            for key in list(_cache.keys()):
                if key[0] == organization_id:
                    _cache.pop(key, None)
