"""CRM Opportunities API — leads ARE opportunities.

The Opportunities page displays leads (`crm_enhancement`) in a pipeline view.
"My Opps" = leads where the current user is owner/assigned/creator.

The detail endpoint falls back to leads when no native CRMOpportunity exists.
The create flow uses CreateLeadModal which creates leads directly.

Endpoints:
- GET    /crm/opportunities               list leads as opportunities
- POST   /crm/opportunities               create one manually (native opp)
- GET    /crm/opportunities/{id}          detail (opp or lead fallback)
- PATCH  /crm/opportunities/{id}          update (opp or lead fallback)
- DELETE /crm/opportunities/{id}          soft delete
- POST   /crm/opportunities/{id}/restore  restore soft-deleted
"""

import re
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, Iterable, List, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Query, Path, Request
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy import desc, asc, or_, and_, func
from sqlalchemy.orm import Session, load_only

from .helpers import get_user_or_api_key, get_org_id_for_user, apply_facility_filter, check_facility_access, is_admin_user
from app.db.session import get_db
from app.models.crm_models import CRMContact, CRMListView, CRMOpportunity, CRMPicklistValue, OpportunityContactRole
from app.models.sqlalchemy_models import CRMEnhancement
from app.services.audit_service import (
    log_audit, get_client_ip,
    ACTION_CREATE, ACTION_UPDATE, ACTION_DELETE,
)
from app.services.cache_service import cache_get, cache_set

router = APIRouter(tags=["CRM - Opportunities"])

# Cached-count TTL for the /opportunities/ list query. Counting the
# deduped+filtered set at Flagler scale (~380k rows) takes ~750ms per
# query; reps refire that on every keystroke, page nav, and sort toggle.
# 30 seconds matches the auto-refresh poll cadence so reps feel a
# "+N new" badge within one polling cycle but pagination + filter UX
# doesn't burn 1.5s/req on duplicated counts.
_COUNT_CACHE_TTL_SECONDS = 30


def _opps_count_cache_key(prefix: str, org_id: str, **filters) -> str:
    """Build a stable Redis key for an /opportunities/ count.

    Includes every filter that changes which rows COUNT(*) sees. The
    `prefix` distinguishes raw_total vs deduped total so they don't
    collide. Sort + pagination are NOT included — they don't affect
    the count, only the slice.
    """
    parts = [prefix, org_id]
    for k in sorted(filters.keys()):
        v = filters[k]
        if v is None or v == "" or v is False:
            continue
        parts.append(f"{k}={v}")
    return "opps_count:" + ":".join(parts)


# =============================================================================
# STAGE ↔ STATUS MAPPING
# =============================================================================

# Canonical pipeline stages — always shown in this order on the Seller Hub.
# 2026-05-28: updated to match client F9 wording: "Needs F/U" added as the
# pre-VOB stage; "Approved to Admit" → "Approved for Admission".
# 2026-06-01: "New" prepended as the first stage. Freshly-intaken, unworked
# leads (status new/open) sit on "New"; reps move them to "Needs F/U" once
# they've attempted contact.
CANONICAL_PIPELINE_STAGES = [
    "New",
    "Needs F/U",
    "Needs Assessment",
    "Pending VOB",
    "Approved for Admission",
    "Rebook",
    "Pending Admit",
    "Admitted",
    "Long Term Follow Up",
]

# Stages that the "Hotlist" QuickFilter pill scopes to — active-pipeline
# leads that need a rep working them right now. Defined per 2026-05-28
# Flagler client feedback: excludes Admitted (closed-won) and Long Term
# Follow Up (closed/nurture). The previous pill implementation filtered
# `is_won=True` which is the literal inverse of these — admitted deals,
# not hot leads.
HOTLIST_STAGES = frozenset({
    "Needs F/U",
    "Needs Assessment",
    "Pending VOB",
    "Approved for Admission",
    "Rebook",
    "Pending Admit",
})

# Fallback when no pipeline_stage picklist is configured for the org.
# Maps every known raw status (case-insensitive lookup) → canonical stage label.
#
# 2026-05-28: semantic split per client feedback. Previously every "early
# funnel" status (new/open/attempted contact/engaged/added to dialer) all
# mapped to "Pending VOB", which is misleading — "Pending VOB" should mean
# "insurance info collected, VOB submission in flight", not "exists in the
# pipeline." Now:
#   New                = freshly intaken, rep hasn't touched it yet
#   Needs F/U          = first-contact attempts made but not yet successful
#   Needs Assessment   = rep is actively working the lead, collecting clinical info
#   Pending VOB        = info collected, VOB submission in flight, awaiting verification
#
# 2026-06-01: split "New" out of "Needs F/U". `new`/`open` (untouched intake)
# now map to the new "New" stage. Statuses that imply a contact attempt has
# happened (needs_followup, attempted contact, added to dialer, missed call)
# stay on "Needs F/U".
FALLBACK_STATUS_TO_LABEL = {
    # New — freshly intaken, rep hasn't worked it yet
    "new": "New",
    "open": "New",
    # Needs F/U — first-contact attempt made but not yet successful
    "needs_followup": "Needs F/U",
    "needs follow up": "Needs F/U",
    "attempted contact": "Needs F/U",
    "added to dialer": "Needs F/U",
    "missed call": "Needs F/U",
    # Needs Assessment — rep is actively working the lead
    "contacted": "Needs Assessment",
    "needs_assessment": "Needs Assessment",
    "needs assessment": "Needs Assessment",
    "engaged": "Needs Assessment",
    "needs follow up - insurance": "Needs Assessment",
    "needs follow up - private pay": "Needs Assessment",
    "working": "Needs Assessment",
    "working - contacted": "Needs Assessment",
    "in progress": "Needs Assessment",
    # `qualified` is the canonical Salesforce Lead status meaning "passed
    # initial screening, ready to be worked." It is NOT "ready to admit"
    # despite the word feeling close. Flagler had 39,517 qualified leads
    # all rendering as 'Pending Admit' because of this — the exact symptom
    # Michelle reported on 2026-05-28. Mapping here so any org without an
    # explicit picklist override gets the sensible default.
    "qualified": "Needs Assessment",
    # Pending VOB — insurance info collected, VOB submission in flight
    "pending_vob": "Pending VOB",
    "needs ins info": "Pending VOB",
    # Approved for Admission (matches client F9 wording — was "Approved to Admit")
    "vob_verified": "Approved for Admission",
    "approved_to_admit": "Approved for Admission",
    "approved_for_admission": "Approved for Admission",
    "approved for admission": "Approved for Admission",
    "viable vob": "Approved for Admission",
    "pitched vob": "Approved for Admission",
    # Rebook
    "follow_up": "Rebook",
    "rebook": "Rebook",
    "booked and backed out": "Rebook",
    # (No duplicate "missed call" here — see Needs F/U section above. The
    # original duplicate silently overwrote the Needs F/U mapping because
    # Python dict literals keep the last value for a repeated key.)
    # Pending Admit
    # (Note: `qualified` does NOT map here — see Needs Assessment block.
    # Salesforce-sourced "qualified" leads are mid-pipeline, not admit-ready.)
    "pending_admit": "Pending Admit",
    "pending admit": "Pending Admit",
    "pending transferred": "Pending Admit",
    # Admitted
    "admitted": "Admitted",
    "closed_won": "Admitted",
    # Long Term Follow Up
    "closed": "Long Term Follow Up",
    "long_term_follow_up": "Long Term Follow Up",
    "long term follow up": "Long Term Follow Up",
    "ltfu": "Long Term Follow Up",
    "nurturing": "Long Term Follow Up",
    "alumni": "Long Term Follow Up",
}

# Statuses excluded from the pipeline view entirely.
# These are denied/disqualified/non-lead records, or call-level statuses, not pipeline records.
EXCLUDED_STATUSES = {
    "prospect", "call_only", "closed_lost", "disqualified",
    "do not call", "spam", "invalid number", "duplicate", "duplicate call",
    "hang up/dead air", "hangup", "no answer", "not answering", "answered",
    "busy", "failed",
    "state insurance/medicaid/medicare/no insurance", "state insurance/no coverage",
    "not seeking substance abuse/wrong number", "looking for a different facility",
    "looking for treatment in there area", "financially denied", "clinically denied",
    "no out of network benefits", "adolescent under 18", "spanish only",
    "facility call", "facility call/ existing client", "careers",
    "referred out", "referred out - cpts handled", "referred out - facility handled",
    "referred out admitted",
    "transferred_prism", "transferred - quadrant referral", "transferred - quadrant viable vob",
    "transferred - peak path referral", "transferred - peak path viable vob",
    "transferred - compassion viable vob", "transferred - compassion referral",
    "transferred - treatment x viable vob", "transferred - treatment x referral",
    "transferred - epiphany viable vob",
    "web-form never made contact", "pending referral", "unqualified/ not mh or sud",
}

CLOSED_STATUSES = {"admitted", "long_term_follow_up", "closed_lost", "disqualified"}


def normalize_status_to_stage(
    raw_status: Optional[str],
    status_to_label: Dict[str, str],
) -> Optional[str]:
    """Map any raw status (case-insensitive) to a canonical pipeline stage label.

    Returns None if the status should be excluded from the pipeline view.
    Tries: (1) direct match against canonical stage labels, (2) org picklist key/label,
    (3) global FALLBACK map. Returns None if no canonical match.
    """
    if not raw_status:
        return None
    raw = raw_status.strip()
    lower = raw.lower()

    if lower in EXCLUDED_STATUSES:
        return None

    # (1) Direct case-insensitive match against canonical stage labels
    for stage in CANONICAL_PIPELINE_STAGES:
        if stage.lower() == lower:
            return stage

    # (2) Org picklist — try key (case-sensitive then -insensitive) and label
    if raw in status_to_label:
        label = status_to_label[raw]
        if label in CANONICAL_PIPELINE_STAGES:
            return label
    for key, label in status_to_label.items():
        if key.lower() == lower and label in CANONICAL_PIPELINE_STAGES:
            return label
        if label.lower() == lower and label in CANONICAL_PIPELINE_STAGES:
            return label

    # (3) Global fallback map
    if lower in FALLBACK_STATUS_TO_LABEL:
        return FALLBACK_STATUS_TO_LABEL[lower]

    return None


def _build_stage_maps(
    db: Session, org_id: str,
) -> Tuple[Dict[str, str], Dict[str, str]]:
    """Build bidirectional status ↔ stage-label mappings from the org picklist.

    Returns (status_to_label, label_to_status).
    """
    rows = (
        db.query(CRMPicklistValue)
        .filter(
            CRMPicklistValue.organization_id == org_id,
            CRMPicklistValue.picklist_name == "pipeline_stage",
            CRMPicklistValue.is_active == True,
        )
        .order_by(CRMPicklistValue.display_order)
        .all()
    )

    if not rows:
        # No picklist configured — use hardcoded fallback
        label_to_status: Dict[str, str] = {}
        for status, label in FALLBACK_STATUS_TO_LABEL.items():
            if label not in label_to_status:
                label_to_status[label] = status
        return dict(FALLBACK_STATUS_TO_LABEL), label_to_status

    status_to_label: Dict[str, str] = {}
    label_to_status = {}

    for row in rows:
        meta = row.metadata_json or {}
        mapped_status = meta.get("maps_to_status") or row.value
        status_to_label[mapped_status] = row.label
        if row.label not in label_to_status:
            label_to_status[row.label] = mapped_status

    return status_to_label, label_to_status


def _statuses_for_stages(
    stage_labels: Iterable[str],
    status_to_label: Dict[str, str],
) -> List[str]:
    """Reverse-lookup: given a set of canonical stage labels, return every
    raw `lead.status` value (lowercased) that maps to any of them.

    Sources, in order:
      1. The per-org `pipeline_stage` picklist (status_to_label arg)
      2. The global FALLBACK_STATUS_TO_LABEL map
      3. The canonical stage labels themselves (covers leads whose status
         field literally contains "Needs F/U" / "Pending VOB" / etc.)

    Result is a deduplicated list of lowercased status strings, intended
    for use with `func.lower(CRMEnhancement.status).in_(...)`.
    """
    targets = set(stage_labels)
    statuses: set[str] = set()
    for status, label in status_to_label.items():
        if label in targets:
            statuses.add(status.lower())
    for status, label in FALLBACK_STATUS_TO_LABEL.items():
        if label in targets:
            statuses.add(status.lower())
    for label in targets:
        statuses.add(label.lower())
    return list(statuses)


# =============================================================================
# ADVANCED LIST FILTERS — parsing + application
# =============================================================================
#
# The leads list (Opportunities page) supports a rich filter set: multi-select
# stage / source / owner (incl. "unassigned"), created / last-activity /
# next-follow-up date ranges, tri-state VOB + admitted, and the overdue /
# hotlist-flag / manual-entry booleans. Query params arrive as comma-joined
# strings (one flat query string, easy for URLSearchParams); the Hotlist system
# View arrives as a `filter_json` dict. Both funnel through the same
# `LeadFilterSpec` + `_apply_lead_filters` so a Hotlist View criteria and an
# ad-hoc panel filter behave identically (and produce matching count keys).


def _split_csv(val: Optional[str]) -> List[str]:
    """Split a comma-joined query param into stripped, non-empty tokens.

    ``None`` / ``""`` → ``[]`` so an absent or blank param means "no filter".
    """
    if not val:
        return []
    return [tok.strip() for tok in str(val).split(",") if tok.strip()]


def _parse_dt(val: Optional[str], *, end_of_day: bool = False) -> Optional[datetime]:
    """Parse an ISO date or datetime string. Columns are stored UTC-naive.

    A date-only value (``2026-06-01``) becomes midnight, or end-of-day
    (23:59:59.999999) when ``end_of_day`` so a ``*_to`` upper bound is
    inclusive of the whole day. ``<input type=date>`` is local-naive on the
    client; we interpret it as UTC to match the stored columns. Returns None
    for blank/garbage input (the filter is then skipped).
    """
    if not val:
        return None
    raw = str(val).strip()
    if not raw:
        return None
    try:
        if "T" in raw or " " in raw:
            return datetime.fromisoformat(raw.replace("Z", "+00:00")).replace(tzinfo=None)
        d = datetime.fromisoformat(raw)
        if end_of_day:
            return d.replace(hour=23, minute=59, second=59, microsecond=999999)
        return d
    except ValueError:
        logger.warning("[leads filter] unparseable date %r — ignoring", raw)
        return None


class LeadFilterSpec:
    """Normalized, validated lead-filter criteria.

    Built once from query params (``from_query``) or from a saved-View
    ``filter_json`` (``from_filter_json``), then handed to
    ``_apply_lead_filters`` (mutates the query) and ``cache_tokens`` (feeds the
    count-cache key). Centralizing here keeps the param path and the Hotlist-
    View path in lockstep.
    """

    def __init__(
        self,
        *,
        stage_labels: List[str],
        sources: List[str],
        owner_ids: List[int],
        want_unassigned: bool,
        created_from: Optional[datetime],
        created_to: Optional[datetime],
        last_activity_from: Optional[datetime],
        last_activity_to: Optional[datetime],
        next_follow_up_from: Optional[datetime],
        next_follow_up_to: Optional[datetime],
        vob_verified: Optional[bool],
        admitted: Optional[bool],
        overdue: bool,
        is_hotlist: Optional[bool],
        is_manual_entry: Optional[bool],
    ):
        self.stage_labels = stage_labels
        self.sources = sources
        self.owner_ids = owner_ids
        self.want_unassigned = want_unassigned
        self.created_from = created_from
        self.created_to = created_to
        self.last_activity_from = last_activity_from
        self.last_activity_to = last_activity_to
        self.next_follow_up_from = next_follow_up_from
        self.next_follow_up_to = next_follow_up_to
        self.vob_verified = vob_verified
        self.admitted = admitted
        self.overdue = overdue
        self.is_hotlist = is_hotlist
        self.is_manual_entry = is_manual_entry

    @staticmethod
    def _parse_owner_tokens(tokens: List[str]) -> Tuple[List[int], bool]:
        """Split owner tokens into integer ids + an "unassigned" flag."""
        ids: List[int] = []
        want_unassigned = False
        for tok in tokens:
            if str(tok).lower() == "unassigned":
                want_unassigned = True
            elif str(tok).lstrip("-").isdigit():
                ids.append(int(tok))
        return ids, want_unassigned

    @classmethod
    def from_query(
        cls,
        *,
        stage_name: Optional[str],
        stage_names: Optional[str],
        lead_source: Optional[str],
        lead_sources: Optional[str],
        owner_user_id: Optional[int],
        owner_user_ids: Optional[str],
        created_from: Optional[str],
        created_to: Optional[str],
        last_activity_from: Optional[str],
        last_activity_to: Optional[str],
        next_follow_up_from: Optional[str],
        next_follow_up_to: Optional[str],
        vob_verified: Optional[bool],
        admitted: Optional[bool],
        overdue: bool,
        is_hotlist: Optional[bool],
        is_manual_entry: Optional[bool],
    ) -> "LeadFilterSpec":
        # Fold each legacy singular param into its plural list so the old
        # single-value query string keeps working (backward compat).
        stage_labels = _split_csv(stage_names) + ([stage_name] if stage_name else [])
        sources = _split_csv(lead_sources) + ([lead_source] if lead_source else [])
        owner_tokens = _split_csv(owner_user_ids)
        ids, want_unassigned = cls._parse_owner_tokens(owner_tokens)
        if owner_user_id is not None:
            ids.append(owner_user_id)
        return cls(
            stage_labels=stage_labels,
            sources=sources,
            owner_ids=ids,
            want_unassigned=want_unassigned,
            created_from=_parse_dt(created_from),
            created_to=_parse_dt(created_to, end_of_day=True),
            last_activity_from=_parse_dt(last_activity_from),
            last_activity_to=_parse_dt(last_activity_to, end_of_day=True),
            next_follow_up_from=_parse_dt(next_follow_up_from),
            next_follow_up_to=_parse_dt(next_follow_up_to, end_of_day=True),
            vob_verified=vob_verified,
            admitted=admitted,
            overdue=overdue,
            is_hotlist=is_hotlist,
            is_manual_entry=is_manual_entry,
        )

    @classmethod
    def from_filter_json(cls, fj: Dict[str, Any]) -> "LeadFilterSpec":
        """Build a spec from a saved-View ``filter_json`` (Hotlist path).

        Accepts the same field names the frontend ``LeadsAdvancedFilters`` type
        serializes. Unknown keys are ignored; missing keys mean "no filter".
        """
        fj = fj or {}

        def _as_list(v: Any) -> List[str]:
            if not v:
                return []
            if isinstance(v, str):
                return _split_csv(v)
            return [str(x).strip() for x in v if str(x).strip()]

        owner_raw = _as_list(fj.get("owner_user_ids"))
        ids, want_unassigned = cls._parse_owner_tokens(owner_raw)
        return cls(
            stage_labels=_as_list(fj.get("stage_names")),
            sources=_as_list(fj.get("lead_sources")),
            owner_ids=ids,
            want_unassigned=want_unassigned,
            created_from=_parse_dt(fj.get("created_from")),
            created_to=_parse_dt(fj.get("created_to"), end_of_day=True),
            last_activity_from=_parse_dt(fj.get("last_activity_from")),
            last_activity_to=_parse_dt(fj.get("last_activity_to"), end_of_day=True),
            next_follow_up_from=_parse_dt(fj.get("next_follow_up_from")),
            next_follow_up_to=_parse_dt(fj.get("next_follow_up_to"), end_of_day=True),
            vob_verified=fj.get("vob_verified"),
            admitted=fj.get("admitted"),
            overdue=bool(fj.get("overdue", False)),
            is_hotlist=fj.get("is_hotlist"),
            is_manual_entry=fj.get("is_manual_entry"),
        )

    def cache_tokens(self) -> Dict[str, Any]:
        """Tokens that uniquely identify this filter set for the count cache.

        IMPORTANT: tri-state booleans become 3-valued strings ("y"/"n"/None)
        because ``_opps_count_cache_key`` drops any value that is
        ``None``/``""``/``False`` — a raw ``False`` would collide with "any".
        Lists are sorted+joined so ordering doesn't fork the key.
        """
        def _tri(v: Optional[bool]) -> Optional[str]:
            return ("y" if v else "n") if v is not None else None

        def _dt(v: Optional[datetime]) -> Optional[str]:
            return v.isoformat() if v else None

        owner_parts = sorted([str(i) for i in self.owner_ids])
        if self.want_unassigned:
            owner_parts.append("unassigned")

        return {
            "stage": ",".join(sorted(set(self.stage_labels))) or None,
            "source": ",".join(sorted(set(self.sources))) or None,
            "owner": ",".join(owner_parts) or None,
            "created_from": _dt(self.created_from),
            "created_to": _dt(self.created_to),
            "last_activity_from": _dt(self.last_activity_from),
            "last_activity_to": _dt(self.last_activity_to),
            "next_follow_up_from": _dt(self.next_follow_up_from),
            "next_follow_up_to": _dt(self.next_follow_up_to),
            "vob_verified": _tri(self.vob_verified),
            "admitted": _tri(self.admitted),
            "overdue": self.overdue,
            "is_hotlist": _tri(self.is_hotlist),
            "is_manual_entry": _tri(self.is_manual_entry),
        }


def _apply_lead_filters(q, spec: "LeadFilterSpec", status_to_label: Dict[str, str]):
    """AND every criterion in ``spec`` into the lead query ``q``; returns it.

    Empty criteria are skipped. Mirrors the owner-resolution rule used
    elsewhere (lead_owner OR assigned_to; never created_by). Shared by the
    query-param path and the Hotlist-View path.
    """
    if spec.stage_labels:
        target_statuses = _statuses_for_stages(spec.stage_labels, status_to_label)
        if target_statuses:
            q = q.filter(func.lower(CRMEnhancement.status).in_(target_statuses))

    if spec.sources:
        q = q.filter(CRMEnhancement.lead_source.in_(spec.sources))

    if spec.owner_ids or spec.want_unassigned:
        owner_clauses = []
        if spec.owner_ids:
            owner_clauses.append(CRMEnhancement.lead_owner_user_id.in_(spec.owner_ids))
            owner_clauses.append(CRMEnhancement.assigned_to_user_id.in_(spec.owner_ids))
        if spec.want_unassigned:
            owner_clauses.append(and_(
                CRMEnhancement.lead_owner_user_id.is_(None),
                CRMEnhancement.assigned_to_user_id.is_(None),
            ))
        q = q.filter(or_(*owner_clauses))

    if spec.created_from:
        q = q.filter(CRMEnhancement.lead_created_at >= spec.created_from)
    if spec.created_to:
        q = q.filter(CRMEnhancement.lead_created_at <= spec.created_to)
    if spec.last_activity_from:
        q = q.filter(CRMEnhancement.last_activity_at >= spec.last_activity_from)
    if spec.last_activity_to:
        q = q.filter(CRMEnhancement.last_activity_at <= spec.last_activity_to)
    if spec.next_follow_up_from:
        q = q.filter(CRMEnhancement.next_follow_up_at >= spec.next_follow_up_from)
    if spec.next_follow_up_to:
        q = q.filter(CRMEnhancement.next_follow_up_at <= spec.next_follow_up_to)

    if spec.vob_verified is not None:
        q = q.filter(CRMEnhancement.vob_verified == spec.vob_verified)
    if spec.admitted is not None:
        q = q.filter(CRMEnhancement.admitted == spec.admitted)

    if spec.overdue:
        q = q.filter(
            CRMEnhancement.next_follow_up_at.isnot(None),
            CRMEnhancement.next_follow_up_at < datetime.utcnow(),
            or_(
                CRMEnhancement.status.is_(None),
                ~CRMEnhancement.status.in_(CLOSED_STATUSES),
            ),
        )
    if spec.is_hotlist is not None:
        q = q.filter(CRMEnhancement.is_hotlist == spec.is_hotlist)
    if spec.is_manual_entry is not None:
        q = q.filter(CRMEnhancement.is_manual_entry == spec.is_manual_entry)

    return q


def _get_hotlist_view(db: Session, org_id: str) -> Optional[CRMListView]:
    """Return the org's Hotlist system View (view_kind='hotlist'), or None.

    At most one per org. Lets the list endpoint resolve the Hotlist pill to the
    View's editable criteria, with a hardcoded fallback when none exists.
    """
    try:
        return (
            db.query(CRMListView)
            .filter(
                CRMListView.organization_id == org_id,
                CRMListView.view_kind == "hotlist",
            )
            .first()
        )
    except Exception:
        logger.warning("[hotlist] _get_hotlist_view lookup failed; using fallback", exc_info=True)
        db.rollback()
        return None


# =============================================================================
# SCHEMAS
# =============================================================================

class OpportunityBase(BaseModel):
    name: str
    stage_name: Optional[str] = None
    amount: Optional[Decimal] = None
    probability: Optional[Decimal] = None
    expected_revenue: Optional[Decimal] = None
    close_date: Optional[datetime] = None
    is_closed: Optional[bool] = False
    is_won: Optional[bool] = False
    opportunity_type: Optional[str] = None
    lead_source: Optional[str] = None
    next_step: Optional[str] = None
    description: Optional[str] = None
    contact_name: Optional[str] = None
    contact_phone: Optional[str] = None
    contact_email: Optional[str] = None
    facility_name: Optional[str] = None
    gclid: Optional[str] = None
    utm_source: Optional[str] = None
    utm_medium: Optional[str] = None
    utm_campaign: Optional[str] = None
    lead_id: Optional[int] = None
    contact_id: Optional[str] = None
    account_id: Optional[str] = None
    owner_user_id: Optional[int] = None
    custom_fields: Optional[Dict[str, Any]] = None


class OpportunityCreate(OpportunityBase):
    pass


class OpportunityUpdate(BaseModel):
    name: Optional[str] = None
    stage_name: Optional[str] = None
    amount: Optional[Decimal] = None
    probability: Optional[Decimal] = None
    expected_revenue: Optional[Decimal] = None
    close_date: Optional[datetime] = None
    is_closed: Optional[bool] = None
    is_won: Optional[bool] = None
    opportunity_type: Optional[str] = None
    lead_source: Optional[str] = None
    next_step: Optional[str] = None
    description: Optional[str] = None
    contact_name: Optional[str] = None
    contact_phone: Optional[str] = None
    contact_email: Optional[str] = None
    facility_name: Optional[str] = None
    gclid: Optional[str] = None
    utm_source: Optional[str] = None
    utm_medium: Optional[str] = None
    utm_campaign: Optional[str] = None
    lead_id: Optional[int] = None
    contact_id: Optional[str] = None
    account_id: Optional[str] = None
    owner_user_id: Optional[int] = None
    custom_fields: Optional[Dict[str, Any]] = None


# =============================================================================
# SERIALIZERS
# =============================================================================

def _lead_to_opp_dict(
    lead: CRMEnhancement,
    status_to_label: Optional[Dict[str, str]] = None,
) -> dict:
    """Synthesize an opportunity-like response from a lead.

    All lead-specific fields are included under a ``lead_data`` key so
    the frontend can render the full Salesforce-parity detail sections.
    """
    status = lead.status or "new"
    # 2026-05-28: merge FALLBACK with the per-org picklist instead of choosing
    # one or the other. Reason: the pipeline_stage picklist only has 7-8
    # rows (one per canonical stage), each tagged with a single
    # maps_to_status. That covers only ~7 status values. Many real leads
    # are at statuses outside that set (open, engaged, working, attempted
    # contact, needs_followup, etc.) — those would fall through to the raw
    # status string. Merging means: picklist wins for the statuses it
    # explicitly claims; FALLBACK fills in everything else with sensible
    # canonical labels.
    mapping = {**FALLBACK_STATUS_TO_LABEL, **(status_to_label or {})}
    stage_label = mapping.get(status, status)

    # Owner resolution is intentionally lead_owner → assigned_to ONLY.
    # `created_by_user_id` is system metadata (who *inserted the row*) — for
    # CSV-imported orgs this is the importer, and falling back to it made
    # every unassigned lead look like it was owned by the person who ran the
    # import. Org policy is "stay unassigned — reps claim from the list",
    # so null here is the correct, intentional signal.
    owner = (
        getattr(lead, "lead_owner_user_id", None)
        or getattr(lead, "assigned_to_user_id", None)
    )

    return {
        # --- standard opportunity shape ---
        "id": str(lead.id),
        "organization_id": lead.organization_id,
        "lead_id": lead.id,
        "contact_id": None,
        "account_id": None,
        # Issue 1 (Flagler 2026-05-28): never serve a synthetic "Lead #N" string
        # as the display name. Flagler's 388k imported leads have a NULL
        # contact_name (Fernet column blanks at read time when import didn't
        # populate it), and the old fallback produced rows like "Lead #10340505"
        # in the Opportunities list. Fall back to phone/email/last-resort
        # placeholder so reps still get triagable data.
        "name": (
            lead.contact_name
            or lead.contact_phone
            or lead.contact_email
            or "Unnamed Lead"
        ),
        "stage_name": stage_label,
        # Top-level `status` mirrors lead_data.status — see equivalent
        # comment in app/routes/crm/prospects.py::_lead_to_prospect_dict.
        # Surfaces the raw lead_status picklist value (e.g. "pending_vob",
        # "referred_out") for the LeadStatusBadge component.
        "status": lead.status,
        "amount": float(lead.rate) if getattr(lead, "rate", None) else None,
        "probability": float(getattr(lead, "probability", None)) if getattr(lead, "probability", None) else None,
        "expected_revenue": None,
        "close_date": None,
        "is_closed": status in CLOSED_STATUSES,
        "is_won": status == "admitted",
        "opportunity_type": None,
        "lead_source": lead.lead_source,
        "next_step": None,
        "description": lead.notes,
        "contact_name": lead.contact_name,
        "contact_phone": lead.contact_phone,
        "contact_email": lead.contact_email,
        "facility_name": getattr(lead, "facility_name", None),
        "gclid": lead.gclid,
        "utm_source": None,
        "utm_medium": None,
        "utm_campaign": None,
        "salesforce_id": None,
        "source_crm": "lead",
        "custom_fields": getattr(lead, "custom_fields", None) or {},
        "owner_user_id": owner,
        "created_by_user_id": getattr(lead, "created_by_user_id", None),
        "is_deleted": bool(getattr(lead, "is_deleted", False)),
        "deleted_at": lead.deleted_at.isoformat() if getattr(lead, "deleted_at", None) else None,
        "created_at": lead.created_at.isoformat() if lead.created_at else None,
        "updated_at": lead.updated_at.isoformat() if lead.updated_at else None,
        # --- full lead fields (only present when source_crm == "lead") ---
        "lead_data": {
            "status": lead.status,
            "disposition": getattr(lead, "disposition", None),
            "facility_name": getattr(lead, "facility_name", None),
            "lead_status_flag": getattr(lead, "lead_status_flag", "none"),
            "lead_score": getattr(lead, "lead_score", 0),
            "vob_verified": lead.vob_verified,
            "vob_status": lead.vob_status,
            "admitted": lead.admitted,
            "rate": lead.rate,
            "call_note": getattr(lead, "call_note", None),
            "chat_id": getattr(lead, "chat_id", None),
            "contact_address": lead.contact_address,
            "contact_city": lead.contact_city,
            "contact_state": lead.contact_state,
            "contact_zip": lead.contact_zip,
            "campaign_id": lead.campaign_id,
            "campaign_name": lead.campaign_name,
            "ad_group_name": lead.ad_group_name,
            "assigned_to_user_id": getattr(lead, "assigned_to_user_id", None),
            "closer_user_id": getattr(lead, "closer_user_id", None),
            "lead_owner_user_id": getattr(lead, "lead_owner_user_id", None),
            "next_follow_up_at": lead.next_follow_up_at.isoformat() if lead.next_follow_up_at else None,
            "follow_up_notes": getattr(lead, "follow_up_notes", None),
            "last_activity_at": lead.last_activity_at.isoformat() if getattr(lead, "last_activity_at", None) else None,
            "ben_payer_name": getattr(lead, "ben_payer_name", None),
            "ben_plan_name": getattr(lead, "ben_plan_name", None),
            "ben_coverage_status": getattr(lead, "ben_coverage_status", None),
            "ben_is_active": getattr(lead, "ben_is_active", None),
            "ben_deductible_remaining": float(lead.ben_deductible_remaining) if getattr(lead, "ben_deductible_remaining", None) else None,
            "ben_oop_remaining": float(lead.ben_oop_remaining) if getattr(lead, "ben_oop_remaining", None) else None,
            "ben_copay_amount": float(lead.ben_copay_amount) if getattr(lead, "ben_copay_amount", None) else None,
            "ben_prior_auth_required": getattr(lead, "ben_prior_auth_required", None),
            "is_manual_entry": getattr(lead, "is_manual_entry", False),
            "match_method": lead.match_method,
            "attribution_channel": lead.attribution_channel,
        },
    }


def _opp_to_dict(opp: CRMOpportunity) -> dict:
    return {
        "id": opp.id,
        "organization_id": opp.organization_id,
        "lead_id": opp.lead_id,
        "contact_id": opp.contact_id,
        "account_id": opp.account_id,
        "name": opp.name,
        "stage_name": opp.stage_name,
        "amount": float(opp.amount) if opp.amount is not None else None,
        "probability": float(opp.probability) if opp.probability is not None else None,
        "expected_revenue": float(opp.expected_revenue) if opp.expected_revenue is not None else None,
        "close_date": opp.close_date.isoformat() if opp.close_date else None,
        "is_closed": opp.is_closed,
        "is_won": opp.is_won,
        "opportunity_type": opp.opportunity_type,
        "lead_source": opp.lead_source,
        "next_step": opp.next_step,
        "description": opp.description,
        "contact_name": opp.contact_name,
        "contact_phone": opp.contact_phone,
        "contact_email": opp.contact_email,
        "facility_name": opp.facility_name,
        "gclid": opp.gclid,
        "utm_source": opp.utm_source,
        "utm_medium": opp.utm_medium,
        "utm_campaign": opp.utm_campaign,
        "salesforce_id": opp.salesforce_id,
        "source_crm": opp.source_crm,
        "custom_fields": opp.custom_fields or {},
        "owner_user_id": opp.owner_user_id,
        "created_by_user_id": opp.created_by_user_id,
        "is_deleted": opp.is_deleted,
        "deleted_at": opp.deleted_at.isoformat() if opp.deleted_at else None,
        "created_at": opp.created_at.isoformat() if opp.created_at else None,
        "updated_at": opp.updated_at.isoformat() if opp.updated_at else None,
    }


# =============================================================================
# Columns loaded for list view (mirrors leads.py for 1.8M-row performance)
# =============================================================================

_LIST_COLUMNS = [
    CRMEnhancement.id,
    CRMEnhancement.lead_id,
    CRMEnhancement.status,
    CRMEnhancement.campaign_name,
    CRMEnhancement.campaign_id,
    CRMEnhancement.ad_group_name,
    CRMEnhancement.lead_source,
    CRMEnhancement.lead_created_at,
    CRMEnhancement.vob_verified,
    CRMEnhancement.admitted,
    CRMEnhancement.vob_status,
    CRMEnhancement.rate,
    CRMEnhancement.gclid,
    CRMEnhancement.notes,
    CRMEnhancement.contact_name,
    CRMEnhancement.contact_phone,
    CRMEnhancement.contact_email,
    CRMEnhancement.lead_score,
    CRMEnhancement.assigned_to_user_id,
    CRMEnhancement.next_follow_up_at,
    CRMEnhancement.is_manual_entry,
    CRMEnhancement.is_deleted,
    CRMEnhancement.lead_status_flag,
    CRMEnhancement.disposition,
    CRMEnhancement.facility_name,
    CRMEnhancement.is_hotlist,
    CRMEnhancement.last_activity_at,
    CRMEnhancement.organization_id,
    CRMEnhancement.contact_phone_hash,
    CRMEnhancement.contact_email_hash,
    # Additional columns needed for opportunity mapping
    CRMEnhancement.lead_owner_user_id,
    CRMEnhancement.created_by_user_id,
    CRMEnhancement.closer_user_id,
    CRMEnhancement.created_at,
    CRMEnhancement.updated_at,
    CRMEnhancement.contact_address,
    CRMEnhancement.contact_city,
    CRMEnhancement.contact_state,
    CRMEnhancement.contact_zip,
    CRMEnhancement.match_method,
    CRMEnhancement.attribution_channel,
    CRMEnhancement.follow_up_notes,
]


# =============================================================================
# LIST — queries CRMEnhancement (leads = opportunities)
# =============================================================================

@router.get("/opportunities/")
async def list_opportunities(
    request: Request,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    search: Optional[str] = Query(None),
    stage_name: Optional[str] = Query(None),
    is_closed: Optional[bool] = Query(None),
    is_won: Optional[bool] = Query(None),
    lead_source: Optional[str] = Query(None),
    owner_user_id: Optional[int] = Query(None),
    sort_by: str = Query("lead_created_at"),
    sort_order: str = Query("desc"),
    # 2026-05-28 — CRM_CLIENT_FEEDBACK: server-side dedup. Salesforce sync
    # historically created multiple Lead records per person (one per
    # campaign touch / call attribution), so the raw list shows the same
    # person many times. When true, collapse rows by
    # (contact_phone_hash OR contact_email_hash OR contact_name_hash),
    # keeping the most-recently-touched row per unique person. Defaults to
    # true so reps don't drown in duplicates; the frontend exposes a toggle.
    dedup: bool = Query(True),
    # 2026-05-28 — CRM_CLIENT_FEEDBACK (Flagler): "Hotlist" pill = leads in
    # the active-work stages {Needs F/U, Needs Assessment, Pending VOB,
    # Approved for Admission, Rebook, Pending Admit}. Server-side so the
    # pagination total reflects the filtered set across all 1.4M rows;
    # the previous client-side `is_won` filter operated only on the 50
    # visible rows and (worse) returned admitted deals — the inverse of
    # what the pill name suggests.
    hotlist: bool = Query(False),
    # --- Advanced filters (2026-06-01). Plural params accept comma-joined
    #     values; the legacy singular stage_name / lead_source / owner_user_id
    #     above still work and are folded into these lists. All funnel through
    #     LeadFilterSpec + _apply_lead_filters. ---
    stage_names: Optional[str] = Query(None),
    lead_sources: Optional[str] = Query(None),
    owner_user_ids: Optional[str] = Query(None),  # ids + literal "unassigned"
    created_from: Optional[str] = Query(None),
    created_to: Optional[str] = Query(None),
    last_activity_from: Optional[str] = Query(None),
    last_activity_to: Optional[str] = Query(None),
    next_follow_up_from: Optional[str] = Query(None),
    next_follow_up_to: Optional[str] = Query(None),
    vob_verified: Optional[bool] = Query(None),  # tri-state: None = any
    admitted: Optional[bool] = Query(None),      # tri-state: None = any
    overdue: bool = Query(False),
    # NOTE: `is_hotlist` is the boolean COLUMN flag (lead manually flagged
    # hot). Distinct from the `hotlist` pill param above, which scopes to the
    # org's Hotlist View / active-work stages.
    is_hotlist: Optional[bool] = Query(None),
    is_manual_entry: Optional[bool] = Query(None),
    db: Session = Depends(get_db),
    auth=Depends(get_user_or_api_key),
):
    org_id = get_org_id_for_user(auth, db)
    status_to_label, label_to_status = _build_stage_maps(db, org_id)

    # 2026-05-28 — apply EXCLUDED_STATUSES at the list-query layer. Before
    # this, the only status exclusion was `call_only`, which let 75% of
    # Flagler's 401k rows (175k disqualified, 127k raw Meta intake, 2k
    # closed_lost) onto the pipeline page. Reps would scroll past dead
    # leads and Meta intake (which lives on the Prospects page anyway)
    # instead of seeing the ~96k actually-workable leads.
    # Case-insensitive match because the data has both 'disqualified' and
    # 'Disqualified' variants across orgs/imports.
    _excluded_lower = list(EXCLUDED_STATUSES)
    q = db.query(CRMEnhancement).options(load_only(*_LIST_COLUMNS)).filter(
        CRMEnhancement.organization_id == org_id,
        or_(CRMEnhancement.is_deleted == False, CRMEnhancement.is_deleted.is_(None)),
        # Exclude Salesforce bulk imports — only CRM-native records in pipeline
        ~func.coalesce(CRMEnhancement.lead_id, '').like('SF-IMPORT-%'),
        # Pipeline = workable leads only. Filter out raw intake (prospect),
        # dead leads (disqualified, closed_lost), and granular call outcomes
        # that aren't pipeline stages (no answer, spam, hang up, etc.).
        or_(
            CRMEnhancement.status.is_(None),
            ~func.lower(CRMEnhancement.status).in_(_excluded_lower),
        ),
    )

    # --- facility scoping (non-admin users see only assigned facilities) ---
    q = apply_facility_filter(q, auth, db, CRMEnhancement)

    # --- filters ---
    if search:
        search_term = search.strip()
        search_conditions = [
            CRMEnhancement.lead_id.ilike(f"{search_term}%"),
            CRMEnhancement.gclid.ilike(f"{search_term}%"),
            CRMEnhancement.facility_name.ilike(f"%{search_term}%"),
            # Patient name — contact_name is encrypted (Fernet) so we can't
            # ilike it. contact_name_search is the lowercased-plaintext
            # projection added by migration 216 for exactly this case.
            # Trigram index on the column makes substring search fast.
            CRMEnhancement.contact_name_search.ilike(f"%{search_term.lower()}%"),
        ]
        # PII hash search for phone
        digits_only = re.sub(r"\D", "", search_term)
        if len(digits_only) >= 7:
            from app.core.pii_encryption import compute_crm_phone_hash
            phone_hash = compute_crm_phone_hash(digits_only)
            if phone_hash:
                search_conditions.append(
                    CRMEnhancement.contact_phone_hash == phone_hash
                )
        # PII hash search for email
        if "@" in search_term:
            from app.core.pii_encryption import compute_pii_hash
            email_hash = compute_pii_hash(search_term, "email")
            if email_hash:
                search_conditions.append(
                    CRMEnhancement.contact_email_hash == email_hash
                )
        q = q.filter(or_(*search_conditions))

    # is_closed / is_won are legacy standalone toggles (kept for API-key
    # callers). Stage/source/owner/date/flag filters live in LeadFilterSpec.
    if is_closed is True:
        q = q.filter(CRMEnhancement.status.in_(CLOSED_STATUSES))
    elif is_closed is False:
        q = q.filter(~CRMEnhancement.status.in_(CLOSED_STATUSES))

    if is_won is True:
        q = q.filter(CRMEnhancement.status == "admitted")
    elif is_won is False:
        q = q.filter(CRMEnhancement.status != "admitted")

    # --- Advanced filters (stage/source/owner/dates/flags) — query-param path.
    #     Legacy singular stage_name/lead_source/owner_user_id are folded in.
    filter_spec = LeadFilterSpec.from_query(
        stage_name=stage_name,
        stage_names=stage_names,
        lead_source=lead_source,
        lead_sources=lead_sources,
        owner_user_id=owner_user_id,
        owner_user_ids=owner_user_ids,
        created_from=created_from,
        created_to=created_to,
        last_activity_from=last_activity_from,
        last_activity_to=last_activity_to,
        next_follow_up_from=next_follow_up_from,
        next_follow_up_to=next_follow_up_to,
        vob_verified=vob_verified,
        admitted=admitted,
        overdue=overdue,
        is_hotlist=is_hotlist,
        is_manual_entry=is_manual_entry,
    )
    q = _apply_lead_filters(q, filter_spec, status_to_label)

    # --- Hotlist pill. Resolves to the org's Hotlist system View criteria when
    #     one exists, else falls back to the hardcoded HOTLIST_STAGES so orgs
    #     without a seeded view keep original behavior. The view's updated_at
    #     feeds the count-cache key so admin edits invalidate it.
    hotlist_cache_token: Optional[str] = None
    if hotlist:
        hotlist_view = _get_hotlist_view(db, org_id)
        if hotlist_view is not None and hotlist_view.filter_json:
            hotlist_spec = LeadFilterSpec.from_filter_json(hotlist_view.filter_json)
            q = _apply_lead_filters(q, hotlist_spec, status_to_label)
            hotlist_cache_token = (
                hotlist_view.updated_at.isoformat()
                if hotlist_view.updated_at else "view"
            )
        else:
            hotlist_statuses = _statuses_for_stages(HOTLIST_STAGES, status_to_label)
            if hotlist_statuses:
                q = q.filter(func.lower(CRMEnhancement.status).in_(hotlist_statuses))
            hotlist_cache_token = "default"

    # 30s Redis cache on the count(s). At Flagler scale, the raw-total
    # COUNT(*) takes ~750ms and the deduped subquery-COUNT takes another
    # ~3s. Reps fire these on every keystroke, page nav, sort toggle, and
    # dedup-toggle — the cache spares the DB the repeat work without
    # changing the user-visible numbers (totals churn slowly enough that
    # 30s of staleness is fine; the 30s frontend auto-refresh re-fetches
    # the cache key cleanly anyway).
    #
    # Every filter that changes the row set MUST appear here, or two different
    # filter sets share a cached count. Tri-state booleans are 3-valued tokens
    # (see LeadFilterSpec.cache_tokens) to dodge the False-is-dropped collision
    # in _opps_count_cache_key.
    _count_cache_key_kwargs = dict(
        search=search,
        is_closed=is_closed,
        is_won=is_won,
        hotlist=hotlist,
        hotlist_token=hotlist_cache_token,
        **filter_spec.cache_tokens(),
    )
    raw_total_key = _opps_count_cache_key("raw_total", org_id, **_count_cache_key_kwargs)
    raw_total = cache_get(raw_total_key)
    if raw_total is None:
        raw_total = q.count()
        cache_set(raw_total_key, raw_total, ttl_seconds=_COUNT_CACHE_TTL_SECONDS)

    # --- sort ---
    # Default sort = lead_created_at desc so newest leads (by source origin
    # date) bubble to the top. `created_at` clusters around bulk-import wall
    # time (Flagler dumped 388k rows on 2026-05-17 at the same minute), which
    # buries genuinely new intake. lead_created_at retains the true origin
    # on backfilled rows AND on freshly intaken rows. Indexed by
    # ix_crm_lead_created_at + ix_crm_org_lead_created so ORDER BY is
    # index-served at 1.4M-row scale.
    sort_map = {
        "lead_created_at": CRMEnhancement.lead_created_at,
        "created_at": CRMEnhancement.created_at,
        "updated_at": CRMEnhancement.updated_at,
        "last_activity_at": CRMEnhancement.last_activity_at,
        "contact_name": CRMEnhancement.contact_name,
        "status": CRMEnhancement.status,
        "stage_name": CRMEnhancement.status,
        "facility_name": CRMEnhancement.facility_name,
        "amount": CRMEnhancement.rate,
        "lead_source": CRMEnhancement.lead_source,
    }
    sort_col = sort_map.get(sort_by, CRMEnhancement.lead_created_at)
    # Stable tiebreaker on id — without it, rows sharing a timestamp to the
    # second (common in bulk imports) shuffle between page loads, causing
    # the same lead to appear on page 1 and page 2 (or skip a page).
    #
    # 2026-05-28 — explicit NULLS LAST. Postgres' default for DESC is
    # NULLS FIRST, which buries genuinely-new CTM/Meta intake under
    # ~30,000 Salesforce-converted Lead Conversion records that have
    # lead_created_at=NULL. Pushing NULLs to the end means real new
    # leads show at the top of "Newest First" as users expect.
    primary = (
        desc(sort_col).nullslast() if sort_order == "desc"
        else asc(sort_col).nullslast()
    )

    # --- DEDUP path (2026-05-30 — scan-and-dedup-in-Python) ----------------
    # Salesforce sync creates many duplicate Lead records per real person
    # (~10% of Flagler leads have a phone_hash duplicate). When dedup is on,
    # we collapse them by dedup_key (generated col = COALESCE(phone_hash,
    # email_hash, name_hash) — migration 228).
    #
    # Why we don't use pure SQL DISTINCT ON here:
    #   DISTINCT ON (dedup_key) ORDER BY (dedup_key, sort_col DESC, id DESC)
    #   LIMIT 50 is 8ms (Parallel Index Scan via ix_crm_enh_dedup_pipeline),
    #   but returns 50 rows ordered by dedup_key — not by recency. Wrapping
    #   it in an outer ORDER BY sort_col DESC LIMIT 50 forces PG to
    #   materialize all 378k deduped rows before the outer sort (Seq Scan +
    #   Sort, 2.8s at Flagler scale). The previous rewrite (077ee2a6) hit
    #   4.5s in prod, ALB-timed-out, and surfaced as CORS errors in the
    #   browser. Validated 2026-05-30 against the prod DB.
    #
    # Approach (validated 43-50ms across no-filter / hotlist / search / page-2):
    #   1. Scan the filtered query ordered by the user's sort column
    #      (ix_crm_enh_pipeline_recent serves this as Index Scan).
    #   2. Fetch (id, dedup_key) for the first N = needed*overshoot rows.
    #   3. Dedup in Python in scan order — first-seen per dedup_key wins.
    #   4. Slice [offset:offset+page_size], re-fetch full ORM rows by id.
    #
    # Overshoot factor: Flagler raw:dedup ≈ 1.09:1; we use 3x as a safety
    # pad in case a sort window contains a local cluster of same-person
    # rows (e.g. Salesforce bulk-converted Leads that all share one
    # lead_created_at timestamp). At max page_size=200 and page=5, scan
    # is 200*5*3 = 3000 rows — measured 53ms.
    if dedup:
        from sqlalchemy import func as sa_func, distinct

        OVERSHOOT_FACTOR = 3
        needed = page * page_size
        scan_limit = max(needed * OVERSHOOT_FACTOR, 500)

        # Step 1: scan filtered rows ordered by the user's sort, fetch only
        # (id, dedup_key). Narrow projection lets PG serve from the partial
        # index without a heap visit per row.
        id_dedup_rows = (
            q.with_entities(
                CRMEnhancement.id,
                CRMEnhancement.dedup_key,
            )
            .order_by(primary, desc(CRMEnhancement.id))
            .limit(scan_limit)
            .all()
        )

        # Step 2: Python-side dedup. Rows with NULL dedup_key (no hashable
        # PII) each stand as their own "person" — never collapsed.
        seen_keys: set = set()
        ordered_ids: list = []
        for lead_id, dkey in id_dedup_rows:
            if dkey is None:
                ordered_ids.append(lead_id)
                continue
            if dkey in seen_keys:
                continue
            seen_keys.add(dkey)
            ordered_ids.append(lead_id)

        # Step 3: deduped TOTAL across the entire filtered set. Cached 30s
        # so the 2.6s cold compute (COUNT(DISTINCT dedup_key) at Flagler
        # scale) happens once per filter-set per cache window.
        deduped_total_key = _opps_count_cache_key(
            "deduped_total", org_id, **_count_cache_key_kwargs
        )
        total = cache_get(deduped_total_key)
        if total is None:
            distinct_keys = (
                q.with_entities(sa_func.count(distinct(CRMEnhancement.dedup_key)))
                 .scalar() or 0
            )
            null_key_count = (
                q.with_entities(sa_func.count())
                 .filter(CRMEnhancement.dedup_key.is_(None))
                 .scalar() or 0
            )
            total = distinct_keys + null_key_count
            cache_set(deduped_total_key, total, ttl_seconds=_COUNT_CACHE_TTL_SECONDS)

        # Step 4: slice for the current page, then re-fetch full rows.
        offset = (page - 1) * page_size
        page_ids = ordered_ids[offset:offset + page_size]
        if page_ids:
            rows_by_id = {
                row.id: row
                for row in db.query(CRMEnhancement)
                             .options(load_only(*_LIST_COLUMNS))
                             .filter(CRMEnhancement.id.in_(page_ids))
                             .all()
            }
            # Preserve the order_ids ordering — the IN(...) re-fetch doesn't
            # guarantee result order.
            leads = [rows_by_id[i] for i in page_ids if i in rows_by_id]
        else:
            leads = []
    else:
        total = raw_total
        offset = (page - 1) * page_size
        leads = (
            q.order_by(primary, desc(CRMEnhancement.id))
             .offset(offset)
             .limit(page_size)
             .all()
        )

    return {
        "opportunities": [
            _lead_to_opp_dict(lead, status_to_label) for lead in leads
        ],
        # Expose raw_total so the UI can show "X duplicates hidden" when
        # dedup is on. Matches `total` when dedup=false.
        "raw_total": raw_total,
        "duplicates_hidden": max(0, raw_total - total) if dedup else 0,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": max(1, (total + page_size - 1) // page_size),
    }


# =============================================================================
# CREATE (native CRMOpportunity — kept for backward compatibility)
# =============================================================================

@router.post("/opportunities/")
async def create_opportunity(
    request: Request,
    body: OpportunityCreate,
    db: Session = Depends(get_db),
    auth=Depends(get_user_or_api_key),
):
    org_id = get_org_id_for_user(auth, db)
    user_id = auth.id if hasattr(auth, "id") else None

    opp = CRMOpportunity(
        id=str(uuid.uuid4()),
        organization_id=org_id,
        source_crm="manual",
        created_by_user_id=user_id,
        **{k: v for k, v in body.model_dump(exclude_none=True).items()},
    )
    db.add(opp)
    db.commit()
    db.refresh(opp)

    log_audit(db, org_id, user_id, ACTION_CREATE, "crm_opportunity",
              resource_id=opp.id,
              changes={"name": opp.name},
              ip_address=get_client_ip(request))

    return _opp_to_dict(opp)


# =============================================================================
# STAGE SUMMARY (for pipeline bar) — queries leads
# Must be defined BEFORE the {opp_id} parameterized route so FastAPI doesn't
# capture "stats" as an opp_id.
# =============================================================================

@router.get("/opportunities/stats/by-stage")
async def opportunities_by_stage(
    request: Request,
    db: Session = Depends(get_db),
    auth=Depends(get_user_or_api_key),
):
    org_id = get_org_id_for_user(auth, db)
    status_to_label, _ = _build_stage_maps(db, org_id)

    # 2026-05-29 perf rewrite. Original query did a Seq Scan over all
    # crm_enhancement rows because the inline lead_id NOT LIKE 'SF-IMPORT-%'
    # predicate isn't index-coverable at Flagler scale (~750-1100ms).
    # The migration-228 is_pipeline_visible generated column + the partial
    # index ix_crm_enh_pipeline_recent now satisfy the same filter shape
    # via Index Only Scan. Keeping the SF-IMPORT exclusion as a residual
    # filter — those rows can still slip in if their status is workable —
    # but after the partial index narrows the candidate set to ~95k rows,
    # checking them inline is cheap.
    #
    # Plus a 60s Redis cache. Stage counts populate the kanban summary bar
    # which redraws on every leads-list visit; cache spares the GROUP BY
    # on repeat visits. Cache key includes the rep's user id + facility-
    # admin flag so reps with different facility scoping don't share each
    # other's counts.
    cache_key = f"opps_stage_counts:{org_id}:{1 if is_admin_user(auth, db) else 0}:{auth.id if auth else 'apikey'}"
    cached = cache_get(cache_key)
    if cached is not None:
        # Recompute labels from the org's picklist in case the picklist
        # changed since we cached (cheap — no DB round trip for the agg).
        merged = {stage: {"count": 0, "total_amount": 0.0} for stage in CANONICAL_PIPELINE_STAGES}
        for status, count, total_amount in cached:
            label = normalize_status_to_stage(status, status_to_label)
            if label is None or label not in merged:
                continue
            merged[label]["count"] += count
            if total_amount:
                merged[label]["total_amount"] += float(total_amount)
        return [
            {"stage_name": stage, "count": merged[stage]["count"], "total_amount": merged[stage]["total_amount"]}
            for stage in CANONICAL_PIPELINE_STAGES
        ]

    # Live aggregate. is_pipeline_visible narrows the scan to the ~95k
    # workable rows via ix_crm_enh_pipeline_recent; the SF-IMPORT
    # residual filter checks the leftover candidates in a quick post-pass.
    stage_q = (
        db.query(
            CRMEnhancement.status,
            func.count(CRMEnhancement.id).label("count"),
            func.sum(CRMEnhancement.rate).label("total_amount"),
        )
        .filter(
            CRMEnhancement.organization_id == org_id,
            CRMEnhancement.is_pipeline_visible.is_(True),
            or_(CRMEnhancement.is_deleted == False, CRMEnhancement.is_deleted.is_(None)),
            ~func.coalesce(CRMEnhancement.lead_id, '').like('SF-IMPORT-%'),
        )
    )
    stage_q = apply_facility_filter(stage_q, auth, db, CRMEnhancement)
    rows = stage_q.group_by(CRMEnhancement.status).all()

    # Cache the raw (status, count, total_amount) tuples. We don't cache
    # the final labelled response because the picklist mapping can change
    # independently of the underlying counts — recomputing labels from
    # cached counts is a few hundred microseconds vs. recomputing the
    # whole GROUP BY at ~1s.
    try:
        cache_set(
            cache_key,
            [(r.status, int(r.count), float(r.total_amount or 0.0)) for r in rows],
            ttl_seconds=60,
        )
    except Exception as cache_err:
        logger.warning(f"[opps_stage_counts] cache write failed: {cache_err}")

    # Normalize every raw status into a canonical pipeline stage.
    # Rows that don't map to a canonical stage are excluded from the pipeline view.
    merged: Dict[str, Dict[str, Any]] = {
        stage: {"count": 0, "total_amount": 0.0} for stage in CANONICAL_PIPELINE_STAGES
    }
    for r in rows:
        label = normalize_status_to_stage(r.status, status_to_label)
        if label is None or label not in merged:
            continue
        merged[label]["count"] += r.count
        if r.total_amount:
            merged[label]["total_amount"] += float(r.total_amount)

    return [
        {
            "stage_name": stage,
            "count": merged[stage]["count"],
            "total_amount": merged[stage]["total_amount"],
        }
        for stage in CANONICAL_PIPELINE_STAGES
    ]


# =============================================================================
# FILTER OPTIONS (for the advanced filter panel) — queries leads
# Defined BEFORE the {opp_id} parameterized route so FastAPI doesn't capture
# "filter-options" as an opp_id.
# =============================================================================

@router.get("/opportunities/filter-options")
async def opportunities_filter_options(
    request: Request,
    db: Session = Depends(get_db),
    auth=Depends(get_user_or_api_key),
):
    """Distinct values for the leads-list filter dropdowns.

    Returns `{sources: [...], states: [...]}` from CRMEnhancement, scoped to the
    org and the caller's facility access (so a rep never sees sources from
    facilities they can't access). Stage options come from the pipeline_stage
    picklist on the client (usePicklists), so they're not duplicated here.

    Cached ~5min, keyed by facility scope so two reps with different facility
    assignments don't share each other's option lists.
    """
    org_id = get_org_id_for_user(auth, db)

    # Cache key varies by scope: admins share an org-wide key; non-admins key
    # on their user id (facility scoping differs per rep).
    is_admin = is_admin_user(auth, db)
    scope = "admin" if is_admin else f"u{getattr(auth, 'id', 'apikey')}"
    cache_key = f"opps_filter_options:{org_id}:{scope}"
    cached = cache_get(cache_key)
    if cached is not None:
        return cached

    base = db.query(CRMEnhancement).filter(
        CRMEnhancement.organization_id == org_id,
        or_(CRMEnhancement.is_deleted == False, CRMEnhancement.is_deleted.is_(None)),
    )
    base = apply_facility_filter(base, auth, db, CRMEnhancement)

    sources = [
        s for (s,) in base.with_entities(CRMEnhancement.lead_source)
        .filter(CRMEnhancement.lead_source.isnot(None))
        .distinct()
        .all()
        if s
    ]
    states = [
        s for (s,) in base.with_entities(CRMEnhancement.contact_state)
        .filter(CRMEnhancement.contact_state.isnot(None))
        .distinct()
        .all()
        if s
    ]

    result = {
        "sources": sorted(sources, key=lambda x: x.lower()),
        "states": sorted(states, key=lambda x: x.lower()),
    }
    try:
        cache_set(cache_key, result, ttl_seconds=300)
    except Exception as cache_err:
        logger.warning(f"[opps_filter_options] cache write failed: {cache_err}")
    return result


# =============================================================================
# DETAIL
# =============================================================================

@router.get("/opportunities/{opp_id}")
async def get_opportunity(
    request: Request,
    opp_id: str = Path(...),
    db: Session = Depends(get_db),
    auth=Depends(get_user_or_api_key),
):
    org_id = get_org_id_for_user(auth, db)
    status_to_label, _ = _build_stage_maps(db, org_id)

    # --- Try native CRMOpportunity first (wrapped so table issues don't
    #     prevent the lead-fallback from running) ---
    opp = None
    try:
        opp = db.query(CRMOpportunity).filter(
            CRMOpportunity.id == opp_id,
            CRMOpportunity.organization_id == org_id,
            CRMOpportunity.is_deleted == False,
        ).first()
        # Fallback: frontend often navigates with lead_id instead of opportunity id
        if not opp and opp_id.isdigit():
            opp = db.query(CRMOpportunity).filter(
                CRMOpportunity.lead_id == int(opp_id),
                CRMOpportunity.organization_id == org_id,
                CRMOpportunity.is_deleted == False,
            ).first()
    except Exception:
        logger.warning("CRMOpportunity lookup failed for opp_id={}, falling back to lead", opp_id, exc_info=True)
        db.rollback()

    if opp:
        return _opp_to_dict(opp)

    # --- Lead fallback: treat ID as a lead PK and synthesize opportunity ---
    if opp_id.isdigit():
        lead = db.query(CRMEnhancement).filter(
            CRMEnhancement.id == int(opp_id),
            CRMEnhancement.organization_id == org_id,
        ).first()
        if lead:
            check_facility_access(auth, lead, db)
            return _lead_to_opp_dict(lead, status_to_label)

    logger.info("Opportunity not found: opp_id={}, org_id={}", opp_id, org_id)
    raise HTTPException(status_code=404, detail="Opportunity not found")


# =============================================================================
# UPDATE — supports both CRMOpportunity and lead fallback
# =============================================================================

@router.patch("/opportunities/{opp_id}")
async def update_opportunity(
    request: Request,
    body: OpportunityUpdate,
    opp_id: str = Path(...),
    db: Session = Depends(get_db),
    auth=Depends(get_user_or_api_key),
):
    org_id = get_org_id_for_user(auth, db)
    user_id = auth.id if hasattr(auth, "id") else None
    status_to_label, label_to_status = _build_stage_maps(db, org_id)

    # --- Try native CRMOpportunity first ---
    opp = None
    try:
        opp = db.query(CRMOpportunity).filter(
            CRMOpportunity.id == opp_id,
            CRMOpportunity.organization_id == org_id,
            CRMOpportunity.is_deleted == False,
        ).first()
        if not opp and opp_id.isdigit():
            opp = db.query(CRMOpportunity).filter(
                CRMOpportunity.lead_id == int(opp_id),
                CRMOpportunity.organization_id == org_id,
                CRMOpportunity.is_deleted == False,
            ).first()
    except Exception:
        logger.warning("CRMOpportunity lookup failed for opp_id={}, falling back to lead", opp_id, exc_info=True)
        db.rollback()

    if opp:
        changes = body.model_dump(exclude_none=True)
        if "custom_fields" in changes and opp.custom_fields:
            merged = {**opp.custom_fields, **changes["custom_fields"]}
            changes["custom_fields"] = merged
        for field, value in changes.items():
            setattr(opp, field, value)
        opp.updated_at = datetime.utcnow()
        db.commit()
        db.refresh(opp)
        log_audit(db, org_id, user_id, ACTION_UPDATE, "crm_opportunity",
                  resource_id=opp.id,
                  changes={"changed_fields": list(changes.keys())},
                  ip_address=get_client_ip(request))
        return _opp_to_dict(opp)

    # --- Lead fallback: update the CRMEnhancement row directly ---
    if not opp_id.isdigit():
        raise HTTPException(status_code=404, detail="Opportunity not found")

    lead = db.query(CRMEnhancement).filter(
        CRMEnhancement.id == int(opp_id),
        CRMEnhancement.organization_id == org_id,
    ).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Opportunity not found")

    changes = body.model_dump(exclude_none=True)
    changed_fields = []

    # Map opportunity fields → lead columns
    if "stage_name" in changes:
        new_status = label_to_status.get(changes.pop("stage_name"))
        if new_status:
            lead.status = new_status
            changed_fields.append("status")
    if "owner_user_id" in changes:
        lead.lead_owner_user_id = changes.pop("owner_user_id")
        changed_fields.append("lead_owner_user_id")
    if "contact_name" in changes:
        lead.contact_name = changes.pop("contact_name")
        from app.core.pii_encryption import compute_pii_hash
        lead.contact_name_hash = compute_pii_hash(lead.contact_name, "name")
        changed_fields.append("contact_name")
    if "contact_phone" in changes:
        lead.contact_phone = changes.pop("contact_phone")
        from app.core.pii_encryption import compute_pii_hash
        lead.contact_phone_hash = compute_pii_hash(lead.contact_phone, "phone")
        changed_fields.append("contact_phone")
    if "contact_email" in changes:
        lead.contact_email = changes.pop("contact_email")
        from app.core.pii_encryption import compute_pii_hash
        lead.contact_email_hash = compute_pii_hash(lead.contact_email, "email")
        changed_fields.append("contact_email")
    if "facility_name" in changes:
        lead.facility_name = changes.pop("facility_name")
        changed_fields.append("facility_name")
    if "lead_source" in changes:
        lead.lead_source = changes.pop("lead_source")
        changed_fields.append("lead_source")
    if "description" in changes:
        lead.notes = changes.pop("description")
        changed_fields.append("notes")

    now = datetime.utcnow()
    lead.updated_at = now
    if hasattr(lead, "last_modified_at"):
        lead.last_modified_at = now
    if hasattr(lead, "last_modified_by_user_id"):
        lead.last_modified_by_user_id = user_id

    db.commit()
    db.refresh(lead)

    log_audit(db, org_id, user_id, ACTION_UPDATE, "crm_lead",
              resource_id=str(lead.id),
              changes={"changed_fields": changed_fields},
              ip_address=get_client_ip(request))

    return _lead_to_opp_dict(lead, status_to_label)


# =============================================================================
# DELETE (soft) — supports both CRMOpportunity and lead fallback
# =============================================================================

@router.delete("/opportunities/{opp_id}")
async def delete_opportunity(
    request: Request,
    opp_id: str = Path(...),
    db: Session = Depends(get_db),
    auth=Depends(get_user_or_api_key),
):
    org_id = get_org_id_for_user(auth, db)
    user_id = auth.id if hasattr(auth, "id") else None

    opp = None
    try:
        opp = db.query(CRMOpportunity).filter(
            CRMOpportunity.id == opp_id,
            CRMOpportunity.organization_id == org_id,
            CRMOpportunity.is_deleted == False,
        ).first()
        if not opp and opp_id.isdigit():
            opp = db.query(CRMOpportunity).filter(
                CRMOpportunity.lead_id == int(opp_id),
                CRMOpportunity.organization_id == org_id,
                CRMOpportunity.is_deleted == False,
            ).first()
    except Exception:
        logger.warning("CRMOpportunity lookup failed for opp_id={}, falling back to lead", opp_id, exc_info=True)
        db.rollback()

    if opp:
        opp.is_deleted = True
        opp.deleted_at = datetime.utcnow()
        opp.deleted_by_user_id = user_id
        db.commit()
        log_audit(db, org_id, user_id, ACTION_DELETE, "crm_opportunity",
                  resource_id=opp.id,
                  ip_address=get_client_ip(request))
        return {"ok": True}

    # Lead fallback
    if opp_id.isdigit():
        lead = db.query(CRMEnhancement).filter(
            CRMEnhancement.id == int(opp_id),
            CRMEnhancement.organization_id == org_id,
            or_(CRMEnhancement.is_deleted == False, CRMEnhancement.is_deleted.is_(None)),
        ).first()
        if lead:
            lead.is_deleted = True
            lead.deleted_at = datetime.utcnow()
            if hasattr(lead, "deleted_by_user_id"):
                lead.deleted_by_user_id = user_id
            db.commit()
            log_audit(db, org_id, user_id, ACTION_DELETE, "crm_lead",
                      resource_id=str(lead.id),
                      ip_address=get_client_ip(request))
            return {"ok": True}

    raise HTTPException(status_code=404, detail="Opportunity not found")


# =============================================================================
# RESTORE
# =============================================================================

@router.post("/opportunities/{opp_id}/restore")
async def restore_opportunity(
    request: Request,
    opp_id: str = Path(...),
    db: Session = Depends(get_db),
    auth=Depends(get_user_or_api_key),
):
    org_id = get_org_id_for_user(auth, db)
    status_to_label, _ = _build_stage_maps(db, org_id)

    opp = None
    try:
        opp = db.query(CRMOpportunity).filter(
            CRMOpportunity.id == opp_id,
            CRMOpportunity.organization_id == org_id,
            CRMOpportunity.is_deleted == True,
        ).first()
        if not opp and opp_id.isdigit():
            opp = db.query(CRMOpportunity).filter(
                CRMOpportunity.lead_id == int(opp_id),
                CRMOpportunity.organization_id == org_id,
                CRMOpportunity.is_deleted == True,
            ).first()
    except Exception:
        logger.warning("CRMOpportunity restore lookup failed for opp_id={}", opp_id, exc_info=True)
        db.rollback()

    if opp:
        opp.is_deleted = False
        opp.deleted_at = None
        opp.deleted_by_user_id = None
        db.commit()
        return _opp_to_dict(opp)

    # Lead fallback
    if opp_id.isdigit():
        lead = db.query(CRMEnhancement).filter(
            CRMEnhancement.id == int(opp_id),
            CRMEnhancement.organization_id == org_id,
            CRMEnhancement.is_deleted == True,
        ).first()
        if lead:
            lead.is_deleted = False
            lead.deleted_at = None
            if hasattr(lead, "deleted_by_user_id"):
                lead.deleted_by_user_id = None
            db.commit()
            return _lead_to_opp_dict(lead, status_to_label)

    raise HTTPException(status_code=404, detail="Deleted opportunity not found")


# =============================================================================
# CLAIM — rep self-assigns an unassigned lead
# =============================================================================
# 2026-05-28 — Flagler feedback. CSV import was removed; new leads come in
# via CTM/Meta intake with no owner set. Org policy is "stay unassigned —
# reps claim from the list." This endpoint is the one-click claim action:
# sets lead_owner_user_id to the calling rep, but only if the lead is
# currently unowned (so two reps can't both think they claimed the same
# one). API-key callers can't claim — there's no user to claim AS.

@router.post("/opportunities/{opp_id}/claim")
async def claim_opportunity(
    request: Request,
    opp_id: str = Path(...),
    db: Session = Depends(get_db),
    auth=Depends(get_user_or_api_key),
):
    org_id = get_org_id_for_user(auth, db)
    user_id = getattr(auth, "id", None)
    if not user_id:
        raise HTTPException(
            status_code=400,
            detail="API-key callers cannot claim leads — there is no user to claim as.",
        )

    status_to_label, _ = _build_stage_maps(db, org_id)

    # Lead-backed opportunities are the common case (id == CRMEnhancement.id
    # as a numeric string). Native CRMOpportunity rows use a uuid string.
    if opp_id.isdigit():
        lead = db.query(CRMEnhancement).filter(
            CRMEnhancement.id == int(opp_id),
            CRMEnhancement.organization_id == org_id,
            or_(CRMEnhancement.is_deleted == False, CRMEnhancement.is_deleted.is_(None)),
        ).first()
        if not lead:
            raise HTTPException(status_code=404, detail="Opportunity not found")

        # Already claimed by someone — 409 + return who owns it so the UI
        # can update without a separate refetch. Self-claim is idempotent.
        existing_owner = lead.lead_owner_user_id or lead.assigned_to_user_id
        if existing_owner and existing_owner != user_id:
            raise HTTPException(
                status_code=409,
                detail={
                    "error": "already_claimed",
                    "owner_user_id": existing_owner,
                    "message": "This lead has already been claimed by another rep.",
                },
            )

        lead.lead_owner_user_id = user_id
        lead.updated_at = datetime.utcnow()
        lead.last_activity_at = datetime.utcnow()
        db.commit()
        db.refresh(lead)

        log_audit(
            db, org_id, user_id, ACTION_UPDATE, "crm_lead",
            resource_id=str(lead.id),
            changes={"action": "claim", "lead_owner_user_id": user_id},
            ip_address=get_client_ip(request),
        )
        return _lead_to_opp_dict(lead, status_to_label)

    # Native opportunity path (uuid id) — same logic against CRMOpportunity.
    opp = db.query(CRMOpportunity).filter(
        CRMOpportunity.id == opp_id,
        CRMOpportunity.organization_id == org_id,
        CRMOpportunity.is_deleted == False,
    ).first()
    if not opp:
        raise HTTPException(status_code=404, detail="Opportunity not found")

    if opp.owner_user_id and opp.owner_user_id != user_id:
        raise HTTPException(
            status_code=409,
            detail={
                "error": "already_claimed",
                "owner_user_id": opp.owner_user_id,
                "message": "This opportunity has already been claimed by another rep.",
            },
        )

    opp.owner_user_id = user_id
    opp.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(opp)

    log_audit(
        db, org_id, user_id, ACTION_UPDATE, "crm_opportunity",
        resource_id=opp.id,
        changes={"action": "claim", "owner_user_id": user_id},
        ip_address=get_client_ip(request),
    )
    return _opp_to_dict(opp)


# =============================================================================
# CONTACT ROLES — link contacts to opportunities with a relationship
# =============================================================================

VALID_RELATIONSHIPS = (
    "self", "mother", "father", "spouse", "sibling", "child",
    "friend", "guardian", "counselor", "other",
)
RELATIONSHIP_PATTERN = "^(" + "|".join(VALID_RELATIONSHIPS) + ")$"


class ContactRoleCreate(BaseModel):
    contact_id: str
    relationship_type: str = Field(..., pattern=RELATIONSHIP_PATTERN)
    is_primary: bool = False
    notes: Optional[str] = None


class ContactRoleUpdate(BaseModel):
    relationship_type: Optional[str] = Field(None, pattern=RELATIONSHIP_PATTERN)
    is_primary: Optional[bool] = None
    notes: Optional[str] = None


class ContactRoleResponse(BaseModel):
    id: str
    opportunity_id: str
    contact_id: str
    relationship_type: str
    is_primary: bool
    notes: Optional[str] = None
    contact_name: Optional[str] = None
    contact_phone: Optional[str] = None
    contact_email: Optional[str] = None
    created_at: datetime


def _role_to_dict(role: OpportunityContactRole) -> dict:
    contact = role.contact
    parts = [p for p in (
        getattr(contact, 'salutation', None),
        getattr(contact, 'first_name', None),
        getattr(contact, 'middle_name', None),
        getattr(contact, 'last_name', None),
        getattr(contact, 'suffix', None),
    ) if p] if contact else []
    return {
        "id": role.id,
        "opportunity_id": role.opportunity_id,
        "contact_id": role.contact_id,
        "relationship_type": role.relationship_type,
        "is_primary": role.is_primary,
        "notes": role.notes,
        "contact_name": " ".join(parts) if parts else None,
        "contact_phone": contact.phone if contact else None,
        "contact_email": contact.email if contact else None,
        "created_at": role.created_at.isoformat() if role.created_at else None,
    }


def _resolve_opp_id(opp_id: str, org_id: str, db: Session) -> str:
    """Resolve an opportunity identifier to an opportunity_id string.

    Opportunities can be either native CRMOpportunity (UUID id) or
    lead-backed (integer lead PK used as the opp id). This helper returns
    the canonical string id that should be stored on the role row.
    """
    # Native CRMOpportunity?
    try:
        exists = db.query(CRMOpportunity.id).filter(
            CRMOpportunity.id == opp_id,
            CRMOpportunity.organization_id == org_id,
        ).first()
        if exists:
            return opp_id
    except Exception:
        db.rollback()

    # Lead-backed: validate the lead exists
    if opp_id.isdigit():
        lead = db.query(CRMEnhancement.id).filter(
            CRMEnhancement.id == int(opp_id),
            CRMEnhancement.organization_id == org_id,
        ).first()
        if lead:
            return opp_id

    raise HTTPException(status_code=404, detail="Opportunity not found")


@router.get("/opportunities/{opp_id}/contact-roles")
async def list_contact_roles(
    opp_id: str = Path(...),
    db: Session = Depends(get_db),
    auth=Depends(get_user_or_api_key),
):
    """List all contacts linked to this opportunity."""
    org_id = get_org_id_for_user(auth, db)
    resolved_id = _resolve_opp_id(opp_id, org_id, db)

    roles = (
        db.query(OpportunityContactRole)
        .filter(
            OpportunityContactRole.opportunity_id == resolved_id,
            OpportunityContactRole.organization_id == org_id,
        )
        .order_by(OpportunityContactRole.is_primary.desc(), OpportunityContactRole.created_at)
        .all()
    )
    return {"contact_roles": [_role_to_dict(r) for r in roles]}


@router.post("/opportunities/{opp_id}/contact-roles", status_code=201)
async def add_contact_role(
    request: Request,
    body: ContactRoleCreate,
    opp_id: str = Path(...),
    db: Session = Depends(get_db),
    auth=Depends(get_user_or_api_key),
):
    """Link a contact to this opportunity with a relationship type."""
    org_id = get_org_id_for_user(auth, db)
    user_id = auth.id if hasattr(auth, "id") else None
    resolved_id = _resolve_opp_id(opp_id, org_id, db)

    # Validate contact belongs to same org
    contact = db.query(CRMContact).filter(
        CRMContact.id == body.contact_id,
        CRMContact.organization_id == org_id,
    ).first()
    if not contact:
        raise HTTPException(status_code=404, detail="Contact not found in this organization")

    # Check for duplicate
    existing = db.query(OpportunityContactRole).filter(
        OpportunityContactRole.opportunity_id == resolved_id,
        OpportunityContactRole.contact_id == body.contact_id,
    ).first()
    if existing:
        raise HTTPException(status_code=409, detail="Contact is already linked to this opportunity")

    # If marking as primary, unset any existing primary
    if body.is_primary:
        db.query(OpportunityContactRole).filter(
            OpportunityContactRole.opportunity_id == resolved_id,
            OpportunityContactRole.is_primary == True,
        ).update({"is_primary": False})

    role = OpportunityContactRole(
        id=str(uuid.uuid4()),
        organization_id=org_id,
        opportunity_id=resolved_id,
        contact_id=body.contact_id,
        relationship_type=body.relationship_type,
        is_primary=body.is_primary,
        notes=body.notes,
        created_by_user_id=user_id,
    )
    db.add(role)
    db.commit()
    db.refresh(role)

    log_audit(
        db, org_id, user_id, ACTION_CREATE, "opportunity_contact_role",
        resource_id=role.id, ip_address=get_client_ip(request),
        changes={"opportunity_id": resolved_id, "contact_id": body.contact_id, "relationship_type": body.relationship_type},
    )
    logger.info("Linked contact {} to opportunity {} as {}", body.contact_id, resolved_id, body.relationship_type)
    return _role_to_dict(role)


@router.patch("/opportunities/{opp_id}/contact-roles/{role_id}")
async def update_contact_role(
    request: Request,
    body: ContactRoleUpdate,
    opp_id: str = Path(...),
    role_id: str = Path(...),
    db: Session = Depends(get_db),
    auth=Depends(get_user_or_api_key),
):
    """Update relationship type, primary flag, or notes on a contact role."""
    org_id = get_org_id_for_user(auth, db)
    user_id = auth.id if hasattr(auth, "id") else None

    role = db.query(OpportunityContactRole).filter(
        OpportunityContactRole.id == role_id,
        OpportunityContactRole.organization_id == org_id,
    ).first()
    if not role:
        raise HTTPException(status_code=404, detail="Contact role not found")

    changes = body.model_dump(exclude_unset=True)

    # If promoting to primary, demote others
    if changes.get("is_primary"):
        db.query(OpportunityContactRole).filter(
            OpportunityContactRole.opportunity_id == role.opportunity_id,
            OpportunityContactRole.is_primary == True,
            OpportunityContactRole.id != role_id,
        ).update({"is_primary": False})

    for field, value in changes.items():
        setattr(role, field, value)

    db.commit()
    db.refresh(role)

    log_audit(
        db, org_id, user_id, ACTION_UPDATE, "opportunity_contact_role",
        resource_id=role.id, ip_address=get_client_ip(request),
        changes={"changed_fields": list(changes.keys())},
    )
    return _role_to_dict(role)


@router.delete("/opportunities/{opp_id}/contact-roles/{role_id}", status_code=204)
async def remove_contact_role(
    request: Request,
    opp_id: str = Path(...),
    role_id: str = Path(...),
    db: Session = Depends(get_db),
    auth=Depends(get_user_or_api_key),
):
    """Unlink a contact from this opportunity."""
    org_id = get_org_id_for_user(auth, db)
    user_id = auth.id if hasattr(auth, "id") else None

    role = db.query(OpportunityContactRole).filter(
        OpportunityContactRole.id == role_id,
        OpportunityContactRole.organization_id == org_id,
    ).first()
    if not role:
        raise HTTPException(status_code=404, detail="Contact role not found")

    db.delete(role)
    db.commit()

    log_audit(
        db, org_id, user_id, ACTION_DELETE, "opportunity_contact_role",
        resource_id=role_id, ip_address=get_client_ip(request),
    )
