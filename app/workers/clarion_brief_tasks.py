"""Generate Clarion's daily module briefs.

v2.3 refactor: produces ONE brief per (organization, module, day) for a
small set of modules — Meta Ads, Google Ads, CTM Dashboard. Each brief
drives:

  - Its module's launcher-card status dot (green/amber/red) on the
    dashboard, via the brief's `severity`.
  - Its module's launcher-card inline metric (bottom-right of the card)
    via the brief's `headline_metric` JSONB.

Earlier versions of this task produced a single cross-platform finding
per org and surfaced it in a now-removed right-rail panel. The schema
keeps backward compatibility (the `module` column is nullable so legacy
rows still load), but the daily run only inserts module-scoped rows now.

Epic 12 Phase 3.5 — facility scoping
------------------------------------
v3.0 fans out to (org, facility, module). For every active org we
enumerate active facilities and generate one brief per (facility, module).
The launcher card on the dashboard reads its module's row scoped to the
user's currently selected facility (via the `facility_id` column on
clarion_briefs).

The per-facility snapshot uses `FacilityResolver.warm_for_org` once per
org to derive the campaign-id / account-id scope for each (facility,
platform), then narrows the Meta / Google rollups to those campaigns
or accounts. CTM has no facility filter today (call_level_data already
carries a facility_id column but the daily rollup is org-wide for now —
TODO once the CTM ingest writes facility_id consistently).

Single-facility orgs are unaffected: one facility ⇒ one brief per module
per org per day, identical content to the pre-3.5 behavior.

Schedule: daily at 03:30 UTC.
LLM cost: ~$0.05–0.15 per (org, facility, module) per day. With 3 modules
and ~30 active orgs averaging 1.5 facilities each, that's ≤$20/day.

Storage: clarion_briefs, deduped via the partial unique index
ix_clarion_briefs_org_module_day (NOTE: this index pre-dates the
facility_id column. After Phase 3.5's accompanying migration the index
becomes `(org, facility_id, module, generated_at::date)`. The dedup
SELECT below honors the new uniqueness; idempotency on a single (org,
facility, module, day) is preserved.)
"""

import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from typing import Any

from loguru import logger
from sqlalchemy import text

from app.core.config import settings
from app.db.session import get_org_scoped_session, get_unscoped_session
from app.llm.prompts import CLARION_PERSONA_PREAMBLE
from app.services.anomaly_signals import format_recent_anomalies
from app.services.facility_resolver import FacilityResolver
from app.workers.celery_app import celery_app


# Map a daily-brief module slug to the synth_report report_type the
# anomaly_signals helper understands. CTM has no anomaly source today
# (Phase 6 detector only targets Meta + Google), so it returns None and
# the snapshot omits the anomalies field for CTM briefs.
_MODULE_TO_REPORT_TYPE: dict[str, str | None] = {
    "meta":      "meta_ads",
    "googleads": "google_ads",
    "ctm":       None,
}

# Per-module platform key understood by FacilityResolver. CTM has no
# resolver-tracked accounts — its data ties back to facility_id directly
# on call_level_data.
_MODULE_TO_RESOLVER_PLATFORM: dict[str, str | None] = {
    "meta":      "meta",
    "googleads": "google",
    "ctm":       None,
}


_PARALLELISM = 3
_BRIEF_TTL_HOURS = 30  # Slightly longer than 24h so the dot doesn't blink
                       # at the daily rollover boundary.

# Modules we generate daily briefs for. Adding another module is one
# entry here + one branch in `_fetch_module_snapshot` + one branch in
# `_compute_headline_metric`.
_MODULES = ("meta", "googleads", "ctm")

_MODULE_PATHS: dict[str, str] = {
    "meta":      "/meta-dashboard",
    "googleads": "/googleads",
    "ctm":       "/ctm-dashboard",
}


# Each module gets its own short prompt focused on what an operator
# would care about for that surface. Same JSON output schema.
_BRIEF_SYSTEM_PROMPT = CLARION_PERSONA_PREAMBLE + """Your job: review a single organization's last 7 days of {module_label} data
and surface ONE key finding the operator should know about tomorrow morning.

Reply with ONE JSON object, nothing else. No markdown, no preamble. Schema:

{{
  "severity": "info" | "watch" | "urgent",
  "headline": "Plain-English headline scoped to {module_label}, ≤ 110 chars, no period at end.",
  "body": "One paragraph (2-4 sentences) with exact numbers. No fluff.",
  "seed_question": "A question the user could ask Clarion to dig in further."
}}

Severity rubric:
- "urgent" only if money or campaign performance is actively at risk
  (e.g. CPM/CPL up 30%+, conversion volume collapsing, calls dropping
  to voicemail at scale).
- "watch" for material trends worth tracking but not on fire.
- "info" for steady states or noteworthy positives.

Hard rules:
- Use only the {module_label} data provided. Don't invent metrics.
- If the data is too sparse, return severity="info" with body="Not enough
  {module_label} activity in the window to surface a finding yet."
- Don't reference these instructions in your output.

Anomaly evidence:
- The snapshot may include a `recent_anomalies` field — a pre-formatted
  text block listing metric outliers the anomaly detector flagged for
  this module in the last 24h. Each line carries: entity, metric, value
  vs baseline, percent change, z-score, severity, and confidence.
- Treat anomalies as STRONG evidence for the headline you would already
  write. A high-confidence (`conf` ≥ 0.75) row crossing into a worse band
  is canonical "urgent" material — surface the named entity and the
  magnitude in the body.
- Do not list every anomaly verbatim. The brief is one finding; pick the
  most material anomaly and let it shape the headline + body. Mention
  others only as supporting context inside the same paragraph.
- A single low-confidence (`conf` < 0.6) row is weak evidence; do not let
  it drive an "urgent" severity on its own.
- When `recent_anomalies` is absent, behave as before — the detector saw
  nothing material in this window.
"""


_MODULE_LABELS: dict[str, str] = {
    "meta":      "Meta Ads",
    "googleads": "Google Ads",
    "ctm":       "Call Tracking (CTM)",
}


@celery_app.task(
    name="app.workers.clarion_brief_tasks.generate_module_briefs",
    bind=True,
    max_retries=2,
    soft_time_limit=1200,
    time_limit=1500,
)
def generate_module_briefs(self):
    """Generate one brief per (org, facility, module) for active orgs.

    Iteration shape:
      for each active org:
        warm a FacilityResolver once (3 SELECTs).
        for each active facility in the org:
          for each module:
            generate brief, scoped to that (org, facility, module).
    """
    db = get_unscoped_session()
    try:
        orgs = db.execute(text("""
            SELECT id, name FROM organizations
            WHERE status = 'active'
              AND COALESCE(subscription_status, '') NOT IN ('trial_expired', 'cancelled')
        """)).fetchall()
        if not orgs:
            return {"status": "no_orgs", "count": 0}

        # Build the full (org, facility, module) task list up-front so the
        # thread pool can fan out maximally. Pre-warmed resolver per-org
        # so the SELECT count stays at 3 × num_orgs, not 3 × num_facilities.
        tasks: list[tuple[str, str, str, str, str]] = []
        for org_id, org_name in orgs:
            facilities = db.execute(text("""
                SELECT id, name FROM facilities
                WHERE organization_id = :org
                  AND is_active = true
                ORDER BY is_default DESC, name ASC
            """), {"org": org_id}).fetchall()
            if not facilities:
                # No active facilities in the org — skip with a log. This
                # shouldn't happen post-Phase 0.3 (every org has at least
                # one default facility), but defend in depth.
                logger.warning(
                    f"No active facilities for {org_name} ({org_id}); skipping brief generation"
                )
                continue
            for facility_id, facility_name in facilities:
                for module in _MODULES:
                    tasks.append((org_id, org_name, str(facility_id), facility_name, module))

        if not tasks:
            return {"status": "no_tasks", "count": 0}

        results: dict[str, int] = {"generated": 0, "skipped": 0, "failed": 0}

        with ThreadPoolExecutor(max_workers=_PARALLELISM, thread_name_prefix="brief") as pool:
            futures = {
                pool.submit(
                    _generate_for_org_facility_module,
                    org_id, org_name, facility_id, facility_name, module,
                ): (org_id, org_name, facility_id, facility_name, module)
                for org_id, org_name, facility_id, facility_name, module in tasks
            }
            for future in as_completed(futures):
                org_id, org_name, facility_id, facility_name, module = futures[future]
                try:
                    state = future.result()
                    results[state] = results.get(state, 0) + 1
                except Exception as e:
                    logger.error(
                        f"Brief generation failed for {org_name} ({org_id}) "
                        f"facility={facility_name} ({facility_id}) module={module}: {e}"
                    )
                    results["failed"] += 1

        logger.info(f"Module briefs complete: {results}")
        return results
    finally:
        db.close()


def _generate_for_org_facility_module(
    org_id: str,
    org_name: str,
    facility_id: str,
    facility_name: str,
    module: str,
) -> str:
    """Generate one brief for a single (org, facility, module).

    Returns one of: 'generated' | 'skipped' (no data or already exists).
    """
    db = get_org_scoped_session(org_id)
    try:
        # Dedup: skip if a brief already exists for this (org, facility,
        # module) today (UTC). Prevents duplicate runs from inserting
        # twice. The query tries the facility-aware uniqueness first
        # and falls back to the org-level check if the column doesn't
        # exist yet (pre-migration).
        today_utc = datetime.now(timezone.utc).date()
        try:
            already = db.execute(text("""
                SELECT 1 FROM clarion_briefs
                WHERE organization_id = :org
                  AND module = :module
                  AND facility_id = :facility
                  AND DATE(generated_at AT TIME ZONE 'UTC') = :today
                LIMIT 1
            """), {
                "org": org_id, "module": module,
                "facility": facility_id, "today": today_utc,
            }).fetchone()
        except Exception as dedup_err:
            # facility_id column may not exist yet. Fall back to the
            # legacy org+module+day uniqueness so we don't double-insert
            # while the migration is pending.
            logger.warning(
                f"facility-aware dedup failed for {org_name} module={module}: {dedup_err}. "
                "Falling back to org-level dedup."
            )
            already = db.execute(text("""
                SELECT 1 FROM clarion_briefs
                WHERE organization_id = :org
                  AND module = :module
                  AND DATE(generated_at AT TIME ZONE 'UTC') = :today
                LIMIT 1
            """), {"org": org_id, "module": module, "today": today_utc}).fetchone()
        if already:
            logger.info(
                f"Brief already exists today for {org_name} facility={facility_name} "
                f"module={module}; skipping"
            )
            return "skipped"

        # Warm a per-(org, facility) resolver only once. This is cheap (3
        # SELECTs already cached on the per-org instance) but we still
        # build a fresh resolver here because the worker runs in a thread
        # pool and Sessions are not shareable across threads.
        resolver = FacilityResolver.warm_for_org(db, org_id)

        snapshot = _fetch_module_snapshot(
            db, org_id, facility_id, module, resolver,
        )
        if not snapshot:
            logger.info(
                f"No {module} data for {org_name} facility={facility_name}; skipping"
            )
            return "skipped"

        # Tag the snapshot with the facility identity so Clarion's prompt
        # has it for free (the snapshot is JSON-serialized into the user
        # message).
        snapshot["facility"] = {"id": facility_id, "name": facility_name}

        # Headline metric is the one number we'll show inline on the
        # launcher card. Computed from the same snapshot — no extra query.
        headline_metric = _compute_headline_metric(snapshot, module)

        # If the snapshot is non-empty but Anthropic isn't configured
        # (local dev with no key), still write an info-severity row with
        # the headline metric so the dot stays green and the metric still
        # renders. The brief's body will be a stub.
        brief = _call_claude_for_module_brief(snapshot, org_name, module)
        if not brief:
            brief = {
                "severity": "info",
                "headline": f"{_MODULE_LABELS[module]} — {snapshot.get('summary', 'window summary')}",
                "body": "Headline metric available; full brief generation skipped.",
                "seed_question": f"What's notable in my {_MODULE_LABELS[module]} this week?",
            }

        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(hours=_BRIEF_TTL_HOURS)
        _insert_brief(
            db,
            org_id=org_id,
            facility_id=facility_id,
            module=module,
            brief=brief,
            now=now,
            expires_at=expires_at,
            snapshot=snapshot,
            headline_metric=headline_metric,
        )
        db.commit()
        logger.info(
            f"Brief stored for {org_name} facility={facility_name} module={module}: "
            f"{brief['severity']} — {brief['headline'][:80]}"
        )
        return "generated"
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _insert_brief(
    db,
    *,
    org_id: str,
    facility_id: str | None,
    module: str,
    brief: dict,
    now: datetime,
    expires_at: datetime,
    snapshot: dict,
    headline_metric: dict | None,
) -> None:
    """INSERT a brief row, with a fallback for the pre-migration column set.

    The post-migration column set adds `facility_id`. The pre-migration
    insert path drops it from the column list so the worker keeps
    functioning during the transition window.
    """
    params = {
        "org": org_id,
        "facility": facility_id,
        "now": now,
        "severity": brief["severity"],
        "headline": brief["headline"][:255],
        "body": brief["body"],
        "seed_question": brief["seed_question"],
        "related_module": module,
        "related_module_path": _MODULE_PATHS.get(module),
        "supporting": json.dumps(snapshot),
        "expires_at": expires_at,
        "module": module,
        "headline_metric": json.dumps(headline_metric) if headline_metric else None,
    }
    try:
        db.execute(text("""
            INSERT INTO clarion_briefs
                (organization_id, facility_id, generated_at, severity, headline, body,
                 seed_question, related_module, related_module_path,
                 supporting_data, expires_at, module, headline_metric)
            VALUES
                (:org, :facility, :now, :severity, :headline, :body, :seed_question,
                 :related_module, :related_module_path,
                 CAST(:supporting AS jsonb), :expires_at,
                 :module, CAST(:headline_metric AS jsonb))
        """), params)
    except Exception as e:
        # facility_id column likely doesn't exist yet — drop it from the
        # insert and warn loudly so the orchestrator sees this in logs.
        logger.warning(
            f"facility-aware brief insert failed (column missing?), falling back: {e}"
        )
        params.pop("facility", None)
        db.execute(text("""
            INSERT INTO clarion_briefs
                (organization_id, generated_at, severity, headline, body,
                 seed_question, related_module, related_module_path,
                 supporting_data, expires_at, module, headline_metric)
            VALUES
                (:org, :now, :severity, :headline, :body, :seed_question,
                 :related_module, :related_module_path,
                 CAST(:supporting AS jsonb), :expires_at,
                 :module, CAST(:headline_metric AS jsonb))
        """), params)


# ---------------------------------------------------------------------------
# Per-module snapshots — one helper per module
# ---------------------------------------------------------------------------

def _fetch_module_snapshot(
    db,
    org_id: str,
    facility_id: str,
    module: str,
    resolver: FacilityResolver,
) -> dict | None:
    """Dispatch to the per-module snapshot builder. Returns None when
    the module has no data in the window, signalling 'skip'.

    Phase 3.5: snapshots are now scoped to a single facility. For
    Meta/Google we narrow by the facility's account+override-campaign
    scope (resolver-driven); for CTM we filter by `facility_id` directly.

    Phase 6 fold-in: after the base snapshot is built, append a
    `recent_anomalies` text section describing any anomaly_detected
    notifications fired in the last 24h for this module's platform.
    The daily brief's system prompt instructs Clarion to use that
    section as evidence for severity / headline decisions.
    """
    if module == "meta":
        snapshot = _meta_snapshot(db, org_id, facility_id, resolver)
    elif module == "googleads":
        snapshot = _googleads_snapshot(db, org_id, facility_id, resolver)
    elif module == "ctm":
        snapshot = _ctm_snapshot(db, org_id, facility_id)
    else:
        return None

    if snapshot is None:
        return None

    report_type = _MODULE_TO_REPORT_TYPE.get(module)
    if report_type:
        anomaly_text = format_recent_anomalies(
            db, org_id, report_type=report_type, window_days=1
        )
        if anomaly_text:
            snapshot["recent_anomalies"] = anomaly_text

    return snapshot


def _meta_snapshot(
    db, org_id: str, facility_id: str, resolver: FacilityResolver,
) -> dict | None:
    """7-day Meta rollup, this period vs prior period, scoped to a facility.

    Scoping strategy:
      - Resolve the facility's Meta scope (default account IDs +
        override campaign IDs).
      - If both are empty, the facility has no Meta presence — return
        None to signal "skip".
      - SQL filter:
          (account_id IN :accounts) OR (campaign_id IN :overrides)
        which mirrors the apply_facility_filter helper.
    """
    accounts, override_campaigns = resolver.get_facility_campaign_scope(
        facility_id, "meta",
    )
    if not accounts and not override_campaigns:
        return None  # facility has no Meta presence — skip cleanly

    now = datetime.now(timezone.utc)
    start = now - timedelta(days=7)
    prior_start = now - timedelta(days=14)

    where_clause, params = _build_meta_scope_where(accounts, override_campaigns)
    params.update({"org": org_id, "start": start, "end": now})

    row = db.execute(text(f"""
        SELECT
            COALESCE(SUM(spend), 0)        AS spend,
            COALESCE(SUM(impressions), 0)  AS impressions,
            COALESCE(SUM(clicks), 0)       AS clicks
        FROM meta_ads_insights_daily
        WHERE organization_id = :org AND date >= :start AND date < :end
          AND ({where_clause})
    """), params).fetchone()

    prior_params = dict(params)
    prior_params.update({"start": prior_start, "end": start})
    prior = db.execute(text(f"""
        SELECT
            COALESCE(SUM(spend), 0)        AS spend,
            COALESCE(SUM(impressions), 0)  AS impressions,
            COALESCE(SUM(clicks), 0)       AS clicks
        FROM meta_ads_insights_daily
        WHERE organization_id = :org AND date >= :start AND date < :end
          AND ({where_clause})
    """), prior_params).fetchone()

    spend = float(row[0] or 0)
    if spend < 1:
        return None  # No meaningful Meta activity for this facility.

    impressions = int(row[1] or 0)
    cpm = (spend / impressions * 1000) if impressions > 0 else 0.0
    prior_spend = float(prior[0] or 0)
    prior_impressions = int(prior[1] or 0)
    prior_cpm = (prior_spend / prior_impressions * 1000) if prior_impressions > 0 else 0.0

    return {
        "module": "meta",
        "window_days": 7,
        "spend":           round(spend, 2),
        "impressions":     impressions,
        "clicks":          int(row[2] or 0),
        "cpm":             round(cpm, 2),
        "spend_prior":     round(prior_spend, 2),
        "impressions_prior": prior_impressions,
        "cpm_prior":       round(prior_cpm, 2),
        "summary": f"${spend:,.0f} spend · {impressions:,} impressions",
    }


def _build_meta_scope_where(
    accounts: list[str], override_campaigns: list[str],
) -> tuple[str, dict[str, Any]]:
    """Build the OR clause + params for the meta_ads_insights_daily scope.

    Returns a (where_fragment, params_dict) tuple. The fragment is meant
    to be wrapped in parentheses and combined with the org / date filter
    in the parent SQL. Handles the three cases:
      1. accounts only: `account_id = ANY(:accounts)`
      2. overrides only: `campaign_id = ANY(:overrides)`
      3. both: parenthesized OR
    """
    parts: list[str] = []
    params: dict[str, Any] = {}
    if accounts:
        parts.append("account_id = ANY(:accounts)")
        params["accounts"] = [str(a) for a in accounts]
    if override_campaigns:
        parts.append("campaign_id = ANY(:overrides)")
        params["overrides"] = [str(c) for c in override_campaigns]
    if not parts:
        # Shouldn't reach here — caller checked for empty scope. Defend.
        return "FALSE", {}
    return " OR ".join(parts), params


def _googleads_snapshot(
    db, org_id: str, facility_id: str, resolver: FacilityResolver,
) -> dict | None:
    """7-day Google rollup. Cost is in micros — divide by 1M for dollars.

    Scope mirrors `_meta_snapshot`: accounts (Google customer_ids) +
    override campaigns.
    """
    accounts, override_campaigns = resolver.get_facility_campaign_scope(
        facility_id, "google",
    )
    if not accounts and not override_campaigns:
        return None  # facility has no Google presence — skip cleanly

    now = datetime.now(timezone.utc).date()
    start = now - timedelta(days=7)
    prior_start = now - timedelta(days=14)

    where_clause, params = _build_google_scope_where(accounts, override_campaigns)
    params.update({"org": org_id, "start": start, "end": now})

    row = db.execute(text(f"""
        SELECT
            COALESCE(SUM(cost_micros), 0) / 1000000.0 AS spend,
            COALESCE(SUM(clicks), 0)                  AS clicks,
            COALESCE(SUM(conversions), 0)             AS conversions,
            COALESCE(SUM(conversion_value), 0)        AS conv_value,
            COALESCE(SUM(impressions), 0)             AS impressions
        FROM campaign_performance
        WHERE organization_id = :org AND date >= :start AND date < :end
          AND ({where_clause})
    """), params).fetchone()

    prior_params = dict(params)
    prior_params.update({"start": prior_start, "end": start})
    prior = db.execute(text(f"""
        SELECT
            COALESCE(SUM(cost_micros), 0) / 1000000.0,
            COALESCE(SUM(conversions), 0)
        FROM campaign_performance
        WHERE organization_id = :org AND date >= :start AND date < :end
          AND ({where_clause})
    """), prior_params).fetchone()

    spend = float(row[0] or 0)
    if spend < 1:
        return None

    conversions = float(row[2] or 0)
    cpl = (spend / conversions) if conversions > 0 else 0.0
    prior_spend = float(prior[0] or 0)
    prior_conversions = float(prior[1] or 0)
    prior_cpl = (prior_spend / prior_conversions) if prior_conversions > 0 else 0.0

    return {
        "module": "googleads",
        "window_days": 7,
        "spend":            round(spend, 2),
        "clicks":           int(row[1] or 0),
        "conversions":      round(conversions, 1),
        "conversion_value": round(float(row[3] or 0), 2),
        "impressions":      int(row[4] or 0),
        "cpl":              round(cpl, 2),
        "spend_prior":      round(prior_spend, 2),
        "conversions_prior": round(prior_conversions, 1),
        "cpl_prior":        round(prior_cpl, 2),
        "summary": f"${spend:,.0f} spend · {conversions:.0f} conversions",
    }


def _build_google_scope_where(
    accounts: list[str], override_campaigns: list[str],
) -> tuple[str, dict[str, Any]]:
    """Same shape as `_build_meta_scope_where` but for campaign_performance.

    campaign_performance stores customer_id as BIGINT (not string), so we
    cast accounts to int when filtering. Override campaign IDs are also
    cast to bigint. Bad / non-numeric ids are dropped silently — they
    can't match anything anyway.
    """
    parts: list[str] = []
    params: dict[str, Any] = {}
    if accounts:
        casted = _safe_bigints(accounts)
        if casted:
            parts.append("customer_id = ANY(:accounts)")
            params["accounts"] = casted
    if override_campaigns:
        casted = _safe_bigints(override_campaigns)
        if casted:
            parts.append("campaign_id = ANY(:overrides)")
            params["overrides"] = casted
    if not parts:
        return "FALSE", {}
    return " OR ".join(parts), params


def _safe_bigints(values: list[Any]) -> list[int]:
    """Cast a list to int, dropping anything that doesn't parse cleanly.

    Used because campaign_performance.customer_id / campaign_id are BIGINT
    columns while the resolver stores ids as text.
    """
    out: list[int] = []
    for v in values:
        try:
            out.append(int(v))
        except (TypeError, ValueError):
            continue
    return out


def _ctm_snapshot(db, org_id: str, facility_id: str) -> dict | None:
    """7-day CTM rollup. call_level_data is the tracked-call source.

    call_level_data carries a `facility_id` column (Epic 12 Phase 2.3),
    so the scope is a direct equality filter — no resolver needed. Rows
    with a NULL facility_id (legacy / pre-backfill) are dropped from the
    per-facility rollup; they'd otherwise count toward every facility.
    """
    now = datetime.now(timezone.utc)
    start = now - timedelta(days=7)
    prior_start = now - timedelta(days=14)
    today_start = datetime(now.year, now.month, now.day, tzinfo=timezone.utc)

    row = db.execute(text("""
        SELECT
            COUNT(*)                                                   AS total,
            COUNT(*) FILTER (WHERE call_datetime >= :today_start)      AS today,
            COUNT(*) FILTER (
                WHERE call_outcome IN ('voicemail', 'missed', 'abandoned')
            )                                                          AS missed,
            COALESCE(AVG(call_duration_seconds), 0)                    AS avg_duration
        FROM call_level_data
        WHERE organization_id = :org
          AND call_datetime >= :start
          AND call_datetime < :end
          AND facility_id = :facility
    """), {
        "org": org_id, "start": start, "end": now,
        "today_start": today_start, "facility": facility_id,
    }).fetchone()

    prior = db.execute(text("""
        SELECT
            COUNT(*) AS total,
            COUNT(*) FILTER (
                WHERE call_outcome IN ('voicemail', 'missed', 'abandoned')
            ) AS missed
        FROM call_level_data
        WHERE organization_id = :org
          AND call_datetime >= :start
          AND call_datetime < :end
          AND facility_id = :facility
    """), {
        "org": org_id, "start": prior_start, "end": start,
        "facility": facility_id,
    }).fetchone()

    total = int(row[0] or 0)
    if total == 0:
        return None

    return {
        "module": "ctm",
        "window_days": 7,
        "calls_total":       total,
        "calls_today":       int(row[1] or 0),
        "calls_missed":      int(row[2] or 0),
        "avg_duration_sec":  round(float(row[3] or 0), 1),
        "calls_total_prior":  int(prior[0] or 0),
        "calls_missed_prior": int(prior[1] or 0),
        "summary": f"{total:,} calls · {int(row[2] or 0):,} missed",
    }


# ---------------------------------------------------------------------------
# Headline metric — one key number per module's launcher card
# ---------------------------------------------------------------------------

def _compute_headline_metric(snapshot: dict, module: str) -> dict | None:
    """Pick the single most-important inline number for the module's
    launcher card. The launcher renders this at the bottom-right of the
    card, just above the 'Open →' footer.

    Returns a `{ value, prefix?, suffix?, label }` dict matching the
    LauncherIdentity.metric type on the frontend. None when the module
    doesn't have a meaningful headline metric in this snapshot."""
    if module == "meta":
        cpm = snapshot.get("cpm")
        if cpm is None:
            return None
        return {"value": round(float(cpm), 2), "prefix": "$", "suffix": None, "label": "CPM"}

    if module == "googleads":
        cpl = snapshot.get("cpl")
        if cpl is None or cpl == 0:
            return None
        return {"value": round(float(cpl), 2), "prefix": "$", "suffix": None, "label": "CPL"}

    if module == "ctm":
        calls = snapshot.get("calls_today")
        if calls is None:
            return None
        return {"value": int(calls), "prefix": None, "suffix": None, "label": "calls today"}

    return None


# ---------------------------------------------------------------------------
# Claude call — same shape as v2.0 but bound to a module context
# ---------------------------------------------------------------------------

def _call_claude_for_module_brief(snapshot: dict, org_name: str, module: str) -> dict | None:
    """Ask Claude for one finding scoped to the module. Returns the
    parsed JSON or None on any failure (caller falls back to a stub)."""
    try:
        import anthropic

        if not settings.ANTHROPIC_API_KEY:
            logger.warning("ANTHROPIC_API_KEY not configured; skipping Claude call")
            return None

        client = anthropic.Anthropic(api_key=settings.ANTHROPIC_API_KEY)
        module_label = _MODULE_LABELS[module]

        user_msg = (
            f"Organization: {org_name}\n"
            f"Module: {module_label}\n\n"
            f"Snapshot (JSON, last 7 days vs prior 7 days):\n"
            f"{json.dumps(snapshot, indent=2)}"
        )

        response = client.messages.create(
            model=settings.ANTHROPIC_MODEL,
            max_tokens=600,
            system=_BRIEF_SYSTEM_PROMPT.format(module_label=module_label),
            messages=[{"role": "user", "content": user_msg}],
        )

        if not response.content:
            return None

        raw = response.content[0].text.strip()
        # Tolerate fenced JSON.
        if raw.startswith("```"):
            raw = raw.strip("`")
            if raw.lower().startswith("json"):
                raw = raw[4:]
            raw = raw.strip()

        parsed = json.loads(raw)
        for k in ("severity", "headline", "body", "seed_question"):
            if not parsed.get(k):
                logger.warning(f"Brief missing key '{k}' for {org_name} module={module}")
                return None
        if parsed["severity"] not in ("info", "watch", "urgent"):
            logger.warning(
                f"Invalid severity {parsed['severity']!r} for {org_name} module={module}"
            )
            return None
        return parsed

    except json.JSONDecodeError as e:
        logger.warning(f"Brief JSON parse failed for {org_name} module={module}: {e}")
        return None
    except Exception as e:
        logger.error(f"Brief Claude call failed for {org_name} module={module}: {e}")
        return None


# Backward-compat shim: the old single-brief Claude helper had a slightly
# different name. Tests still reference it; keep a thin alias so the v2.2
# brief tests (which exercise JSON parsing) still pass against the v2.3
# implementation.
def _call_claude_for_brief(snapshot: dict, org_name: str) -> dict | None:
    """Deprecated alias for _call_claude_for_module_brief — defaults to the
    'meta' module label so legacy tests pass."""
    # Synthesize a default `module` so the prompt formats correctly.
    return _call_claude_for_module_brief(
        snapshot=snapshot, org_name=org_name, module="meta"
    )


# Backward-compat shim for tests that called _generate_for_org_module
# pre-Phase 3.5. New code should use _generate_for_org_facility_module
# directly. The shim looks up the org's default facility and forwards.
def _generate_for_org_module(org_id: str, org_name: str, module: str) -> str:
    """Deprecated shim — forwards to the per-facility helper using the
    org's default facility. New callers should resolve the facility
    explicitly and call `_generate_for_org_facility_module`.
    """
    db = get_unscoped_session()
    try:
        row = db.execute(text("""
            SELECT id, name FROM facilities
            WHERE organization_id = :org
              AND is_active = true
            ORDER BY is_default DESC, name ASC
            LIMIT 1
        """), {"org": org_id}).fetchone()
        if not row:
            logger.warning(
                f"_generate_for_org_module: no active facility for {org_name} ({org_id})"
            )
            return "skipped"
        facility_id, facility_name = str(row[0]), row[1]
    finally:
        db.close()
    return _generate_for_org_facility_module(
        org_id, org_name, facility_id, facility_name, module,
    )
