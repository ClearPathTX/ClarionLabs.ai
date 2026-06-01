"""Phase 6 — proactive anomaly detection for the analyst surface.

Hourly worker that computes (org × platform × metric) anomalies against a
trailing 14-day rolling baseline AND a `kpi_baselines.yaml` band-cross. Both
signals must fire before a `Notification` row is written, which keeps volume
low and surfaces only material changes.

Schedule: hourly at :15 between 09:00 and 17:00 UTC. Per-user `quiet_hours`
(in user TZ) further suppress write-time delivery — see `_should_notify_now`.

Detector mechanics
------------------
For each (organization, platform, metric):

  1. Pull the last 15 daily values from the platform's daily-rollup table
     (today + trailing 14). If fewer than 8 datapoints exist, skip — the
     baseline isn't meaningful yet.
  2. Compute `mean` and `stddev` of the trailing 14 (excluding today).
  3. Compute `z = (today - mean) / stddev`.
  4. Classify both `mean` and `today` against `kpi_baselines.classify()`. A
     band cross is when `today.band` is strictly worse than `mean.band`.
     `direction` from the baseline tells us which way "worse" goes.
  5. Fire iff |z| ≥ user's z-threshold (low=3.0 / medium=2.5 / high=2.0)
     AND a band-cross occurred AND `confidence ≥ user.anomaly_min_confidence`.

`confidence = min(|z| / 3.0, 1.0) * band_severity_weight` where
band_severity_weight grows as the new band gets worse (good=0.6, review=0.85,
action=1.0). This biases against alerting on 12% spikes that are still inside
the "good" band.

Dedupe
------
Each candidate gets a `dedupe_key = sha256(org|platform|entity_id|metric|day)`.
Before writing, we check the partial index `ix_notifications_anomaly_org_dedup`
for any row with the same key in the past 24h. If one exists, skip silently.

LLM cost
--------
Zero. Title and message are templated (`_format_title`, `_format_message`).
Claude only enters the loop when the user clicks the notification → analyst.
"""
from __future__ import annotations

import hashlib
import statistics
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable, Optional
from zoneinfo import ZoneInfo

from loguru import logger
from sqlalchemy import text
from sqlalchemy.orm import Session

from typing import TYPE_CHECKING

from app.db.session import get_unscoped_session
from app.llm.kpi_baselines import BaselineResolver, KpiClassification, classify
from app.workers.celery_app import celery_app

if TYPE_CHECKING:
    # Type-only import. At runtime FacilityResolver is imported lazily inside
    # detect_anomalies() — importing it at module top creates a circular import
    # via the task-module bootstrap (facility_resolver → … → this module).
    from app.services.facility_resolver import FacilityResolver


# ---------------------------------------------------------------------------
# Tunables / constants
# ---------------------------------------------------------------------------

# Sensitivity → z-threshold map. Lower threshold = more notifications.
_SENSITIVITY_Z_THRESHOLDS: dict[str, float] = {
    "low": 3.0,
    "medium": 2.5,
    "high": 2.0,
}
_DEFAULT_SENSITIVITY = "medium"

# Band severity weights for the confidence calculation. Worse band = more weight.
_BAND_SEVERITY_WEIGHT: dict[str, float] = {
    "excellent": 0.4,
    "good": 0.6,
    "review": 0.85,
    "action": 1.0,
}

# Ordering for the band-cross check. Index 0 is best; higher index is worse.
_BAND_RANK: dict[str, int] = {"excellent": 0, "good": 1, "review": 2, "action": 3}

# Minimum trailing datapoints before a baseline is meaningful.
_MIN_BASELINE_POINTS = 8

# How far back the dedupe index looks. Same anomaly fired in the last 24h is
# suppressed.
_DEDUPE_LOOKBACK_HOURS = 24

# Default user TZ when `users.timezone` is null.
_DEFAULT_USER_TZ = "America/New_York"

# Business hours in the user's local time. Outside these, we defer the
# notification's `created_at` to the next business-hour edge.
_BUSINESS_HOUR_START = 9   # 09:00 local
_BUSINESS_HOUR_END = 17    # 17:00 local


# ---------------------------------------------------------------------------
# Per-platform metric specs
# ---------------------------------------------------------------------------
# Each metric spec describes how to pull daily values for that platform from
# the relevant rollup table. We keep this small and declarative so adding a
# platform is one entry here + one branch in `_pull_daily_series`.

class _MetricSpec:
    """Lightweight descriptor for one (platform, metric) pair."""

    __slots__ = ("platform", "metric", "label", "entity_type", "baseline_platform")

    def __init__(
        self,
        platform: str,            # 'meta' | 'google' | 'ctm'
        metric: str,              # column / metric name we surface in title
        label: str,               # human label for the title ('CPM', 'CTR')
        entity_type: str,         # 'campaign' | 'account' (entity granularity)
        baseline_platform: str,   # key into kpi_baselines.yaml ('meta_ads' etc.)
    ):
        self.platform = platform
        self.metric = metric
        self.label = label
        self.entity_type = entity_type
        self.baseline_platform = baseline_platform


# Phase 6 ships with a small initial set; expand here as we get user feedback.
_METRIC_SPECS: tuple[_MetricSpec, ...] = (
    _MetricSpec("meta",   "cpm",        "CPM",  "campaign", "meta_ads"),
    _MetricSpec("meta",   "ctr",        "CTR",  "campaign", "meta_ads"),
    _MetricSpec("meta",   "frequency",  "frequency", "campaign", "meta_ads"),
    _MetricSpec("google", "cpl",        "CPL",  "campaign", "google_ads"),
    _MetricSpec("google", "ctr_search", "search CTR", "campaign", "google_ads"),
)


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

class _Candidate:
    """One detector candidate before user-side gating."""

    __slots__ = (
        "org_id", "spec", "entity_id", "entity_name",
        "today_value", "mean", "stddev", "z_score", "delta_pct",
        "today_class", "mean_class", "confidence", "today_date",
    )

    def __init__(
        self,
        org_id: str,
        spec: _MetricSpec,
        entity_id: str,
        entity_name: Optional[str],
        today_value: float,
        mean: float,
        stddev: float,
        z_score: float,
        delta_pct: float,
        today_class: KpiClassification,
        mean_class: KpiClassification,
        confidence: float,
        today_date: date,
    ):
        self.org_id = org_id
        self.spec = spec
        self.entity_id = entity_id
        self.entity_name = entity_name
        self.today_value = today_value
        self.mean = mean
        self.stddev = stddev
        self.z_score = z_score
        self.delta_pct = delta_pct
        self.today_class = today_class
        self.mean_class = mean_class
        self.confidence = confidence
        self.today_date = today_date


# ---------------------------------------------------------------------------
# Main task entrypoint
# ---------------------------------------------------------------------------

@celery_app.task(
    name="app.workers.anomaly_detection_tasks.detect_anomalies",
    bind=True,
    max_retries=2,
    soft_time_limit=600,
)
def detect_anomalies(self) -> dict[str, Any]:
    """Top-level hourly task. Fans out to per-(org, spec) detection."""
    started = datetime.now(timezone.utc)
    summary = {"orgs_seen": 0, "candidates": 0, "fired": 0, "deduped": 0, "deferred": 0}

    # Lazy import — see the TYPE_CHECKING note at the top (circular import).
    from app.services.facility_resolver import FacilityResolver

    db = get_unscoped_session()
    try:
        org_ids = _list_active_orgs(db)
        summary["orgs_seen"] = len(org_ids)

        for org_id in org_ids:
            # Epic 12 Phase D — warm one FacilityResolver per org so each
            # anomaly notification can be stamped with the facility its
            # campaign/account belongs to. Never let a warm failure break the run.
            try:
                facility_resolver = FacilityResolver.warm_for_org(db, org_id)
            except Exception as e:  # noqa: BLE001
                logger.warning(f"facility resolver warm failed for org={org_id}: {e!r}")
                facility_resolver = None

            # Epic 12 — benchmarks. One indexed SELECT per org gives the org's
            # customized KPI bands; band-cross detection then uses the org's own
            # definition of good/bad instead of the global default. Paired with
            # the facility_resolver above, the band lookup is narrowed to the
            # entity's facility when one maps (else org-level / global).
            # Filters by org_id explicitly — safe under the unscoped session.
            try:
                baseline_resolver = BaselineResolver.warm_for_org(db, org_id)
            except Exception as e:  # noqa: BLE001
                logger.warning(f"baseline resolver warm failed for org={org_id}: {e!r}")
                baseline_resolver = None

            for spec in _METRIC_SPECS:
                try:
                    candidates = _detect_for_org_metric(
                        db, org_id, spec, baseline_resolver, facility_resolver
                    )
                except Exception as e:  # pragma: no cover — never let one cell break the task
                    logger.warning(
                        f"anomaly detector failed for org={org_id} "
                        f"platform={spec.platform} metric={spec.metric}: {e!r}"
                    )
                    continue

                for cand in candidates:
                    summary["candidates"] += 1
                    result = _persist_candidate(db, cand, facility_resolver)
                    summary[result] = summary.get(result, 0) + 1

        db.commit()
    finally:
        db.close()

    elapsed_ms = int((datetime.now(timezone.utc) - started).total_seconds() * 1000)
    logger.info(f"anomaly detector run complete in {elapsed_ms}ms | {summary}")
    return summary


# ---------------------------------------------------------------------------
# Org enumeration
# ---------------------------------------------------------------------------

def _list_active_orgs(db: Session) -> list[str]:
    """Active orgs eligible for anomaly detection.

    Phase 6 only fires for orgs in `status='active'`. Trial-expired and
    canceled orgs don't get noisy notifications they can't act on. Free-tier
    orgs DO get them — the gate is account status, not subscription tier.
    """
    rows = db.execute(text(
        """
        SELECT id
          FROM organizations
         WHERE status = 'active'
        """
    )).fetchall()
    return [r[0] for r in rows]


# ---------------------------------------------------------------------------
# Per-(org, spec) detection
# ---------------------------------------------------------------------------

def _detect_for_org_metric(
    db: Session,
    org_id: str,
    spec: _MetricSpec,
    baseline_resolver: Optional[BaselineResolver] = None,
    facility_resolver: "Optional[FacilityResolver]" = None,
) -> list[_Candidate]:
    """Pull rolling series, run the two-signal detector, return candidates."""
    series_by_entity = _pull_daily_series(db, org_id, spec)
    if not series_by_entity:
        return []

    out: list[_Candidate] = []
    for entity_id, entity_name, rows in series_by_entity:
        cand = _evaluate_series(
            org_id, spec, entity_id, entity_name, rows,
            baseline_resolver, facility_resolver,
        )
        if cand is not None:
            out.append(cand)
    return out


def _pull_daily_series(
    db: Session,
    org_id: str,
    spec: _MetricSpec,
) -> list[tuple[str, Optional[str], list[tuple[date, float]]]]:
    """Pull the last 15 daily (date, value) tuples per entity for this metric.

    Returns a list of (entity_id, entity_name, [(date, value), ...]) tuples.
    Today is included as the trailing-edge value the detector will evaluate.
    """
    today = datetime.now(timezone.utc).date()
    start = today - timedelta(days=14)

    if spec.platform == "meta":
        # Aggregate per (campaign_id, date) — meta_ads_insights_daily is per-ad.
        sql = text(
            """
            SELECT
                campaign_id              AS entity_id,
                NULL                     AS entity_name,
                date::date               AS d,
                CASE :metric
                  WHEN 'cpm'       THEN AVG(cpm)
                  WHEN 'ctr'       THEN AVG(ctr)
                  WHEN 'frequency' THEN AVG(frequency)
                END AS value
              FROM meta_ads_insights_daily
             WHERE organization_id = :org_id
               AND date >= :start
               AND date <= :today
               AND campaign_id IS NOT NULL
             GROUP BY campaign_id, date::date
            """
        )
        params = {"org_id": org_id, "start": start, "today": today, "metric": spec.metric}

    elif spec.platform == "google":
        column_by_metric = {
            "cpl": "cost_per_conversion",
            "ctr_search": "click_through_rate",
        }
        col = column_by_metric.get(spec.metric)
        if col is None:
            return []
        sql = text(
            f"""
            SELECT
                CAST(campaign_id AS TEXT) AS entity_id,
                MAX(campaign_name)        AS entity_name,
                date::date                AS d,
                AVG({col})                AS value
              FROM campaign_performance
             WHERE organization_id = :org_id
               AND date >= :start
               AND date <= :today
               AND campaign_id IS NOT NULL
             GROUP BY campaign_id, date::date
            """
        )
        params = {"org_id": org_id, "start": start, "today": today}

    else:
        # Phase 6 ships meta + google. CTM / Salesforce in a future phase.
        return []

    rows = db.execute(sql, params).fetchall()

    by_entity: dict[str, list[tuple[date, float]]] = {}
    names: dict[str, Optional[str]] = {}
    for r in rows:
        eid = str(r[0])
        names[eid] = r[1]
        if r[3] is None:
            continue
        try:
            v = float(r[3])
        except (TypeError, ValueError):
            continue
        by_entity.setdefault(eid, []).append((r[2], v))

    out = []
    for eid, points in by_entity.items():
        # Order ascending by date so today is last.
        points.sort(key=lambda p: p[0])
        out.append((eid, names.get(eid), points))
    return out


# ---------------------------------------------------------------------------
# Two-signal detector
# ---------------------------------------------------------------------------

def _evaluate_series(
    org_id: str,
    spec: _MetricSpec,
    entity_id: str,
    entity_name: Optional[str],
    rows: list[tuple[date, float]],
    baseline_resolver: Optional[BaselineResolver] = None,
    facility_resolver: "Optional[FacilityResolver]" = None,
) -> Optional[_Candidate]:
    """Run the two-signal detector on a single entity's series.

    Returns a Candidate when both signals fire, else None.

    ``baseline_resolver`` (Epic 12 — benchmarks) carries the org's customized
    KPI bands; when None the global behavioral-health defaults are used. When a
    ``facility_resolver`` is also supplied, the entity is mapped to its facility
    and the band lookup is narrowed to that facility's overrides (falling back
    to org-level when the entity has no facility or the facility has no
    override). The band-cross logic is identical either way — it operates on
    the resulting ``KpiClassification.band``.
    """
    if len(rows) < _MIN_BASELINE_POINTS + 1:
        return None

    today_date, today_value = rows[-1]
    trailing = [v for (_, v) in rows[:-1]]
    if len(trailing) < _MIN_BASELINE_POINTS:
        return None

    mean = statistics.fmean(trailing)
    try:
        stddev = statistics.stdev(trailing)
    except statistics.StatisticsError:
        return None
    if stddev <= 0:
        return None

    z = (today_value - mean) / stddev
    delta_pct = ((today_value - mean) / mean * 100.0) if mean else 0.0

    # Epic 12 Phase D — narrow the benchmark bands to the entity's facility when
    # we can map it; otherwise the org-level (or global) resolver is used.
    band_resolver = baseline_resolver
    if baseline_resolver is not None and facility_resolver is not None:
        facility_id = _resolve_entity_facility(
            facility_resolver, spec.platform, spec.entity_type, entity_id
        )
        if facility_id:
            band_resolver = baseline_resolver.for_facility(facility_id)

    today_class = classify(
        spec.baseline_platform, spec.metric, today_value, resolver=band_resolver
    )
    mean_class = classify(
        spec.baseline_platform, spec.metric, mean, resolver=band_resolver
    )
    if today_class is None or mean_class is None:
        return None

    if not _is_band_cross_worse(today_class, mean_class):
        return None

    band_weight = _BAND_SEVERITY_WEIGHT.get(today_class.band, 0.5)
    confidence = min(abs(z) / 3.0, 1.0) * band_weight

    return _Candidate(
        org_id=org_id,
        spec=spec,
        entity_id=entity_id,
        entity_name=entity_name,
        today_value=today_value,
        mean=mean,
        stddev=stddev,
        z_score=z,
        delta_pct=delta_pct,
        today_class=today_class,
        mean_class=mean_class,
        confidence=confidence,
        today_date=today_date,
    )


def _is_band_cross_worse(today: KpiClassification, mean: KpiClassification) -> bool:
    """True iff `today.band` is strictly worse than `mean.band`.

    For higher_is_better metrics, "worse" is a lower band rank (closer to 0)
    — but our band rank is already in worse-direction order (excellent=0, action=3),
    so a band cross from `mean` to `today` toward worse is `today.rank > mean.rank`.

    The kpi_baselines library normalizes both directions when assigning bands —
    `excellent` is always best, `action` is always worst — so we can compare
    band ranks regardless of direction.
    """
    return _BAND_RANK.get(today.band, -1) > _BAND_RANK.get(mean.band, -1)


# ---------------------------------------------------------------------------
# Persistence (with dedupe + per-user fan-out)
# ---------------------------------------------------------------------------

def _resolve_entity_facility(
    resolver: "Optional[FacilityResolver]",
    platform: str,
    entity_type: str,
    entity_id: str,
) -> Optional[str]:
    """Resolve the facility an entity belongs to from its primitives, or None.

    Epic 12 Phase D — `entity_type` is 'campaign' or 'account'. Accounts: the
    entity_id IS the account id → direct lookup (try both bare + act_-prefixed
    forms, since Meta account ids carry the prefix in the resolver cache but
    not in the insights tables). Campaigns: we only have the campaign_id (no
    account), so resolve via the campaign-override cache; a campaign with no
    explicit override resolves to None (the notification stays org-level — the
    safe default). Returns None on any failure — attribution is best-effort.
    """
    if resolver is None:
        return None
    try:
        if entity_type == "account":
            return (
                resolver.resolve_account_to_facility(platform, entity_id)
                or resolver.resolve_account_to_facility(platform, f"act_{entity_id}")
            )
        return resolver.resolve_campaign_id_to_facility(platform, entity_id)
    except Exception:  # noqa: BLE001 — never let attribution break a notification
        return None


def _resolve_candidate_facility(
    cand: _Candidate, resolver: "Optional[FacilityResolver]"
) -> Optional[str]:
    """Resolve the facility a candidate's entity belongs to (see
    `_resolve_entity_facility`)."""
    return _resolve_entity_facility(
        resolver, cand.spec.platform, cand.spec.entity_type, cand.entity_id
    )


def _persist_candidate(
    db: Session, cand: _Candidate, facility_resolver: "Optional[FacilityResolver]" = None
) -> str:
    """Per-user gate, dedupe check, then write Notification rows.

    Returns 'fired' / 'deduped' / 'deferred' / 'skipped' for accounting.
    """
    dedupe_key = _build_dedupe_key(cand)
    if _is_recent_duplicate(db, cand.org_id, dedupe_key):
        return "deduped"

    targets = _list_notification_targets(db, cand.org_id)
    if not targets:
        return "skipped"

    extra = _build_extra_data(cand, dedupe_key)
    title = _format_title(cand)
    message = _format_message(cand)
    severity = _severity_from_band(cand.today_class.band)
    facility_id = _resolve_candidate_facility(cand, facility_resolver)

    fired_any = False
    deferred_any = False

    # Mature accounts with low daily variance rarely reach z >= 2.0 even on
    # genuinely material moves, and the band-weight × |z|/3 confidence formula
    # then can't clear the default 0.6 min_confidence — which is why this task
    # silently produced zero notifications for every production org since
    # launch. Cross-into-action and cross-into-review are themselves material
    # signals: a campaign moving from "excellent" to "action" is meaningful
    # regardless of how many sigmas the daily series happens to be. Override
    # both z and min_confidence gates for material crosses. Cosmetic moves
    # within healthy ranges (excellent→good) still need z to fire, so we don't
    # spam on noise.
    material_band_cross = cand.today_class.band in ("review", "action")

    for tgt in targets:
        if not tgt["enabled"]:
            continue
        if not material_band_cross:
            if tgt["sensitivity_min_confidence"] > cand.confidence:
                continue
            if tgt["sensitivity_z_threshold"] > abs(cand.z_score):
                continue
        muted = set(tgt["muted_types"] or [])
        if "anomaly_detected" in muted:
            continue

        notify_at = _next_business_hour(tgt["timezone"], tgt.get("quiet_hours"))
        # `notify_at is None` means "deliver now". Anything else defers `created_at`.
        if notify_at is None:
            db.execute(text(
                """
                INSERT INTO notifications
                    (organization_id, user_id, title, message, notification_type,
                     severity, is_read, extra_data, facility_id, created_at)
                VALUES
                    (:org_id, :uid, :title, :message, 'anomaly_detected',
                     :severity, false, CAST(:extra AS JSONB), :facility_id, now())
                """
            ), {
                "org_id": cand.org_id,
                "uid": tgt["user_id"],
                "title": title,
                "message": message,
                "severity": severity,
                "extra": _json_dumps(extra),
                "facility_id": facility_id,
            })
            fired_any = True
        else:
            db.execute(text(
                """
                INSERT INTO notifications
                    (organization_id, user_id, title, message, notification_type,
                     severity, is_read, extra_data, facility_id, created_at)
                VALUES
                    (:org_id, :uid, :title, :message, 'anomaly_detected',
                     :severity, false, CAST(:extra AS JSONB), :facility_id, :notify_at)
                """
            ), {
                "org_id": cand.org_id,
                "uid": tgt["user_id"],
                "title": title,
                "message": message,
                "severity": severity,
                "extra": _json_dumps(extra),
                "facility_id": facility_id,
                "notify_at": notify_at,
            })
            deferred_any = True

    if fired_any:
        return "fired"
    if deferred_any:
        return "deferred"
    return "skipped"


def _build_dedupe_key(cand: _Candidate) -> str:
    raw = f"{cand.org_id}|{cand.spec.platform}|{cand.entity_id}|{cand.spec.metric}|{cand.today_date.isoformat()}"
    return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _is_recent_duplicate(db: Session, org_id: str, dedupe_key: str) -> bool:
    """Hits the partial index `ix_notifications_anomaly_org_dedup` from migration 161."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=_DEDUPE_LOOKBACK_HOURS)
    row = db.execute(text(
        """
        SELECT 1
          FROM notifications
         WHERE organization_id = :org_id
           AND notification_type = 'anomaly_detected'
           AND extra_data->>'dedupe_key' = :key
           AND created_at >= :cutoff
         LIMIT 1
        """
    ), {"org_id": org_id, "key": dedupe_key, "cutoff": cutoff}).first()
    return row is not None


def _list_notification_targets(db: Session, org_id: str) -> list[dict[str, Any]]:
    """Return one record per org user that should be considered for delivery.

    Joins `users` -> `organization_members` -> `user_preferences`. The detector
    fans out to org admins by default; customers can extend via custom roles
    later. Phase 6 ships with admin + owner targeting.
    """
    rows = db.execute(text(
        """
        SELECT
            u.id                                   AS user_id,
            COALESCE(u.timezone, :default_tz)      AS timezone,
            COALESCE(p.anomaly_notifications_enabled, true)   AS enabled,
            COALESCE(p.anomaly_min_confidence, 0.6)           AS min_conf,
            COALESCE(p.anomaly_sensitivity, 'medium')         AS sensitivity,
            COALESCE(p.muted_notification_types, '[]'::jsonb) AS muted,
            p.quiet_hours                          AS quiet_hours
          FROM users u
          JOIN organization_members om ON om.user_id = u.id
          LEFT JOIN user_preferences p ON p.user_id = u.id
         WHERE om.organization_id = :org_id
           AND om.status = 'active'
           AND om.role IN ('owner', 'admin')
        """
    ), {"org_id": org_id, "default_tz": _DEFAULT_USER_TZ}).fetchall()

    out: list[dict[str, Any]] = []
    for r in rows:
        sensitivity = r.sensitivity if r.sensitivity in _SENSITIVITY_Z_THRESHOLDS else _DEFAULT_SENSITIVITY
        out.append({
            "user_id": r.user_id,
            "timezone": r.timezone or _DEFAULT_USER_TZ,
            "enabled": bool(r.enabled),
            "sensitivity_min_confidence": float(r.min_conf),
            "sensitivity_z_threshold": _SENSITIVITY_Z_THRESHOLDS[sensitivity],
            "muted_types": list(r.muted) if r.muted else [],
            "quiet_hours": r.quiet_hours,
        })
    return out


def _next_business_hour(tz_name: str, quiet_hours: Optional[dict]) -> Optional[datetime]:
    """Return None if delivery is allowed now; otherwise the deferred timestamp.

    Two gates:
      1. Hard business-hours ceiling (09:00-17:00 local).
      2. User-defined quiet_hours (HH:MM-HH:MM in their TZ).
    """
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = ZoneInfo(_DEFAULT_USER_TZ)
    now_local = datetime.now(tz)

    in_business = _BUSINESS_HOUR_START <= now_local.hour < _BUSINESS_HOUR_END
    in_quiet = _is_in_quiet_hours(now_local, quiet_hours)

    if in_business and not in_quiet:
        return None

    # Defer to the next business-hour edge in user-local time.
    candidate = now_local.replace(hour=_BUSINESS_HOUR_START, minute=0, second=0, microsecond=0)
    if now_local.hour >= _BUSINESS_HOUR_END:
        candidate = candidate + timedelta(days=1)
    return candidate.astimezone(timezone.utc)


def _is_in_quiet_hours(now_local: datetime, quiet_hours: Optional[dict]) -> bool:
    if not quiet_hours:
        return False
    start = quiet_hours.get("start")
    end = quiet_hours.get("end")
    if not start or not end:
        return False
    try:
        sh, sm = (int(x) for x in start.split(":"))
        eh, em = (int(x) for x in end.split(":"))
    except (ValueError, AttributeError):
        return False
    cur = now_local.hour * 60 + now_local.minute
    a = sh * 60 + sm
    b = eh * 60 + em
    if a == b:
        return False
    if a < b:
        return a <= cur < b
    # Window wraps midnight (e.g. 22:00–07:00).
    return cur >= a or cur < b


def _build_extra_data(cand: _Candidate, dedupe_key: str) -> dict[str, Any]:
    window_start = (cand.today_date - timedelta(days=14)).isoformat()
    window_end = cand.today_date.isoformat()
    direction_word = "jumped" if cand.today_value > cand.mean else "dropped"
    seed = (
        f"Why did {cand.spec.platform.title()} {cand.spec.label} on "
        f"{cand.entity_name or cand.entity_id} {direction_word} "
        f"{abs(cand.delta_pct):.0f}% overnight?"
    )
    return {
        "dedupe_key": dedupe_key,
        "platform": cand.spec.platform,
        "metric": cand.spec.metric,
        "metric_label": cand.spec.label,
        "entity": {
            "type": cand.spec.entity_type,
            "id": cand.entity_id,
            "name": cand.entity_name,
        },
        "current_value": round(cand.today_value, 4),
        "baseline_mean": round(cand.mean, 4),
        "baseline_stddev": round(cand.stddev, 4),
        "z_score": round(cand.z_score, 3),
        "delta_pct": round(cand.delta_pct, 2),
        "band_before": cand.mean_class.band,
        "band_after": cand.today_class.band,
        "confidence": round(cand.confidence, 3),
        "window": {
            "start": f"{window_start}T00:00:00Z",
            "end": f"{window_end}T23:59:59Z",
        },
        "suggested_investigation": _format_suggested_investigation(cand),
        "seed_prompt": seed,
    }


def _format_title(cand: _Candidate) -> str:
    direction = "jumped" if cand.today_value > cand.mean else "dropped"
    name = cand.entity_name or f"campaign {cand.entity_id}"
    return (
        f"{cand.spec.platform.title()} {cand.spec.label} on {name} "
        f"{direction} {abs(cand.delta_pct):.0f}% overnight"
    )


def _format_message(cand: _Candidate) -> str:
    name = cand.entity_name or f"campaign {cand.entity_id}"
    direction = "above" if cand.today_value > cand.mean else "below"
    return (
        f"Today's {cand.spec.label} for {name} is {direction} the 14-day baseline "
        f"by {abs(cand.z_score):.1f}σ "
        f"(today {cand.today_value:.2f} vs baseline {cand.mean:.2f}). "
        f"Band shifted {cand.mean_class.band} → {cand.today_class.band}."
    )


def _format_suggested_investigation(cand: _Candidate) -> str:
    metric = cand.spec.metric
    name = cand.entity_name or f"campaign {cand.entity_id}"
    if metric == "cpm" and cand.today_value > cand.mean:
        return f"Check audience saturation and frequency on {name} over the last 14 days."
    if metric == "ctr" and cand.today_value < cand.mean:
        return f"Inspect creative fatigue or audience targeting changes on {name}."
    if metric == "frequency" and cand.today_value > cand.mean:
        return f"Frequency climbing on {name} — check audience size and rotation cadence."
    if metric == "cpl":
        word = "rising" if cand.today_value > cand.mean else "improving"
        return f"CPL {word} on {name} — check spend allocation and lead quality signals."
    if metric == "ctr_search":
        word = "soft" if cand.today_value < cand.mean else "spiking"
        return f"Search CTR {word} on {name} — check ad relevance and keyword match types."
    return f"Investigate {cand.spec.label} on {name}."


def _severity_from_band(band: str) -> str:
    if band == "action":
        return "critical"
    if band == "review":
        return "warning"
    return "info"


def _json_dumps(value: Any) -> str:
    """Stable JSON encoding for the JSONB column. We encode here (not via
    Pydantic) so the worker has zero dependency on the API layer's models."""
    import json
    return json.dumps(value, separators=(",", ":"), sort_keys=True, default=str)
