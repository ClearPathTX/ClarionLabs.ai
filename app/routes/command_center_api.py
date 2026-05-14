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

from app.core.security import block_reps, get_current_user
from app.core.tenant import TenantContext, get_tenant_context
from app.db.session import deactivate_rls_for_internal_user, get_db
from app.models.sqlalchemy_models import User
from app.services.cache_service import get_redis_client


router = APIRouter()


# ---------------------------------------------------------------------------
# State of Business (ribbon + starters bundled together)
# ---------------------------------------------------------------------------

@router.get("/state-of-business", dependencies=[Depends(block_reps)])
async def state_of_business(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Return the ribbon chips + Console starters for the current org.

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
    """
    deactivate_rls_for_internal_user(db, current_user)
    org_id = _resolve_org_id(ctx, current_user)
    if not org_id:
        return _empty_state_of_business()

    payload = _read_state_of_business_cache(org_id)
    source = "redis"
    if payload is None:
        payload = _read_state_of_business_snapshot(db, org_id)
        source = "snapshot" if payload is not None else None

    if payload is None:
        logger.info(f"State-of-business cold for org {org_id}; enqueueing async refresh")
        _enqueue_async_refresh(org_id)
        payload = _empty_state_of_business()
        payload["state"] = "warming"
    else:
        payload.setdefault("state", "ready")
        payload["source"] = source

    payload["starters"] = _read_starters(db, org_id)
    return payload


def _read_state_of_business_snapshot(db: Session, org_id: str) -> dict | None:
    """Read the latest snapshot for the org from command_center_snapshots."""
    try:
        row = db.execute(text("""
            SELECT payload FROM command_center_snapshots
            WHERE organization_id = :org
            LIMIT 1
        """), {"org": org_id}).fetchone()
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


def _read_state_of_business_cache(org_id: str) -> dict | None:
    redis = get_redis_client()
    if redis is None:
        return None
    raw = redis.get(f"state_of_business:{org_id}")
    if not raw:
        return None
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return None


def _write_state_of_business_cache(org_id: str, payload: dict) -> None:
    redis = get_redis_client()
    if redis is None:
        return
    try:
        redis.setex(f"state_of_business:{org_id}", 20 * 60, json.dumps(payload))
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


def _empty_state_of_business() -> dict:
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
):
    """Return the latest Clarion ads insights + recommended actions.

    Reads from `synth_report_takeaways` — generated weekly by
    `app.workers.synth_takeaway_tasks.generate_synth_takeaways` (Monday 06:00).
    Filters to ads-relevant report types only.

    Resolution order:
      1. Latest `combined` row in the freshness window — return as-is.
      2. Else, latest `google_ads` + latest `meta_ads` — merge into one payload.
      3. Else, empty state (frontend renders the "Generate one in SynthReport" CTA).
    """
    deactivate_rls_for_internal_user(db, current_user)
    org_id = _resolve_org_id(ctx, current_user)
    if not org_id:
        return _empty_ads_insights()

    # Step 1: prefer combined.
    combined = _latest_takeaway(db, org_id, "combined")
    if combined:
        return _shape_takeaway(combined, "combined")

    # Step 2: merge google_ads + meta_ads if either exists.
    google = _latest_takeaway(db, org_id, "google_ads")
    meta = _latest_takeaway(db, org_id, "meta_ads")
    if google or meta:
        return _merge_takeaways(google, meta)

    # Step 3: nothing fresh.
    return _empty_ads_insights()


def _latest_takeaway(db: Session, org_id: str, report_type: str):
    """Return the most-recent non-stale takeaway row for the given report type.

    Selects `id` last (as row[7]) so the existing _shape_takeaway / _merge
    indexers don't shift. The id is exposed on the API response so the
    frontend can pass it back to /analyst/chat as `context_takeaway_id` and
    have Clarion ground its expansion in the original takeaway.
    """
    return db.execute(text("""
        SELECT report_type, generated_at, period_start, period_end,
               model_used, insights, recommended_actions, id
        FROM synth_report_takeaways
        WHERE organization_id = :org
          AND report_type = :rt
          AND generated_at >= NOW() - (:fresh_days || ' days')::INTERVAL
        ORDER BY generated_at DESC
        LIMIT 1
    """), {
        "org": org_id,
        "rt": report_type,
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
# ---------------------------------------------------------------------------

_BRIEF_MODULES = ("meta", "googleads", "ctm")


@router.get("/module-briefs")
async def module_briefs(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Return today's module briefs as a map keyed by module slug.

    Response shape:
      {
        "meta":      { severity, headline, body, seed_question, headline_metric } | null,
        "googleads": ... | null,
        "ctm":       ... | null
      }

    A null slot means no fresh brief is available for that module today
    — the launcher card defaults to a green status dot and falls back to
    its supplemental metric (if any) from the state-of-business cache.
    """
    deactivate_rls_for_internal_user(db, current_user)
    org_id = _resolve_org_id(ctx, current_user)
    if not org_id:
        return _empty_module_briefs()

    rows = db.execute(text("""
        SELECT module, severity, headline, body, seed_question,
               related_module_path, headline_metric, generated_at, id
        FROM clarion_briefs
        WHERE organization_id = :org
          AND module IS NOT NULL
          AND expires_at > NOW()
        ORDER BY generated_at DESC
    """), {"org": org_id}).fetchall()

    # If multiple rows for the same module slip through (shouldn't happen
    # given the partial unique index, but defend in depth), the first one
    # wins because rows are sorted DESC.
    payload = _empty_module_briefs()
    for row in rows:
        module = row[0]
        if module not in _BRIEF_MODULES:
            continue
        if payload[module] is not None:
            continue  # already populated with the freshest row
        payload[module] = {
            "id": row[8],  # exposed so the frontend can pass context_brief_id to the analyst
            "severity": row[1],
            "headline": row[2],
            "body": row[3],
            "seed_question": row[4],
            "related_module_path": row[5],
            "headline_metric": _coerce_headline_metric(row[6]),
            "generated_at": row[7].isoformat() if row[7] else None,
        }
    return payload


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
# ---------------------------------------------------------------------------

_ANOMALY_WINDOW_HOURS = 48
_ANOMALY_MAX_ROWS = 10


@router.get("/anomalies")
async def live_anomalies(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    ctx: TenantContext = Depends(get_tenant_context),
):
    """Return deduped anomalies for the current org over the last 48h.

    Response shape:
      { "anomalies": [ { id, severity, title, message, created_at,
                         platform, metric, metric_label, entity,
                         current_value, baseline_mean, z_score, delta_pct,
                         band_before, band_after, confidence,
                         suggested_investigation, seed_prompt } ] }
    """
    deactivate_rls_for_internal_user(db, current_user)
    org_id = _resolve_org_id(ctx, current_user)
    if not org_id:
        return {"anomalies": []}

    rows = db.execute(text("""
        SELECT DISTINCT ON (extra_data->>'dedupe_key')
               id, severity, title, message, created_at, extra_data
        FROM notifications
        WHERE organization_id = :org
          AND notification_type = 'anomaly_detected'
          AND created_at >= NOW() - make_interval(hours => :hours)
          AND created_at <= NOW()
        ORDER BY extra_data->>'dedupe_key', created_at DESC
    """), {"org": org_id, "hours": _ANOMALY_WINDOW_HOURS}).fetchall()

    severity_rank = {"critical": 0, "warning": 1, "info": 2}
    items: list[dict] = []
    for row in rows:
        extra = _coerce_extra_data(row[5])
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
        })

    items.sort(key=lambda it: (
        severity_rank.get(it["severity"], 9),
        -(datetime.fromisoformat(it["created_at"]).timestamp()
          if it["created_at"] else 0),
    ))
    return {"anomalies": items[:_ANOMALY_MAX_ROWS]}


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
