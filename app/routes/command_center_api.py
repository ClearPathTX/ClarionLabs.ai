"""Command Center hero — read-only endpoints powering the dashboard.

Three endpoints back the v2.3 hero:

  GET /command-center/state-of-business  → ribbon chips + connections + starters
                                            + supplemental module_metrics
                                            (B.E.N./Sync/CRM headline metrics)
  GET /command-center/ads-insights       → latest SynthReportTakeaway for ads
  GET /command-center/module-briefs      → today's per-module briefs
                                            (Meta/Google/CTM) — drives the
                                            launcher-card status dot and
                                            inline headline metric

All three are pure SELECTs (or Redis GETs). Heavy lifting happens in the
Celery tasks under app/workers/{state_of_business,clarion_starter,
clarion_brief,synth_takeaway}_tasks.py. Cache-miss / empty-row paths
fall back so the hero never renders blank.

Epic 12 Phase 3.4/3.5 — Facility scoping
-----------------------------------------
All endpoints now resolve a `FacilityContext` via `get_facility_context`.
The dependency reads the `X-Facility-Id` header (auto-attached by the
frontend's `apiFetch`) and activates `app.current_facility_id` on the
session for RLS. Org admins in "all facilities" mode get `ctx.facility_id
is None` and see the org-aggregate payload.

For each endpoint:
  - state-of-business: org-scoped cache today (the writer in
    `state_of_business_tasks.py` is not yet facility-aware — tracked as
    a deferred follow-up). The response now carries a `facility_scope`
    block so the frontend can show the active facility name in the hero
    greeting. When `facility_id is None` (all-facilities mode), the
    response renders as today.
  - ads-insights: `synth_report_takeaways` has no `facility_id` column —
    takeaways are org-level. Pass through with `facility_scope` metadata.
  - module-briefs: filtered by `facility_id` when the brief was written
    with one. Legacy briefs (NULL facility_id) are returned to all
    facility scopes so launchers don't blink during the transition
    window. The clarion_brief worker (Phase 3.5) writes per-facility rows.
  - anomalies: notifications carry the campaign_id in `extra_data.entity.id`.
    When a facility is active, anomalies are filtered to campaigns within
    the facility's scope (default account or override campaign) via the
    FacilityResolver. All-facilities mode returns every anomaly.

Removed in v2.2: the `/overnight-brief` route. v2.3 reframes the brief
table as per-module daily briefs feeding the launcher cards instead of
the single right-rail panel.
The earlier `since-last-login` endpoint was removed in v2.1.
"""

import json
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends
from loguru import logger
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.facility_context import FacilityContext, get_facility_context
from app.core.security import block_reps, get_current_user
from app.core.tenant import TenantContext, get_tenant_context
from app.db.session import deactivate_rls_for_internal_user, get_db
from app.models.sqlalchemy_models import User
from app.services.cache_service import get_redis_client
from app.services.facility_resolver import FacilityResolver, get_facility_resolver


router = APIRouter()


# ---------------------------------------------------------------------------
# State of Business (ribbon + starters bundled together)
# ---------------------------------------------------------------------------

@router.get("/state-of-business", dependencies=[Depends(block_reps)])
async def state_of_business(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
    facility_ctx: FacilityContext = Depends(get_facility_context),
):
    """Return the ribbon chips + Console starters for the current org+facility.

    Read order:
      1. Redis (`state_of_business:{org_id}`, 20-min TTL) — hot cache.
      2. Postgres `command_center_snapshots` — warm fallback written by
         the same Celery refresh task. Lets us answer in <50ms even on
         a cold Redis without ever recomputing live in the request path.
      3. Empty payload + `state: warming` + a fire-and-forget refresh
         enqueue. The endpoint never blocks on a recompute.

    `state` field on the response:
      - `ready`   — Redis or snapshot returned a real payload
      - `warming` — nothing cached yet; refresh task was kicked, frontend
                    can keep its last-known data and retry shortly

    Phase 3.4 / Phase D: the response carries a `facility_scope` block
    describing the active facility (or `null` for org-admin all-facilities
    mode). As of Phase D the writer (`state_of_business_tasks.py`) IS
    facility-aware — it writes one snapshot per facility plus a NULL-facility
    aggregate row, and the chip values reflect the selected facility. The
    read path keys both the Redis cache and the snapshot row by facility,
    falling back to the org-aggregate when no specific facility is in scope.
    """
    deactivate_rls_for_internal_user(db, current_user)
    org_id = _resolve_org_id(ctx, current_user)
    if not org_id:
        return _empty_state_of_business(facility_ctx=facility_ctx)

    # "All my facilities" (mine) scope — a multi-facility non-admin viewing an
    # aggregate across only their own facilities. The state-of-business chips
    # (spend/CPL/CPM/conversions) are precomputed per single facility and can't
    # be honestly aggregated for an arbitrary subset (CPL/CPM are spend-weighted
    # averages with prior-period deltas). Rather than show wrong numbers or leak
    # the org-wide aggregate, return a labeled empty state telling the user to
    # pick a single facility. Whole-org admins (facility_ids is None,
    # facility_id is None) and single-facility users are unaffected.
    if facility_ctx is not None and facility_ctx.facility_ids:
        payload = _empty_state_of_business(facility_ctx=facility_ctx)
        payload["state"] = "scope_unsupported"
        payload["scope_message"] = (
            "Select a single facility to see business metrics. "
            "Combined metrics across multiple facilities aren't available yet."
        )
        payload["starters"] = _read_starters(db, org_id)
        return payload

    # Phase D — facility_id from the request scope (None = org-aggregate row).
    facility_id = facility_ctx.facility_id if facility_ctx else None

    payload = _read_state_of_business_cache(org_id, facility_id)
    source = "redis"
    if payload is None:
        payload = _read_state_of_business_snapshot(db, org_id, facility_id)
        source = "snapshot" if payload is not None else None

    if payload is None:
        logger.info(f"State-of-business cold for org {org_id} / facility {facility_id}; enqueueing async refresh")
        _enqueue_async_refresh(org_id)
        payload = _empty_state_of_business(facility_ctx=facility_ctx)
        payload["state"] = "warming"
    else:
        payload.setdefault("state", "ready")
        payload["source"] = source

    payload["starters"] = _read_starters(db, org_id)
    payload["facility_scope"] = _facility_scope(facility_ctx)
    return payload


def _read_state_of_business_snapshot(db: Session, org_id: str, facility_id: str | None = None) -> dict | None:
    """Read the snapshot for (org, facility) from command_center_snapshots.

    Phase D — matches the per-facility row, or the NULL-facility aggregate
    row when facility_id is None. `IS NOT DISTINCT FROM` handles the NULL
    comparison so the aggregate row matches when no facility is in scope.
    """
    try:
        row = db.execute(text("""
            SELECT payload FROM command_center_snapshots
            WHERE organization_id = :org
              AND facility_id IS NOT DISTINCT FROM :facility
            LIMIT 1
        """), {"org": org_id, "facility": facility_id}).fetchone()
    except Exception as e:
        logger.warning(f"command_center_snapshots read failed for {org_id}: {e}")
        return None
    if not row:
        return None
    raw = row[0]
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            return None
    return None


def _enqueue_async_refresh(org_id: str) -> None:
    """Best-effort fire-and-forget — kick the worker so the next request hits the cache.

    Lazy-imports the task so a Celery import failure never breaks the API.
    """
    try:
        from app.workers.state_of_business_tasks import refresh_state_of_business_cache
        refresh_state_of_business_cache.apply_async()
    except Exception as e:
        logger.warning(f"Failed to enqueue async state-of-business refresh for {org_id}: {e}")


def _sob_cache_key(org_id: str, facility_id: str | None) -> str:
    """Redis key for a (org, facility) state-of-business payload (Phase D).

    Must match the key the worker writes in state_of_business_tasks.py:
    `state_of_business:{org_id}:{facility_id or 'all'}`.
    """
    return f"state_of_business:{org_id}:{facility_id or 'all'}"


def _read_state_of_business_cache(org_id: str, facility_id: str | None = None) -> dict | None:
    redis = get_redis_client()
    if redis is None:
        return None
    raw = redis.get(_sob_cache_key(org_id, facility_id))
    if not raw:
        return None
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return None


def _write_state_of_business_cache(org_id: str, payload: dict, facility_id: str | None = None) -> None:
    redis = get_redis_client()
    if redis is None:
        return
    try:
        redis.setex(_sob_cache_key(org_id, facility_id), 20 * 60, json.dumps(payload))
    except Exception as e:
        logger.warning(f"State-of-business cache write failed for {org_id}: {e}")


# Ads-themed fallbacks — used when no clarion_starters rows exist for the org.
# v2.2: bumped from 4 to 6 to match the new 3×2 Console grid; each entry
# carries a `source` so the attribution badges still render under fallback.
_FALLBACK_STARTERS = [
    {"label": "Why is Meta CPM trending?",   "prompt": "Why is Meta CPM trending where it is this week, and which campaigns are most affected?", "icon": "trending-up",   "source": "META"},
    {"label": "Where can I scale spend?",    "prompt": "Where is there headroom to scale paid spend this week without hurting CPL?",              "icon": "target",        "source": "GOOGLE"},
    {"label": "Which campaigns to pause?",   "prompt": "Which active campaigns should I pause this week based on efficiency?",                    "icon": "pause",         "source": "META"},
    {"label": "What's my best Google ad?",   "prompt": "Which Google Ads campaigns have the best CPL this week, and what's driving them?",         "icon": "search",        "source": "GOOGLE"},
    {"label": "Lead-to-VOB conversion?",     "prompt": "How is my lead-to-VOB conversion rate trending this week, and where is the drop-off?",     "icon": "users",         "source": "PIPELINE"},
    {"label": "What needs my attention?",    "prompt": "What's the single most urgent thing in my ads data right now?",                            "icon": "alert-octagon", "source": "BRIEF"},
]


def _read_starters(db: Session, org_id: str) -> list[dict]:
    """Read today's Console starters for an org. Falls back to the static set.

    v2.2: cap is 6 (was 4). Selects the new `source` column too — the
    Console renders it as a small attribution badge inside each chip.

    Starters are org-scoped today (no facility_id on the table). When a
    per-facility starter pipeline lands, this helper will accept a
    `facility_id` arg and the underlying SELECT will scope on it.
    """
    rows = db.execute(text("""
        SELECT label, prompt, icon, source
        FROM clarion_starters
        WHERE organization_id = :org AND expires_at > NOW()
        ORDER BY rank ASC
        LIMIT 6
    """), {"org": org_id}).fetchall()
    if not rows:
        return _FALLBACK_STARTERS
    return [
        {
            "label": r[0],
            "prompt": r[1],
            "icon": r[2] or "sparkles",
            "source": r[3],  # nullable; frontend hides badge when None
        }
        for r in rows
    ]


def _facility_scope(facility_ctx: FacilityContext | None) -> dict | None:
    """Render the facility metadata for the response.

    Frontend consumes `facility_scope.name` to show the active facility
    in the hero greeting, and `facility_scope.id` to detect "all
    facilities" mode (None) vs a single-facility selection.
    """
    if facility_ctx is None or facility_ctx.facility is None:
        return None
    f = facility_ctx.facility
    return {
        "id": str(f.id),
        "name": f.name,
    }


def _facility_name_map(db: Session, org_id: str) -> dict[str, str]:
    """Return {facility_id: name} for the org's active facilities.

    Used to attach a per-item facility pill ({id, name}) to briefs /
    anomalies / Today's-Signal items when the org is faceted. One small
    query per request; ids absent from the map (archived/legacy) resolve to
    None so the caller can omit the pill.
    """
    try:
        rows = db.execute(text("""
            SELECT id, name FROM facilities
            WHERE organization_id = :org AND is_active = true
        """), {"org": org_id}).fetchall()
        return {str(r[0]): r[1] for r in rows}
    except Exception as e:  # noqa: BLE001
        logger.warning(f"facility name map failed for org {org_id}: {e}")
        return {}


def _facility_pill(facility_id, name_map: dict[str, str]) -> dict | None:
    """Build a {id, name} pill from a row's facility_id + the name map, or
    None for NULL-facility (org-level / unattributed) rows."""
    if not facility_id:
        return None
    fid = str(facility_id)
    name = name_map.get(fid)
    if not name:
        return None
    return {"id": fid, "name": name}


def _facility_roster(name_map: dict[str, str]) -> list[dict]:
    """The org's active facilities as [{id, name}], sorted by name. Empty for
    org-level-only orgs. The frontend uses this to populate the Pulse facility
    filter and to decide whether to show per-item facility pills at all."""
    return [
        {"id": fid, "name": name}
        for fid, name in sorted(name_map.items(), key=lambda kv: kv[1] or "")
    ]


def _empty_state_of_business(*, facility_ctx: FacilityContext | None = None) -> dict:
    """Empty-shell payload for orgs with no context resolved yet.

    `module_metrics` is included as an empty dict so the frontend can
    safely `?.[id]` into it without null checks. Real values populate
    only when the cache has them (post-refresh)."""
    return {
        "computed_at": datetime.now(timezone.utc).isoformat(),
        "window_days": 7,
        "connections": {"meta": False, "googleads": False, "salesforce": False, "ctm": False},
        "chips": [],
        "starters": _FALLBACK_STARTERS,
        "module_metrics": {},
        "facility_scope": _facility_scope(facility_ctx),
    }


# ---------------------------------------------------------------------------
# Ads Insights & Recommendations
# ---------------------------------------------------------------------------

# Report types we surface in the hero. Preference order (best → worst):
#   "combined" > "google_ads" > "meta_ads"
# When no `combined` row exists in the freshness window, we merge the
# per-platform rows into a single payload so the user always sees a
# cross-platform view.
_ADS_REPORT_TYPES = ("combined", "google_ads", "meta_ads")
# Synth takeaways run weekly (Monday 06:00 UTC). 30 days gives us a safe
# margin if a generation slot is missed — better to show 3-week-old
# insights than nothing at all.
_INSIGHTS_FRESHNESS_DAYS = 30


@router.get("/ads-insights", dependencies=[Depends(block_reps)])
async def ads_insights(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
    facility_ctx: FacilityContext = Depends(get_facility_context),
):
    """Return the latest Clarion ads insights + recommended actions.

    Reads from `synth_report_takeaways` — generated weekly by
    `app.workers.synth_takeaway_tasks.generate_synth_takeaways` (Monday 06:00).
    Filters to ads-relevant report types only.

    Resolution order:
      1. Latest `combined` row in the freshness window — return as-is.
      2. Else, latest `google_ads` + latest `meta_ads` — merge into one payload.
      3. Else, empty state (frontend renders the "Generate one in SynthReport" CTA).

    Phase D: synth_report_takeaways now carries facility_id and the worker
    generates per-facility takeaways, so reads are scoped to the active
    facility (NULL-facility aggregate row when no facility is in scope). The
    `facility_scope` block still tells the frontend which facility is shown.
    """
    deactivate_rls_for_internal_user(db, current_user)
    org_id = _resolve_org_id(ctx, current_user)
    if not org_id:
        out = _empty_ads_insights()
        out["facility_scope"] = _facility_scope(facility_ctx)
        return out

    # "Today's Signal" is a TOP-N PREVIEW of Pulse: the highest-priority
    # insights + actions across every facility the user can access, each tagged
    # with its facility pill. This is NOT an org-aggregate narrative — it
    # surfaces the real per-facility Pulse items so a multi-facility manager
    # (or an admin on "all") sees the most urgent things and which facility
    # each belongs to. The full breakdown lives in Pulse.
    #
    # Facility scope resolution:
    #   - single facility   → that facility's takeaway (+ legacy NULL aggregate)
    #   - "mine" (a list)    → each of the user's facilities' takeaways
    #   - "all" (admin)      → every facility's takeaway (+ aggregate)
    #   - org-level-only org → the single NULL-facility aggregate row (legacy)
    name_map = _facility_name_map(db, org_id)
    out = _build_signal_preview(db, org_id, facility_ctx, name_map)
    out["facility_scope"] = _facility_scope(facility_ctx)
    out["facilities"] = _facility_roster(name_map)
    return out


# Top-N caps for the Today's Signal preview. The full set lives in Pulse.
_SIGNAL_MAX_INSIGHTS = 6
_SIGNAL_MAX_ACTIONS = 6
# Insight severity / action priority → rank (lower = more urgent). Tolerates the
# raw worker vocabulary ("CRITICAL"/"HIGH") and the frontend palette
# ("urgent"/"watch"/"info").
_INSIGHT_SEV_RANK = {
    "critical": 0, "urgent": 0, "high": 0,
    "warning": 1, "watch": 1, "medium": 1, "moderate": 1,
    "info": 2, "low": 2, "good": 2,
}


def _signal_rank(value) -> int:
    """Map a severity/priority value (str or int) to a sort rank."""
    if isinstance(value, (int, float)):
        return int(value)  # action priority 1 = highest
    if not value:
        return 9
    return _INSIGHT_SEV_RANK.get(str(value).strip().lower(), 5)


def _build_signal_preview(
    db: Session,
    org_id: str,
    facility_ctx: FacilityContext | None,
    name_map: dict[str, str],
) -> dict:
    """Gather the freshest takeaway per accessible facility, tag each
    insight/action with its facility pill, sort by severity/priority, and
    return the top-N as the Today's Signal preview."""
    # Resolve which facility ids to pull. None in the list = the org-aggregate
    # row (org-level-only orgs, or legacy). For faceted scopes we pull each
    # facility's own row.
    if facility_ctx is None:
        scope_facility_ids: list[str | None] = [None]
    elif facility_ctx.facility_ids:
        scope_facility_ids = list(facility_ctx.facility_ids)
    elif facility_ctx.facility_id:
        scope_facility_ids = [facility_ctx.facility_id]
    else:
        # Whole-org admin ("all") OR org-level-only. If the org is faceted,
        # pull every facility's row; otherwise the NULL-aggregate row.
        faceted_ids = [fid for fid in name_map.keys()]
        scope_facility_ids = faceted_ids if faceted_ids else [None]

    all_insights: list[dict] = []
    all_actions: list[dict] = []
    newest_generated_at = None
    takeaway_id: int | None = None

    for fid in scope_facility_ids:
        # Prefer combined, else google+meta merged — same precedence as before,
        # but per facility.
        row = _latest_takeaway(db, org_id, "combined", fid)
        report_type = "combined"
        if row:
            shaped = _shape_takeaway(row, "combined")
        else:
            g = _latest_takeaway(db, org_id, "google_ads", fid)
            m = _latest_takeaway(db, org_id, "meta_ads", fid)
            if not g and not m:
                continue
            shaped = _merge_takeaways(g, m)
            report_type = "merged"
        pill = _facility_pill(fid, name_map)
        for ins in shaped.get("insights", []):
            ins = {**ins, "facility": pill}
            all_insights.append(ins)
        for act in shaped.get("recommended_actions", []):
            act = {**act, "facility": pill}
            all_actions.append(act)
        if takeaway_id is None and shaped.get("takeaway_id"):
            takeaway_id = shaped["takeaway_id"]
        ga = shaped.get("generated_at")
        if ga and (newest_generated_at is None or ga > newest_generated_at):
            newest_generated_at = ga

    if not all_insights and not all_actions:
        return _empty_ads_insights()

    all_insights.sort(key=lambda it: _signal_rank(it.get("severity") or it.get("category")))
    all_actions.sort(key=lambda it: _signal_rank(it.get("priority")))

    return {
        "state": "ready",
        "report_type": "signal",
        "generated_at": newest_generated_at,
        "period_start": None,
        "period_end": None,
        "model_used": None,
        "insights": all_insights[:_SIGNAL_MAX_INSIGHTS],
        "recommended_actions": all_actions[:_SIGNAL_MAX_ACTIONS],
        "takeaway_id": takeaway_id,
        "takeaway_ids": {"google": None, "meta": None},
    }


def _latest_takeaway(db: Session, org_id: str, report_type: str, facility_id: str | None = None):
    """Return the most-recent non-stale takeaway row for the given report type.

    Selects `id` last (as row[7]) so the existing _shape_takeaway / _merge
    indexers don't shift. The id is exposed on the API response so the
    frontend can pass it back to /analyst/chat as `context_takeaway_id` and
    have Clarion ground its expansion in the original takeaway.

    Phase D — the synth-takeaway worker already generates per-facility rows
    (facility_id column + per-facility loop). Filter by the requested facility,
    matching the NULL-facility aggregate row when no facility is in scope via
    `IS NOT DISTINCT FROM`.
    """
    return db.execute(text("""
        SELECT report_type, generated_at, period_start, period_end,
               model_used, insights, recommended_actions, id
        FROM synth_report_takeaways
        WHERE organization_id = :org
          AND report_type = :rt
          AND facility_id IS NOT DISTINCT FROM :facility
          AND generated_at >= NOW() - (:fresh_days || ' days')::INTERVAL
        ORDER BY generated_at DESC
        LIMIT 1
    """), {
        "org": org_id,
        "rt": report_type,
        "facility": facility_id,
        "fresh_days": _INSIGHTS_FRESHNESS_DAYS,
    }).fetchone()


def _shape_takeaway(row, report_type: str) -> dict:
    """Shape a single SynthReportTakeaway row into the hero response."""
    return {
        "state": "ready",
        "report_type": report_type,
        "generated_at": row[1].isoformat() if row[1] else None,
        "period_start": row[2].isoformat() if row[2] else None,
        "period_end": row[3].isoformat() if row[3] else None,
        "model_used": row[4],
        "insights": _coerce_jsonb_list(row[5]),
        "recommended_actions": _coerce_jsonb_list(row[6]),
        "takeaway_id": row[7],
    }


def _merge_takeaways(google_row, meta_row) -> dict:
    """Merge separate google_ads + meta_ads rows into one hero payload.

    Insights and actions are concatenated. We tag each insight's `category`
    field so the frontend can show a `META · …` or `GOOGLE · …` eyebrow.
    Actions are interleaved by priority then platform so neither side
    monopolizes the top of the list.
    """
    google_insights = _tag_platform(_coerce_jsonb_list(google_row[5] if google_row else None), "Google")
    meta_insights = _tag_platform(_coerce_jsonb_list(meta_row[5] if meta_row else None), "Meta")
    google_actions = _tag_platform(_coerce_jsonb_list(google_row[6] if google_row else None), "Google")
    meta_actions = _tag_platform(_coerce_jsonb_list(meta_row[6] if meta_row else None), "Meta")

    # Pick the freshest generated_at + the model_used from whichever was newer.
    primary = google_row if (
        google_row and (not meta_row or (google_row[1] or datetime.min) >= (meta_row[1] or datetime.min))
    ) else meta_row

    return {
        "state": "ready",
        "report_type": "merged",
        "generated_at": primary[1].isoformat() if primary and primary[1] else None,
        "period_start": primary[2].isoformat() if primary and primary[2] else None,
        "period_end": primary[3].isoformat() if primary and primary[3] else None,
        "model_used": primary[4] if primary else None,
        "insights": (google_insights + meta_insights)[:8],         # cap so the panel doesn't grow forever
        "recommended_actions": _interleave(google_actions, meta_actions)[:8],
        # When merged, expose the freshest source's id as the canonical
        # takeaway_id (used by the analyst's grounding context). The map
        # keeps both ids accessible if a future surface wants per-platform
        # citations.
        "takeaway_id": primary[7] if primary else None,
        "takeaway_ids": {
            "google": google_row[7] if google_row else None,
            "meta":   meta_row[7]   if meta_row else None,
        },
    }


def _tag_platform(items: list[dict], platform: str) -> list[dict]:
    """Prefix each item's category with `<PLATFORM> · ` so the frontend can
    render the platform badge without inventing one. No-op if category
    already starts with the platform name."""
    out = []
    for it in items:
        if not isinstance(it, dict):
            continue
        cat = (it.get("category") or "").strip()
        if cat.lower().startswith(platform.lower()):
            new_cat = cat
        elif cat:
            new_cat = f"{platform.upper()} · {cat}"
        else:
            new_cat = platform.upper()
        out.append({**it, "category": new_cat})
    return out


def _interleave(a: list[dict], b: list[dict]) -> list[dict]:
    """Round-robin interleave two lists. Stable. Used to mix Google + Meta
    actions so the top of the list is never one-platform-only."""
    merged: list[dict] = []
    for i in range(max(len(a), len(b))):
        if i < len(a):
            merged.append(a[i])
        if i < len(b):
            merged.append(b[i])
    return merged


def _coerce_jsonb_list(raw: Any) -> list[dict]:
    """JSONB columns come back already-parsed in psycopg2/3, but some drivers
    return strings. Normalize to a list."""
    if raw is None:
        return []
    if isinstance(raw, list):
        return raw
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, list) else []
        except json.JSONDecodeError:
            return []
    return []


def _empty_ads_insights() -> dict:
    """Empty-state payload. The frontend renders a CTA pointing at SynthReport."""
    return {
        "state": "empty",
        "report_type": None,
        "generated_at": None,
        "period_start": None,
        "period_end": None,
        "model_used": None,
        "insights": [],
        "recommended_actions": [],
        "takeaway_id": None,
        "takeaway_ids": {"google": None, "meta": None},
    }


# ---------------------------------------------------------------------------
# Module Briefs (v2.3)
# ---------------------------------------------------------------------------
#
# One brief per (org, module, day) for module IN ('meta','googleads','ctm').
# Drives the colored status dot and the inline headline metric on each
# module's launcher card on the Command Center.
#
# Generated daily 03:30 UTC by app.workers.clarion_brief_tasks.generate_module_briefs.
# Read at page-load via this endpoint — single SELECT per request.
#
# Phase 3.5: when a facility column exists on clarion_briefs, the worker
# writes one row per (org, facility, module, day). The read here filters
# to the current facility (or all when facility_id is None for org-admin
# aggregate mode). Legacy NULL-facility rows are also returned during the
# transition window so the launcher card doesn't blank out for orgs that
# haven't been backfilled yet.
# ---------------------------------------------------------------------------

_BRIEF_MODULES = ("meta", "googleads", "ctm")


@router.get("/module-briefs")
async def module_briefs(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
    facility_ctx: FacilityContext = Depends(get_facility_context),
):
    """Return today's module briefs as a map keyed by module slug.

    Response shape:
      {
        "meta":      { severity, headline, body, seed_question, headline_metric } | null,
        "googleads": ... | null,
        "ctm":       ... | null,
        "facility_scope": { id, name } | null
      }

    A null slot means no fresh brief is available for that module today
    — the launcher card defaults to a green status dot and falls back to
    its supplemental metric (if any) from the state-of-business cache.

    Phase 3.5: when `facility_ctx.facility_id` is set, rows are filtered
    to that facility OR legacy NULL-facility rows. In all-facilities mode
    (facility_id is None), every facility's rows are returned and the
    freshest-per-module wins via the DESC sort.
    """
    deactivate_rls_for_internal_user(db, current_user)
    org_id = _resolve_org_id(ctx, current_user)
    if not org_id:
        out = _empty_module_briefs()
        out["facility_scope"] = _facility_scope(facility_ctx)
        return out

    rows = _select_module_briefs(
        db,
        org_id,
        facility_ctx.facility_id,
        facility_ids=getattr(facility_ctx, "facility_ids", None),
    )
    name_map = _facility_name_map(db, org_id)

    # Per-module map (backward-compatible): the freshest brief per module,
    # used by the launcher cards which only show one status per module. Rows
    # are sorted generated_at DESC, so the first row per module wins.
    payload: dict[str, Any] = _empty_module_briefs()
    # Flat list (Phase: per-facility breakdown): EVERY fresh brief, each tagged
    # with its facility pill, so the Pulse view can render the full faceted
    # breakdown instead of one arbitrary facility's brief per module.
    briefs: list[dict[str, Any]] = []
    for row in rows:
        module = row[0]
        if module not in _BRIEF_MODULES:
            continue
        item = {
            "id": row[8],  # context_brief_id for the analyst
            "module": module,
            "severity": row[1],
            "headline": row[2],
            "body": row[3],
            "seed_question": row[4],
            "related_module_path": row[5],
            "headline_metric": _coerce_headline_metric(row[6]),
            "generated_at": row[7].isoformat() if row[7] else None,
            "facility": _facility_pill(row[9], name_map),
        }
        briefs.append(item)
        if payload[module] is None:
            payload[module] = item  # freshest-per-module for the launcher cards
    payload["briefs"] = briefs
    payload["facility_scope"] = _facility_scope(facility_ctx)
    payload["facilities"] = _facility_roster(name_map)
    return payload


def _select_module_briefs(
    db: Session,
    org_id: str,
    facility_id: str | None,
    facility_ids: list | None = None,
):
    """Read module briefs for org+facility.

    Filtering strategy:
      - facility_id None AND facility_ids None (whole-org / all-facilities):
        return every row for the org — every facility's brief plus legacy NULL.
      - facility_ids set ("All my facilities"): return rows whose facility_id
        is in the user's set OR is NULL (legacy). The IN-list aggregates the
        briefs across only the user's own facilities.
      - facility_id set (single facility): rows matching it OR NULL. Legacy
        NULL rows stay visible during the transition window.
    """
    if facility_id is None and not facility_ids:
        return db.execute(text("""
            SELECT module, severity, headline, body, seed_question,
                   related_module_path, headline_metric, generated_at, id,
                   facility_id
            FROM clarion_briefs
            WHERE organization_id = :org
              AND module IS NOT NULL
              AND expires_at > NOW()
            ORDER BY generated_at DESC
        """), {"org": org_id}).fetchall()
    if facility_ids:
        return db.execute(text("""
            SELECT module, severity, headline, body, seed_question,
                   related_module_path, headline_metric, generated_at, id,
                   facility_id
            FROM clarion_briefs
            WHERE organization_id = :org
              AND module IS NOT NULL
              AND expires_at > NOW()
              AND (facility_id = ANY(:facs) OR facility_id IS NULL)
            ORDER BY generated_at DESC
        """), {"org": org_id, "facs": list(facility_ids)}).fetchall()
    return db.execute(text("""
        SELECT module, severity, headline, body, seed_question,
               related_module_path, headline_metric, generated_at, id,
               facility_id
        FROM clarion_briefs
        WHERE organization_id = :org
          AND module IS NOT NULL
          AND expires_at > NOW()
          AND (facility_id = :fac OR facility_id IS NULL)
        ORDER BY generated_at DESC
    """), {"org": org_id, "fac": facility_id}).fetchall()


def _empty_module_briefs() -> dict:
    """Stable map shape — every module key is present, defaulted to None."""
    return {m: None for m in _BRIEF_MODULES}


def _coerce_headline_metric(raw: Any) -> dict | None:
    """JSONB columns may come back parsed (psycopg2/3) or as strings.
    Normalize to a dict; reject anything malformed."""
    if raw is None:
        return None
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else None
        except json.JSONDecodeError:
            return None
    return None


# ---------------------------------------------------------------------------
# Live Anomalies (Pulse "Live Anomalies" band)
# ---------------------------------------------------------------------------
#
# Read-side companion to the anomaly detector (app/workers/anomaly_detection_tasks.py).
# The detector inserts one notifications row per user per fired anomaly (fan-out
# for the bell-icon inbox); this endpoint collapses that fan-out back into one
# row per anomaly using DISTINCT ON the dedupe_key carried in extra_data.
#
# Sorted critical → warning → info, then most recent first. Returns at most 10.
#
# Phase 3.5: anomalies are filtered to the current facility's scope when one
# is selected. The notifications table has no facility_id column, but
# `extra_data.entity.id` carries the campaign_id the anomaly fired on. We
# use the FacilityResolver to derive the campaign-id whitelist for the
# active facility (its default account's campaigns + any override
# campaigns) and post-filter rows in Python. All-facilities mode skips
# the filter and returns every anomaly.
# ---------------------------------------------------------------------------

_ANOMALY_WINDOW_HOURS = 48
_ANOMALY_MAX_ROWS = 10


@router.get("/anomalies")
async def live_anomalies(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
    facility_ctx: FacilityContext = Depends(get_facility_context),
    resolver: FacilityResolver = Depends(get_facility_resolver),
):
    """Return deduped anomalies for the current org over the last 48h.

    Response shape:
      { "anomalies": [ { id, severity, title, message, created_at,
                         platform, metric, metric_label, entity,
                         current_value, baseline_mean, z_score, delta_pct,
                         band_before, band_after, confidence,
                         suggested_investigation, seed_prompt } ],
        "facility_scope": { id, name } | null }
    """
    deactivate_rls_for_internal_user(db, current_user)
    org_id = _resolve_org_id(ctx, current_user)
    if not org_id:
        return {"anomalies": [], "facility_scope": _facility_scope(facility_ctx)}

    facility_id = facility_ctx.facility_id if facility_ctx else None

    # Phase D — anomalies now carry a stamped facility_id (the detector
    # resolves each alert's campaign/account → facility). When a specific
    # facility is in scope, match rows stamped for it OR legacy/unattributed
    # rows (facility_id IS NULL) — the latter still go through the resolver
    # post-filter below so nothing pre-Phase-D silently vanishes. All-
    # facilities mode (facility_id is None) keeps the full set.
    facility_sql = ""
    params = {"org": org_id, "hours": _ANOMALY_WINDOW_HOURS}
    _facility_ids = getattr(facility_ctx, "facility_ids", None) if facility_ctx else None
    if _facility_ids:
        # "All my facilities" — match any of the user's facilities OR legacy
        # unattributed rows (resolver post-filter below still applies).
        facility_sql = "AND (facility_id = ANY(:facilities) OR facility_id IS NULL)"
        params["facilities"] = list(_facility_ids)
    elif facility_id is not None:
        facility_sql = "AND (facility_id = :facility OR facility_id IS NULL)"
        params["facility"] = facility_id

    rows = db.execute(text(f"""
        SELECT DISTINCT ON (extra_data->>'dedupe_key')
               id, severity, title, message, created_at, extra_data, facility_id
        FROM notifications
        WHERE organization_id = :org
          AND notification_type = 'anomaly_detected'
          AND created_at >= NOW() - make_interval(hours => :hours)
          AND created_at <= NOW()
          {facility_sql}
        ORDER BY extra_data->>'dedupe_key', created_at DESC
    """), params).fetchall()

    severity_rank = {"critical": 0, "warning": 1, "info": 2}
    items: list[dict] = []
    name_map = _facility_name_map(db, org_id)

    # Precompute the per-platform campaign whitelist when a facility is
    # active. None means "no filter" (all-facilities mode).
    facility_filter = _build_facility_anomaly_filter(facility_ctx, resolver)

    for row in rows:
        extra = _coerce_extra_data(row[5])
        # Rows already stamped with THIS facility are confirmed in-scope — skip
        # the resolver post-filter for them. Only NULL-facility (legacy /
        # unattributed) rows still need the campaign-whitelist check.
        row_facility_id = row[6]
        if (
            facility_filter is not None
            and row_facility_id is None
            and not _anomaly_in_facility(extra, facility_filter)
        ):
            continue
        items.append({
            "id": row[0],
            "severity": row[1] or "info",
            "title": row[2],
            "message": row[3],
            "created_at": row[4].isoformat() if row[4] else None,
            "platform": extra.get("platform"),
            "metric": extra.get("metric"),
            "metric_label": extra.get("metric_label"),
            "entity": extra.get("entity"),
            "current_value": extra.get("current_value"),
            "baseline_mean": extra.get("baseline_mean"),
            "z_score": extra.get("z_score"),
            "delta_pct": extra.get("delta_pct"),
            "band_before": extra.get("band_before"),
            "band_after": extra.get("band_after"),
            "confidence": extra.get("confidence"),
            "suggested_investigation": extra.get("suggested_investigation"),
            "seed_prompt": extra.get("seed_prompt"),
            "facility": _facility_pill(row_facility_id, name_map),
        })

    items.sort(key=lambda it: (
        severity_rank.get(it["severity"], 9),
        -(datetime.fromisoformat(it["created_at"]).timestamp()
          if it["created_at"] else 0),
    ))
    return {
        "anomalies": items[:_ANOMALY_MAX_ROWS],
        "facility_scope": _facility_scope(facility_ctx),
        "facilities": _facility_roster(name_map),
    }


# Anomalies fire on these platforms. Maps the platform stored in
# notifications.extra_data to the resolver's platform key.
_ANOMALY_PLATFORM_TO_RESOLVER_KEY = {
    "google_ads": "google",
    "meta_ads":   "meta",
}


def _build_facility_anomaly_filter(
    facility_ctx: FacilityContext | None,
    resolver: FacilityResolver | None,
) -> dict[str, set[str]] | None:
    """Build the per-platform campaign whitelist for the current facility.

    Returns None when no filter should be applied (all-facilities mode or
    no facility context). Otherwise returns a dict keyed by the platform
    name as it appears in notifications.extra_data ('google_ads', 'meta_ads')
    whose values are the set of campaign IDs that belong to the active
    facility (either by account ownership or by an explicit campaign
    override).
    """
    if facility_ctx is None or facility_ctx.facility_id is None:
        return None
    if resolver is None:
        return None

    facility_id = facility_ctx.facility_id
    whitelist: dict[str, set[str]] = {}

    for anomaly_platform, resolver_key in _ANOMALY_PLATFORM_TO_RESOLVER_KEY.items():
        try:
            default_accounts, override_campaigns = resolver.get_facility_campaign_scope(
                facility_id, resolver_key,
            )
        except Exception as e:  # pragma: no cover — defensive
            logger.warning(
                f"Failed to resolve campaign scope for facility {facility_id} "
                f"platform {resolver_key}: {e}"
            )
            default_accounts, override_campaigns = [], []
        whitelist[anomaly_platform] = {
            # Cast to string — extra_data is JSONB, all entity ids come
            # out as text.
            str(c) for c in override_campaigns
        }
        # Also stash the account ids so callers can fall back when the
        # anomaly was logged at account-level (rare, but the detector
        # supports it). Stored under a special pseudo-key per platform.
        whitelist[f"{anomaly_platform}:accounts"] = {str(a) for a in default_accounts}

    return whitelist


def _anomaly_in_facility(
    extra: dict, facility_filter: dict[str, set[str]]
) -> bool:
    """Return True when an anomaly belongs to the current facility scope.

    Logic:
      - Pull `platform` and `entity.id` / `entity.type` from extra_data.
      - When platform is unknown (e.g. salesforce_leads), keep the
        anomaly visible — facility filtering only applies to the ads
        platforms the resolver knows about.
      - When entity.type is 'campaign' (typical case): the entity.id must
        be in the per-platform campaign whitelist for this facility.
      - When entity.type is 'account': allow it through if the account
        belongs to this facility (default account whitelist).
      - Anything else (no entity, unknown type): keep visible — defensive
        default during the transition window.
    """
    platform = extra.get("platform")
    if not platform or platform not in _ANOMALY_PLATFORM_TO_RESOLVER_KEY:
        return True  # non-ads anomaly; not facility-filterable today

    entity = extra.get("entity") or {}
    entity_id = entity.get("id")
    entity_type = (entity.get("type") or "").lower()

    if not entity_id:
        return True  # no entity to filter on; keep visible

    campaign_set = facility_filter.get(platform) or set()
    account_set = facility_filter.get(f"{platform}:accounts") or set()

    if entity_type == "campaign":
        # If the facility has at least one default account on this
        # platform AND no explicit overrides, every campaign in that
        # account passes — but the detector only stores campaign_id, not
        # the parent account_id. So we can only filter precisely when the
        # facility has campaign-level overrides defined. For the common
        # case (facility owns the whole account), the whitelist is empty
        # and we keep the row visible — that's the safe default until
        # campaign-id → facility resolution lands at write time on the
        # detector (a separate ticket).
        if not campaign_set:
            return True
        return str(entity_id) in campaign_set

    if entity_type == "account":
        if not account_set:
            return True
        return str(entity_id) in account_set

    return True


def _coerce_extra_data(raw: Any) -> dict:
    if raw is None:
        return {}
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


# ---------------------------------------------------------------------------
# Helpers — org resolution shared across all endpoints
# ---------------------------------------------------------------------------

def _resolve_org_id(ctx: TenantContext, current_user: User) -> str | None:
    """Pick the org_id to scope a hero query by.

    SaaS users always have ctx.org_id from their token. Internal users may
    or may not have an explicit org context — when they don't, we fall back
    to their first active membership so the hero still surfaces something
    useful (rather than rendering empty).
    """
    if ctx and ctx.org_id:
        return ctx.org_id
    if current_user.user_type == "internal":
        return _first_internal_org(current_user.id)
    return None


def _first_internal_org(user_id: int) -> str | None:
    """Best-effort lookup: return the first active org membership for the user.

    Internal users without explicit org context land on the first org they
    belong to. Hero panels stay non-blank without forcing the user to pick.
    """
    from app.db.session import SessionLocal
    db = SessionLocal()
    try:
        row = db.execute(text("""
            SELECT organization_id FROM organization_members
            WHERE user_id = :uid AND status = 'active'
            ORDER BY created_at ASC LIMIT 1
        """), {"uid": user_id}).fetchone()
        return row[0] if row else None
    finally:
        db.close()
