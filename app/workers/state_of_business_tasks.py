"""Refresh the State-of-Business cache for the Command Center hero ribbon.

The State-of-Business ribbon at the top of the Command Center renders five
quick chips (Spend, Leads, Viable VOBs, Admits, Pipeline) per org with
delta arrows vs the prior 7d. Computing those rollups live on every page
load is wasteful for the most-hit page in the product, so this task
pre-computes them and stashes the result in Redis. The hero endpoint
reads the cache on page load and falls back to a live computation only
on cache miss.

Schedule: every 15 minutes (cache TTL is 20 min — cache misses are rare).

Reads:  meta_ads_insights_daily, campaign_performance,
        organization_salesforce_leads, crm_enhancement,
        organization_salesforce_opportunities,
        organization_meta_ads_accounts, organization_google_ads_accounts.
Writes: Redis key `state_of_business:{organization_id}` (TTL 20 min).
        Includes a `connections` field so the frontend can render
        Connect prompts for unconnected sources.
"""

import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from typing import Optional

from loguru import logger
from sqlalchemy import text

from app.db.session import get_org_scoped_session, get_unscoped_session
from app.services.cache_service import get_redis_client
from app.services.facility_resolver import FacilityResolver
from app.workers.celery_app import celery_app


_CACHE_TTL_SECONDS = 20 * 60  # 20 min — slightly longer than the 15-min refresh
_PARALLELISM = 4


@celery_app.task(
    name="app.workers.state_of_business_tasks.refresh_state_of_business_cache",
    bind=True,
    max_retries=2,
    soft_time_limit=300,
    time_limit=360,
)
def refresh_state_of_business_cache(self):
    """Recompute the State-of-Business chips for every active org and cache them."""
    db = get_unscoped_session()
    try:
        orgs = db.execute(text("""
            SELECT id, name FROM organizations WHERE status = 'active'
        """)).fetchall()
        if not orgs:
            return {"status": "no_orgs", "count": 0}

        results = {"refreshed": 0, "failed": 0}
        with ThreadPoolExecutor(max_workers=_PARALLELISM, thread_name_prefix="sob") as pool:
            futures = {
                pool.submit(_refresh_for_org, org_id, org_name): (org_id, org_name)
                for org_id, org_name in orgs
            }
            for future in as_completed(futures):
                org_id, org_name = futures[future]
                try:
                    future.result()
                    results["refreshed"] += 1
                except Exception as e:
                    logger.error(
                        f"State-of-business refresh failed for org {org_name} ({org_id}): {e}"
                    )
                    results["failed"] += 1

        logger.info(f"State-of-business cache refresh complete: {results}")
        return results
    finally:
        db.close()


def _refresh_for_org(org_id: str, org_name: str) -> None:
    """Compute and cache one org's State-of-Business payloads.

    Epic 12 Phase D — writes one payload per facility PLUS the org-aggregate
    (facility_id=None) payload. The aggregate row is always written so the
    "All facilities" admin view and zero-facility orgs keep working exactly as
    before. Each payload goes to two places:
      - Redis  (hot cache, 20-min TTL — primary read path)
      - Postgres `command_center_snapshots` (warm fallback for Redis miss)

    Keyed by (org, facility) on both: Redis key gains a `:{facility|all}`
    suffix; the Postgres row keys on (organization_id, COALESCE(facility_id,
    '__org__')).
    """
    # facility_id=None is the org-aggregate; then one entry per active facility.
    facility_ids: list[Optional[str]] = [None]
    db = get_unscoped_session()
    try:
        rows = db.execute(text("""
            SELECT id FROM facilities
            WHERE organization_id = :org AND is_active = true
            ORDER BY name
        """), {"org": org_id}).fetchall()
        facility_ids.extend(r[0] for r in rows)
        # Warm one resolver per org and reuse it across every facility — the
        # internal org has 35 facilities, so this saves 35 cache warmups/cycle.
        resolver = FacilityResolver.warm_for_org(db, org_id) if len(facility_ids) > 1 else None
    finally:
        db.close()

    redis = get_redis_client()
    for facility_id in facility_ids:
        payload = compute_state_of_business(org_id, facility_id=facility_id, resolver=resolver)
        serialized = json.dumps(payload)
        suffix = facility_id or "all"
        if redis is not None:
            try:
                redis.setex(
                    f"state_of_business:{org_id}:{suffix}",
                    _CACHE_TTL_SECONDS,
                    serialized,
                )
            except Exception as e:
                logger.warning(f"Redis cache write failed for org {org_name} / facility {suffix}: {e}")
        _upsert_snapshot(org_id, payload, facility_id=facility_id)

    if redis is None:
        logger.warning(f"Redis unavailable; relying on Postgres snapshot for org {org_name}")


def _upsert_snapshot(org_id: str, payload: dict, facility_id: Optional[str] = None) -> None:
    """UPSERT one (org, facility) State-of-Business payload.

    Best-effort — a failure here doesn't fail the refresh; the API endpoint
    falls back to a live compute / empty payload on the next Redis miss.
    Conflict target is the COALESCE unique index from migration 238 so the
    NULL-facility aggregate row dedups correctly (Postgres treats raw NULLs as
    distinct, which would otherwise let duplicate aggregate rows accumulate).
    """
    db = get_unscoped_session()
    try:
        db.execute(text("""
            INSERT INTO command_center_snapshots (organization_id, facility_id, payload, updated_at)
            VALUES (:org, :facility, CAST(:payload AS JSONB), NOW())
            ON CONFLICT (organization_id, COALESCE(facility_id, '__org__')) DO UPDATE
              SET payload = EXCLUDED.payload,
                  updated_at = NOW()
        """), {"org": org_id, "facility": facility_id, "payload": json.dumps(payload)})
        db.commit()
    except Exception as e:
        logger.warning(f"command_center_snapshots upsert failed for {org_id} / {facility_id}: {e}")
        db.rollback()
    finally:
        db.close()


def _facility_ad_scope(
    org_id: str,
    facility_id: Optional[str],
    resolver: Optional["FacilityResolver"] = None,
) -> Optional[dict]:
    """Resolve a facility's Meta + Google account/campaign scope for the SQL
    rollups, or None for the org-aggregate view (no scoping).

    Returns a dict the rollup builders splice into their WHERE clauses:
      {
        "meta_accounts": [..bare account ids..],   "meta_campaigns": [..],
        "google_accounts": [..int customer ids..], "google_campaigns": [..int..],
      }
    An empty list for a platform means "this facility owns nothing on that
    platform" → the rollup must return zero for it (not the org total). Meta
    account ids are stripped of the `act_` prefix to match the insights tables.

    `resolver` may be passed pre-warmed so a multi-facility refresh warms the
    caches once per org instead of once per facility (the internal org has 35
    facilities — that's 35 cache warmups saved per cycle).
    """
    if facility_id is None:
        return None
    owns_session = resolver is None
    db = get_unscoped_session() if owns_session else None
    try:
        if resolver is None:
            resolver = FacilityResolver.warm_for_org(db, org_id)
        meta_accts, meta_camps = resolver.get_facility_campaign_scope(facility_id, "meta")
        goog_accts, goog_camps = resolver.get_facility_campaign_scope(facility_id, "google")
        return {
            "meta_accounts": [a[4:] if a.startswith("act_") else a for a in meta_accts if a],
            "meta_campaigns": list(meta_camps),
            "google_accounts": [int(a) for a in goog_accts if str(a).isdigit()],
            "google_campaigns": [int(c) for c in goog_camps if str(c).isdigit()],
        }
    finally:
        if owns_session and db is not None:
            db.close()


def compute_state_of_business(
    org_id: str,
    facility_id: Optional[str] = None,
    resolver: Optional["FacilityResolver"] = None,
) -> dict:
    """Compute the ads-focused ribbon payload for an org. Pure SQL.

    v2.1 chips: Spend, Meta CPM, Google CPL, Conversions, Active Campaigns.
    All five lean into the page's paid-ads-optimization theme.

    Epic 12 Phase D — `facility_id` scopes every rollup to that facility's
    Meta/Google accounts + campaign overrides. `facility_id=None` is the
    org-aggregate (unchanged historical behavior). Connection chips reflect
    whether the *facility* (not the org) has any accounts on each platform.

    Public so the API endpoint can call it as a fallback on cache miss
    without going through Celery. `resolver` may be passed pre-warmed by the
    Celery refresh loop to avoid re-warming per facility.
    """
    scope = _facility_ad_scope(org_id, facility_id, resolver=resolver)
    db = get_org_scoped_session(org_id)
    try:
        now = datetime.now(timezone.utc)
        window_start = now - timedelta(days=7)
        prior_start = now - timedelta(days=14)

        # ---- Connection presence (drives empty-state chips) ----
        # Only the ad sources matter for v2.1 chips. Salesforce/CTM/B.E.N.
        # connection probes were dropped along with their chips. When scoped
        # to a facility, "connected" means the facility owns ≥1 account on
        # that platform (an empty scope list → not connected for it).
        if scope is not None:
            meta_connected = len(scope["meta_accounts"]) > 0 or len(scope["meta_campaigns"]) > 0
            google_connected = len(scope["google_accounts"]) > 0 or len(scope["google_campaigns"]) > 0
        else:
            meta_connected = _scalar_bool(db, """
                SELECT EXISTS(SELECT 1 FROM organization_meta_ads_accounts
                              WHERE organization_id = :org AND is_active = true)
            """, {"org": org_id})
            google_connected = _scalar_bool(db, """
                SELECT EXISTS(SELECT 1 FROM organization_google_ads_accounts
                              WHERE organization_id = :org AND is_active = true)
            """, {"org": org_id})
        connections = {
            "meta": meta_connected,
            "googleads": google_connected,
            # Kept in the response shape for frontend stability; downstream
            # callers may still inspect them. Not used by the v2.1 chip set.
            "salesforce": _scalar_bool(db, """
                SELECT EXISTS(SELECT 1 FROM organization_salesforce_leads
                              WHERE organization_id = :org)
            """, {"org": org_id}),
            "ctm": _scalar_bool(db, """
                SELECT EXISTS(SELECT 1 FROM call_level_data
                              WHERE organization_id = :org)
            """, {"org": org_id}),
        }

        # ---- Aggregate window rollups (one query per platform per window) ----
        # Meta and Google rollups are computed once, then chips are derived
        # from those aggregates. Cuts query count from 12 → 4.
        meta_now = _meta_rollup(db, org_id, window_start, now, scope)
        meta_prior = _meta_rollup(db, org_id, prior_start, window_start, scope)
        google_now = _google_rollup(db, org_id, window_start.date(), now.date(), scope)
        google_prior = _google_rollup(db, org_id, prior_start.date(), window_start.date(), scope)

        # ---- Combined Spend ----
        spend_now = meta_now["spend"] + google_now["spend"]
        spend_prior = meta_prior["spend"] + google_prior["spend"]

        # ---- Meta CPM — weighted avg, not arithmetic.
        # AVG(cpm) over rows weights all rows equally; weighted is cost/impressions.
        meta_cpm_now = (meta_now["spend"] / meta_now["impressions"] * 1000) if meta_now["impressions"] > 0 else 0.0
        meta_cpm_prior = (meta_prior["spend"] / meta_prior["impressions"] * 1000) if meta_prior["impressions"] > 0 else 0.0

        # ---- Google CPL — cost / conversions.
        google_cpl_now = (google_now["spend"] / google_now["conversions"]) if google_now["conversions"] > 0 else 0.0
        google_cpl_prior = (google_prior["spend"] / google_prior["conversions"]) if google_prior["conversions"] > 0 else 0.0

        # ---- Total Conversions (Meta conversions + Google conversions). Meta
        # conversions live on insights_daily.conversions (sum); Google in campaign_performance.
        # Meta's `conversions` is per-row count of conversion events, summed.
        conversions_now = meta_now["conversions"] + google_now["conversions"]
        conversions_prior = meta_prior["conversions"] + google_prior["conversions"]

        # ---- Active Campaigns (count, snapshot — no delta).
        # Meta: campaigns whose effective_status is ACTIVE *and* spent > 0 in window.
        # Google: campaigns with campaign_status='ENABLED' and any rows in window.
        # Facility scope (Phase D) narrows by the facility's accounts/campaigns;
        # an empty scope for a platform yields 0 active campaigns there.
        meta_scope_sql, meta_scope_params = _meta_scope_clause(scope, alias="c")
        google_scope_sql, google_scope_params = _google_scope_clause(scope)
        active_meta = _scalar_int(db, f"""
            SELECT COUNT(DISTINCT c.campaign_id)
            FROM meta_ads_campaigns c
            WHERE c.organization_id = :org
              AND COALESCE(c.effective_status, c.status) = 'ACTIVE'
              {meta_scope_sql}
              AND EXISTS (
                  SELECT 1 FROM meta_ads_insights_daily i
                  WHERE i.organization_id = :org
                    AND i.campaign_id = c.campaign_id
                    AND i.date >= :start AND i.date < :end
                    AND COALESCE(i.spend, 0) > 0
              )
        """, {"org": org_id, "start": window_start, "end": now, **meta_scope_params})
        active_google = _scalar_int(db, f"""
            SELECT COUNT(DISTINCT campaign_id)
            FROM campaign_performance
            WHERE organization_id = :org
              AND date >= :start AND date < :end
              AND COALESCE(campaign_status, '') IN ('ENABLED', 'ACTIVE')
              AND COALESCE(cost_micros, 0) > 0
              {google_scope_sql}
        """, {"org": org_id, "start": window_start.date(), "end": now.date(), **google_scope_params})
        active_now = active_meta + active_google

        chips = [
            _build_chip(
                key="spend",
                source="ads",
                connected=connections["meta"] or connections["googleads"],
                value=spend_now,
                prior=spend_prior,
                kind="currency",
                label="Spend",
                unit="$",
                seed_question="Why is my ad spend trending where it is this week, and where should I cut or scale?",
            ),
            _build_chip(
                key="meta_cpm",
                source="meta",
                connected=connections["meta"],
                value=round(meta_cpm_now, 2),
                prior=round(meta_cpm_prior, 2) if meta_cpm_prior > 0 else None,
                kind="currency",
                label="Meta CPM",
                unit="$",
                seed_question="What's driving Meta CPM this week, and which campaigns are most affected?",
            ),
            _build_chip(
                key="google_cpl",
                source="googleads",
                connected=connections["googleads"],
                value=round(google_cpl_now, 2),
                prior=round(google_cpl_prior, 2) if google_cpl_prior > 0 else None,
                kind="currency",
                label="Google CPL",
                unit="$",
                seed_question="What's driving Google CPL this week, and which campaigns are most efficient?",
            ),
            # Google-only because Meta `conversions` is JSONB and not
            # cross-org summable (see _meta_rollup docstring). Source
            # binding to "googleads" so the disconnected state shows
            # the right Connect-Google prompt.
            _build_chip(
                key="conversions",
                source="googleads",
                connected=connections["googleads"],
                value=conversions_now,
                prior=conversions_prior,
                kind="count",
                label="Conversions",
                seed_question="What's driving Google Ads conversions this week, and which campaigns are most efficient?",
            ),
            _build_chip(
                key="active_campaigns",
                source="ads",
                connected=connections["meta"] or connections["googleads"],
                value=active_now,
                prior=None,  # snapshot — no delta
                kind="count",
                label="Active Campaigns",
                seed_question="Show me my active campaigns and which are pulling their weight this week.",
            ),
        ]

        # v2.3: per-module headline metrics for launcher cards that don't
        # get a daily Clarion brief (B.E.N., Sync Monitor, CRM). Modules
        # with briefs (Meta/Google/CTM) get their headline metric from
        # the brief's headline_metric column, not here.
        module_metrics = _compute_supplemental_module_metrics(db, org_id, now)

        return {
            "computed_at": now.isoformat(),
            "window_days": 7,
            "connections": connections,
            "chips": chips,
            "module_metrics": module_metrics,
        }
    finally:
        db.close()


def _compute_supplemental_module_metrics(db, org_id: str, now: datetime) -> dict:
    """Compute the inline headline metric for launcher cards that aren't
    covered by the daily clarion_briefs task.

    Three modules at present:
      - ben:  VOBs verified today
      - sync: % of active connectors that synced successfully in the
              last 24h (uses connection-health proxy via ad-account
              presence — coarse but honest until we wire connection_health)
      - crm:  count of open Salesforce leads (status not in closed bucket)

    Returns a dict keyed by module slug. The frontend reads this to render
    the inline metric on the matching launcher tile.
    """
    today_start = datetime(now.year, now.month, now.day, tzinfo=timezone.utc)

    # B.E.N. — VOBs verified today (vob_verified=true AND ben_is_active=true).
    ben_today = _scalar_int(db, """
        SELECT COUNT(*) FROM crm_enhancement
        WHERE organization_id = :org
          AND vob_verified = true
          AND ben_is_active = true
          AND vob_checked_at >= :today_start
    """, {"org": org_id, "today_start": today_start})

    # CRM — open leads in the live CRM pipeline (crm_enhancement).
    # Exclude soft-deleted records and terminal statuses.
    crm_open = _scalar_int(db, """
        SELECT COUNT(*) FROM crm_enhancement
        WHERE organization_id = :org
          AND COALESCE(is_deleted, false) = false
          AND COALESCE(status, '') NOT IN ('admitted', 'disqualified', 'closed_lost')
    """, {"org": org_id})

    # Sync — coarse uptime proxy: % of active ad-account connections that
    # have a recent last_sync timestamp. Until we wire connection_health,
    # this is the honest signal we can produce in pure SQL. New orgs with
    # no connections still get the placeholder 99.9% so the metric renders.
    total_conns = _scalar_int(db, """
        SELECT
            (SELECT COUNT(*) FROM organization_meta_ads_accounts
                WHERE organization_id = :org AND is_active = true)
          + (SELECT COUNT(*) FROM organization_google_ads_accounts
                WHERE organization_id = :org AND is_active = true)
    """, {"org": org_id})
    healthy_conns = _scalar_int(db, """
        SELECT
            (SELECT COUNT(*) FROM organization_meta_ads_accounts
                WHERE organization_id = :org AND is_active = true
                  AND last_sync IS NOT NULL
                  AND last_sync >= NOW() - INTERVAL '24 hours')
          + (SELECT COUNT(*) FROM organization_google_ads_accounts
                WHERE organization_id = :org AND is_active = true
                  AND last_sync IS NOT NULL
                  AND last_sync >= NOW() - INTERVAL '24 hours')
    """, {"org": org_id})
    if total_conns > 0:
        sync_pct = round((healthy_conns / total_conns) * 100, 1)
    else:
        sync_pct = 99.9  # placeholder for orgs without connections yet

    # Google Ads CPL fallback — used when no Google brief was generated
    # (e.g. zero spend in the 7d brief window). Compute over a wider
    # 30-day window so quiet weeks still show a recent number on the
    # launcher card. The brief's headline_metric still wins when present.
    google_30d_window_start = now - timedelta(days=30)
    google_30d = db.execute(text("""
        SELECT
            COALESCE(SUM(cost_micros), 0) / 1000000.0 AS spend,
            COALESCE(SUM(conversions), 0)             AS conversions
        FROM campaign_performance
        WHERE organization_id = :org AND date >= :start
    """), {"org": org_id, "start": google_30d_window_start.date()}).fetchone()
    google_spend = float(google_30d[0] or 0)
    google_conversions = float(google_30d[1] or 0)
    google_cpl = (
        round(google_spend / google_conversions, 2)
        if google_conversions > 0 else 0.0
    )

    return {
        "ben": {
            "value": ben_today,
            "prefix": None,
            "suffix": None,
            "label": "VOBs today",
        },
        "sync": {
            "value": sync_pct,
            "prefix": None,
            "suffix": "%",
            "label": "uptime",
        },
        "crm": {
            "value": crm_open,
            "prefix": None,
            "suffix": None,
            "label": "open leads",
        },
        # Google CPL fallback — only used when no Google brief is available.
        # The launcher card resolver in the frontend prefers the brief's
        # headline_metric when present; this is the safety net.
        "googleads": {
            "value": google_cpl,
            "prefix": "$",
            "suffix": None,
            "label": "CPL · 30d",
        },
    }


def _meta_scope_clause(scope: Optional[dict], alias: str = "") -> tuple[str, dict]:
    """Build the facility WHERE fragment for Meta tables (account_id/campaign_id).

    Returns ("", {}) for the org-aggregate (scope=None). Otherwise an
    `AND (account_id IN (...) OR campaign_id IN (...))` fragment bound to
    distinct param names. An entirely empty scope yields `AND FALSE` so the
    facility's rollup is zero rather than the org total.
    `alias` prefixes the columns (e.g. 'c.' for meta_ads_campaigns c).
    """
    if scope is None:
        return "", {}
    p = f"{alias}." if alias else ""
    accts = scope["meta_accounts"]
    camps = scope["meta_campaigns"]
    if not accts and not camps:
        return " AND FALSE", {}
    ors, params = [], {}
    if accts:
        params["m_accts"] = accts
        ors.append(f"{p}account_id = ANY(:m_accts)")
    if camps:
        params["m_camps"] = camps
        ors.append(f"{p}campaign_id = ANY(:m_camps)")
    return f" AND ({' OR '.join(ors)})", params


def _google_scope_clause(scope: Optional[dict], alias: str = "") -> tuple[str, dict]:
    """Build the facility WHERE fragment for Google tables (customer_id/campaign_id)."""
    if scope is None:
        return "", {}
    p = f"{alias}." if alias else ""
    accts = scope["google_accounts"]
    camps = scope["google_campaigns"]
    if not accts and not camps:
        return " AND FALSE", {}
    ors, params = [], {}
    if accts:
        params["g_accts"] = accts
        ors.append(f"{p}customer_id = ANY(:g_accts)")
    if camps:
        params["g_camps"] = camps
        ors.append(f"{p}campaign_id = ANY(:g_camps)")
    return f" AND ({' OR '.join(ors)})", params


def _meta_rollup(db, org_id: str, start, end, scope: Optional[dict] = None) -> dict:
    """One-shot window aggregate for Meta. Returns spend/impressions/clicks.

    Meta `conversions` is JSONB (array of {action_type, value}) and there's
    no clean cross-org way to pick the "right" action_type to sum, so we
    follow the same convention as the existing weekly digest task and
    omit Meta conversions from the cross-platform Conversions chip.
    The chip ends up Google-only, which is the honest signal we have.

    `scope` (Phase D) narrows to a facility's Meta accounts/campaigns.
    """
    scope_sql, scope_params = _meta_scope_clause(scope)
    row = db.execute(text(f"""
        SELECT
            COALESCE(SUM(spend), 0)        AS spend,
            COALESCE(SUM(impressions), 0)  AS impressions,
            COALESCE(SUM(clicks), 0)       AS clicks
        FROM meta_ads_insights_daily
        WHERE organization_id = :org AND date >= :start AND date < :end
          {scope_sql}
    """), {"org": org_id, "start": start, "end": end, **scope_params}).fetchone()
    return {
        "spend":       float(row[0] or 0),
        "impressions": int(row[1] or 0),
        "clicks":      int(row[2] or 0),
        "conversions": 0.0,  # See docstring — Meta conv is JSONB, omitted.
    }


def _google_rollup(db, org_id: str, start, end, scope: Optional[dict] = None) -> dict:
    """One-shot window aggregate for Google. Returns spend/impressions/clicks/conversions.

    `scope` (Phase D) narrows to a facility's Google accounts/campaigns.
    """
    scope_sql, scope_params = _google_scope_clause(scope)
    row = db.execute(text(f"""
        SELECT
            COALESCE(SUM(cost_micros), 0) / 1000000.0 AS spend,
            COALESCE(SUM(impressions), 0)             AS impressions,
            COALESCE(SUM(clicks), 0)                  AS clicks,
            COALESCE(SUM(conversions), 0)             AS conversions
        FROM campaign_performance
        WHERE organization_id = :org AND date >= :start AND date < :end
          {scope_sql}
    """), {"org": org_id, "start": start, "end": end, **scope_params}).fetchone()
    return {
        "spend":       float(row[0] or 0),
        "impressions": int(row[1] or 0),
        "clicks":      int(row[2] or 0),
        "conversions": float(row[3] or 0),
    }


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _scalar_bool(db, sql: str, params: dict) -> bool:
    return bool(db.execute(text(sql), params).scalar())


def _scalar_int(db, sql: str, params: dict) -> int:
    val = db.execute(text(sql), params).scalar()
    return int(val or 0)


def _scalar_float(db, sql: str, params: dict) -> float:
    val = db.execute(text(sql), params).scalar()
    return float(val or 0.0)


def _build_chip(
    *,
    key: str,
    source: str,
    connected: bool,
    value: float,
    prior: float | None,
    kind: str,
    label: str,
    unit: str = "",
    seed_question: str,
) -> dict:
    """Build one chip payload. If the source isn't connected, return a
    Connect-prompt chip instead of a number."""
    if not connected:
        return {
            "key": key,
            "label": label,
            "state": "disconnected",
            "source": source,
            "connect_prompt": _connect_prompt(source),
            "connect_path": _connect_path(source),
        }

    delta_pct: float | None = None
    delta_dir: str = "flat"
    if prior is not None and prior > 0:
        delta_pct = round(((value - prior) / prior) * 100, 1)
        if delta_pct > 0.5:
            delta_dir = "up"
        elif delta_pct < -0.5:
            delta_dir = "down"

    return {
        "key": key,
        "label": label,
        "state": "ready",
        "kind": kind,
        "unit": unit,
        "value": value,
        "prior": prior,
        "delta_pct": delta_pct,
        "delta_dir": delta_dir,
        "seed_question": seed_question,
    }


def _connect_prompt(source: str) -> str:
    return {
        "ads": "Connect Meta or Google Ads to see spend",
        "meta": "Connect Meta Ads to see Meta spend",
        "googleads": "Connect Google Ads to see Search spend",
        "salesforce": "Connect Salesforce to see leads",
        "ctm": "Connect CallTrackingMetrics to see calls",
        "ben": "B.E.N. needs setup to verify eligibility",
    }.get(source, "Connect this source to see data")


def _connect_path(source: str) -> str:
    return {
        "ads": "/saas/connections",
        "meta": "/saas/connections",
        "googleads": "/saas/connections",
        "salesforce": "/saas/connections",
        "ctm": "/saas/connections",
        "ben": "/ben/setup",
    }.get(source, "/saas/connections")
