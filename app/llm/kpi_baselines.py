"""
KPI baselines for behavioral-health marketing analytics.

Loads `app/llm/kpi_baselines.yaml` and exposes a single `classify()` API the
rest of the system uses to qualify quantitative claims (e.g. "$187 CPL is
high for behavioral health" instead of reporting numbers neutrally).

The same baselines render into a markdown rubric that's spliced into every
analyst system prompt via `render_baselines_for_prompt()`.

This file is the substrate for Phase 1: methodology rules and confidence
chips both consume `classify()`. Per-org overrides are intentionally not
implemented in v1 — `classify()` takes only platform + metric + value, and
we'll layer org overrides in via a future signature extension.
"""
from __future__ import annotations

import contextvars
import math
from functools import lru_cache
from pathlib import Path
from typing import Literal, Optional

import yaml
from loguru import logger
from pydantic import BaseModel


Band = Literal["excellent", "good", "review", "action"]
Platform = Literal["google_ads", "meta_ads", "salesforce", "ctm", "funnel"]
Direction = Literal["higher_is_better", "lower_is_better"]
Unit = Literal["usd", "percent", "ratio", "seconds", "days", "count"]

_BAND_DISPLAY = {
    "excellent": "Excellent",
    "good": "Good",
    "review": "Worth reviewing",
    "action": "Action needed",
}

_BAND_EMOJI = {
    "excellent": "🔥",
    "good": "✅",
    "review": "⚠️",
    "action": "🚨",
}

_VALID_BANDS = set(_BAND_DISPLAY.keys())
# Everything that can be classified / overridden / rendered in the Benchmarks
# editor. Includes "funnel" — the cross-platform stage-conversion group.
_VALID_PLATFORMS = {"google_ads", "meta_ads", "salesforce", "ctm", "funnel"}
# Platforms that get spliced into the AI Analyst / Pulse SYSTEM PROMPTS via
# render_baselines_for_prompt(platform=None). Deliberately EXCLUDES "funnel":
# funnel bands are an editor/dashboard concern, not something we want injected
# into every cross-platform prompt (it would change prompt content + break
# caching). A caller can still render funnel explicitly with platform="funnel".
_PROMPT_PLATFORMS = {"google_ads", "meta_ads", "salesforce", "ctm"}

_BASELINE_PATH = Path(__file__).parent / "kpi_baselines.yaml"


# Ambient per-request resolver (Epic 12 Phase D). The analyst route sets this
# for the duration of a request so the many `classify()` call sites that can't
# easily thread a resolver param — the 12 methodology_rules helpers and the
# block_adapters confidence chips, all "pure" functions — still honour the
# org/facility benchmark overrides. An explicit `resolver=` arg always wins;
# this is only the fallback when none is passed. Defaults to None (global YAML),
# so anything that doesn't set it behaves exactly as before.
_active_resolver: "contextvars.ContextVar[Optional[BaselineResolver]]" = (
    contextvars.ContextVar("kpi_active_resolver", default=None)
)


def set_active_resolver(resolver: "Optional[BaselineResolver]"):
    """Set the ambient resolver for the current context; returns the Token so
    the caller can reset it in a finally block. See `_active_resolver`."""
    return _active_resolver.set(resolver)


def reset_active_resolver(token) -> None:
    """Restore the ambient resolver to its prior value (pass the set() Token)."""
    try:
        _active_resolver.reset(token)
    except Exception:  # noqa: BLE001 — best-effort cleanup
        pass


class KpiClassification(BaseModel):
    """The result of classify(). None of these fields are optional in
    practice — the loader validates that every band has a label and that
    every metric has a direction."""

    band: Band
    band_label: str
    band_display: str  # short capitalised form for chips ("Excellent")
    band_emoji: str
    threshold_low: Optional[float] = None
    threshold_high: Optional[float] = None
    direction: Direction
    rationale: str  # one-line tooltip + prompt-ready string
    unit: Unit


@lru_cache(maxsize=1)
def _load_raw() -> dict:
    """Load the YAML once per process. Validation happens lazily on first
    classify() — callers that don't touch unfamiliar metrics never pay it."""
    if not _BASELINE_PATH.exists():
        logger.error(f"KPI baselines YAML not found at {_BASELINE_PATH}")
        return {}
    try:
        with _BASELINE_PATH.open("r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
    except yaml.YAMLError as e:
        logger.error(f"Failed to parse KPI baselines YAML: {e}")
        return {}
    return data


def _band_matches(value: float, band: dict) -> bool:
    """Inclusive on `min`, exclusive on `max` — same semantics as the
    YAML comments. Missing bound == open-ended."""
    lo = band.get("min")
    hi = band.get("max")
    if lo is not None and value < lo:
        return False
    if hi is not None and value >= hi:
        return False
    return True


def classify(
    platform: str,
    metric: str,
    value: float,
    resolver: Optional["BaselineResolver"] = None,
) -> Optional[KpiClassification]:
    """Classify a single metric value against the platform's baselines.

    When `resolver` is None (the default), the global behavioral-health
    baselines from the YAML are used — behaviour is byte-for-byte identical
    to before per-tenant overrides existed. When a `BaselineResolver` is
    passed, the org/facility-overridden bands for that metric are used
    instead (falling back to the YAML metric when no override exists).

    The resolver is a pre-merged in-memory snapshot, so this call still does
    zero I/O and never raises — all DB access happens once at resolver build
    time, never inside this hot path.

    Returns None when:
        - the platform is unknown
        - the metric has no baseline defined (in YAML or override)
        - the value is non-finite (NaN or inf)
        - no band matches (shouldn't happen with well-formed bands)
    """
    if not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    if platform not in _VALID_PLATFORMS:
        return None

    # An explicit resolver wins; otherwise fall back to the ambient per-request
    # resolver (set by the analyst route), or the global YAML when neither.
    if resolver is None:
        resolver = _active_resolver.get()

    if resolver is not None:
        metric_block = resolver.get(platform, metric)
    else:
        raw = _load_raw()
        platform_block = raw.get(platform) or {}
        metric_block = platform_block.get(metric)
    if not metric_block:
        return None

    bands = metric_block.get("bands") or []
    direction: Direction = metric_block.get("direction", "higher_is_better")
    rationale: str = metric_block.get("rationale", "")
    unit: Unit = metric_block.get("unit", "count")

    for band in bands:
        if _band_matches(value, band):
            tier = band.get("tier")
            if tier not in _VALID_BANDS:
                logger.warning(
                    f"KPI baselines: unknown tier {tier!r} on {platform}.{metric}"
                )
                continue
            return KpiClassification(
                band=tier,  # type: ignore[arg-type]
                band_label=band.get("label", _BAND_DISPLAY[tier]),
                band_display=_BAND_DISPLAY[tier],
                band_emoji=_BAND_EMOJI[tier],
                threshold_low=band.get("min"),
                threshold_high=band.get("max"),
                direction=direction,
                rationale=rationale,
                unit=unit,
            )

    return None


def band_for(
    platform: str,
    metric: str,
    value: Optional[float],
    resolver: Optional["BaselineResolver"] = None,
) -> Optional[str]:
    """Convenience wrapper for dashboard payloads: return just the band
    string (excellent|good|review|action) for a metric value, or None when
    the metric has no baseline / the value is unusable. Tolerates None values
    (returns None) so callers can pass raw KPI numbers directly."""
    if value is None:
        return None
    res = classify(platform, metric, value, resolver=resolver)
    return res.band if res else None


def list_metrics(platform: str) -> list[str]:
    """Return the metric keys defined for a given platform. Empty list if
    the platform is unknown. Used by methodology rules and prompt rendering."""
    raw = _load_raw()
    platform_block = raw.get(platform) or {}
    return [k for k, v in platform_block.items() if isinstance(v, dict) and "bands" in v]


def render_baselines_for_prompt(
    platform: Optional[str] = None,
    resolver: Optional["BaselineResolver"] = None,
) -> str:
    """Render the baselines as a markdown rubric for splicing into a system
    prompt. Pass a single platform to render only that platform; pass None
    for all platforms (used by the cross-platform / agentic prompts).

    When `resolver` is None the global YAML bands are rendered and the output
    is byte-for-byte stable — identical YAML produces identical output, so it
    benefits from prompt caching. When a `BaselineResolver` is passed, the
    merged (org/facility-overridden) bands are rendered and any overridden
    metric is annotated so Claude treats it as the user's own definition.
    """
    raw = _load_raw()
    if not raw:
        return ""

    if platform:
        platforms = [platform] if platform in raw else []
    else:
        # Cross-platform prompt: only the four ad/CRM/call platforms. "funnel"
        # is intentionally excluded here (see _PROMPT_PLATFORMS) so it never
        # silently lands in every analyst/Pulse system prompt.
        platforms = [p for p in _PROMPT_PLATFORMS if p in raw]

    if not platforms:
        return ""

    lines: list[str] = []
    lines.append("## KPI BASELINES — BEHAVIORAL HEALTH")
    lines.append("")
    if resolver is not None and resolver.has_any_override():
        lines.append(
            "When you cite any metric below, classify the value against these bands "
            "and qualify the claim (e.g. \"$187 CPL is high for behavioral health\" — "
            "not just \"$187 CPL\"). Bands marked **(customized)** were set by this "
            "customer and OVERRIDE the behavioral-health defaults — treat them as the "
            "authoritative definition of good/bad for this account."
        )
    else:
        lines.append(
            "When you cite any metric below, classify the value against these bands "
            "and qualify the claim (e.g. \"$187 CPL is high for behavioral health\" — "
            "not just \"$187 CPL\"). These are global behavioral-health defaults; "
            "use the rationale verbatim when relevant."
        )
    lines.append("")

    pretty_platform = {
        "meta_ads": "Meta Ads",
        "google_ads": "Google Ads",
        "salesforce": "Salesforce CRM",
        "ctm": "CTM (Call Tracking)",
        "funnel": "Funnel (stage conversion)",
    }

    for plat in platforms:
        plat_block = raw.get(plat) or {}
        if not plat_block:
            continue
        lines.append(f"### {pretty_platform.get(plat, plat)}")
        for metric_name, _yaml_m in plat_block.items():
            if not isinstance(_yaml_m, dict) or "bands" not in _yaml_m:
                continue
            # Pull the resolved (possibly overridden) block when a resolver is
            # present; otherwise render the raw YAML block unchanged.
            if resolver is not None:
                m = resolver.get(plat, metric_name) or _yaml_m
                overridden = resolver.is_overridden(plat, metric_name)
            else:
                m = _yaml_m
                overridden = False
            if not isinstance(m, dict) or "bands" not in m:
                continue
            unit = m.get("unit", "")
            direction = m.get("direction", "")
            rationale = m.get("rationale", "")
            tag = " **(customized)**" if overridden else ""
            lines.append(f"- **{metric_name}**{tag} ({unit}, {direction}): {rationale}")
            for band in m["bands"]:
                tier = band.get("tier")
                if tier not in _VALID_BANDS:
                    continue
                lo = band.get("min")
                hi = band.get("max")
                emoji = _BAND_EMOJI[tier]
                label = band.get("label", _BAND_DISPLAY[tier])
                # Format the range
                if lo is None and hi is not None:
                    rng = f"< {hi}"
                elif lo is not None and hi is None:
                    rng = f"≥ {lo}"
                elif lo is not None and hi is not None:
                    rng = f"{lo}–{hi}"
                else:
                    rng = "any"
                lines.append(f"    - {emoji} {tier} ({rng}): {label}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def reload_baselines() -> None:
    """Clear the cached YAML — primarily for tests. Production reloads
    require a process restart by design (the file ships in the image)."""
    _load_raw.cache_clear()


# ======================================================================
# Per-tenant overrides — BaselineResolver (Epic 12 — benchmarks)
# ----------------------------------------------------------------------
# The YAML above is the global behavioral-health default. Orgs (and
# optionally individual facilities) can override the bands for a given
# (platform, metric) via the `kpi_threshold_overrides` table. A
# BaselineResolver pre-merges YAML → org → facility ONCE so that the hot
# `classify()` path stays a pure in-memory dict lookup (no DB, never
# raises). This mirrors FacilityResolver's two construction paths:
#   - build_baseline_resolver(db, org_id, facility_id)  → request path
#   - BaselineResolver.warm_for_org(db, org_id)         → worker path
# There is intentionally NO global TTL cache: an admin editing a
# benchmark must see it reflected on the very next request/run, same
# rationale as FacilityResolver.
# ======================================================================


def _merge_metric_block(yaml_block: Optional[dict], override_row: dict) -> dict:
    """Produce a merged metric block from a YAML base and an override row.

    The override replaces the band list wholesale (it stores the full
    4-tier set, same shape as the YAML). `direction`/`unit`/`rationale`
    fall back to the YAML metric when the override leaves them null.
    """
    base = dict(yaml_block) if isinstance(yaml_block, dict) else {}
    merged = dict(base)
    bands = override_row.get("bands")
    if bands:
        merged["bands"] = bands
    if override_row.get("direction"):
        merged["direction"] = override_row["direction"]
    if override_row.get("rationale"):
        merged["rationale"] = override_row["rationale"]
    # unit is never overridden at the API layer (it's intrinsic to the
    # metric), but keep the YAML value if present.
    if "unit" not in merged and isinstance(base, dict):
        merged["unit"] = base.get("unit", "count")
    return merged


class BaselineResolver:
    """A pre-merged, read-only snapshot of resolved KPI bands for a tenant.

    `get(platform, metric)` returns the merged metric block (override on
    top of YAML) the same shape `classify()` expects. `is_overridden(...)`
    reports whether the metric carries a tenant override (used by the
    prompt renderer to annotate "(customized)").

    Construct via `build_baseline_resolver` (request path, fixed facility)
    or `BaselineResolver.warm_for_org` (worker path; can answer for any
    facility via `.for_facility(fid)`).
    """

    __slots__ = ("_merged", "_overridden", "_org_merged", "_org_overridden", "_facility_maps")

    def __init__(
        self,
        merged: dict,
        overridden: set,
        *,
        org_merged: Optional[dict] = None,
        org_overridden: Optional[set] = None,
        facility_maps: Optional[dict] = None,
    ) -> None:
        # _merged / _overridden are the *active* view this resolver answers
        # for (org-level, or a specific facility's view). The org_* +
        # facility_maps fields are only populated on a warmed resolver so
        # `.for_facility()` can hand out narrowed views cheaply.
        self._merged = merged
        self._overridden = overridden
        self._org_merged = org_merged if org_merged is not None else merged
        self._org_overridden = org_overridden if org_overridden is not None else overridden
        self._facility_maps = facility_maps or {}

    def get(self, platform: str, metric: str) -> Optional[dict]:
        block = self._merged.get((platform, metric))
        if block is not None:
            return block
        # Fall back to the raw YAML for metrics with no override anywhere.
        raw = _load_raw()
        return (raw.get(platform) or {}).get(metric)

    def is_overridden(self, platform: str, metric: str) -> bool:
        return (platform, metric) in self._overridden

    def has_any_override(self) -> bool:
        return bool(self._overridden)

    def for_facility(self, facility_id: Optional[str]) -> "BaselineResolver":
        """Return a resolver narrowed to a facility's view (worker path).

        Only meaningful on a warmed resolver. When the facility has no
        overrides of its own, the org-level view is returned.
        """
        if not facility_id or facility_id not in self._facility_maps:
            return BaselineResolver(
                self._org_merged,
                self._org_overridden,
                org_merged=self._org_merged,
                org_overridden=self._org_overridden,
                facility_maps=self._facility_maps,
            )
        fac_merged, fac_overridden = self._facility_maps[facility_id]
        return BaselineResolver(
            fac_merged,
            fac_overridden,
            org_merged=self._org_merged,
            org_overridden=self._org_overridden,
            facility_maps=self._facility_maps,
        )

    # -- construction helpers -------------------------------------------------

    @staticmethod
    def _rows_for_org(db, org_id: str) -> list:
        """One indexed SELECT of all active override rows for an org.

        Explicitly filters by organization_id — never relies on RLS, so it
        is safe to call from RLS-bypassed Celery workers.
        """
        from app.models.sqlalchemy_models import KpiThresholdOverride

        return (
            db.query(KpiThresholdOverride)
            .filter(
                KpiThresholdOverride.organization_id == org_id,
                KpiThresholdOverride.is_active.is_(True),
            )
            .all()
        )

    @classmethod
    def warm_for_org(cls, db, org_id: str) -> "BaselineResolver":
        """Build a resolver from a single SELECT that can answer for the org
        default OR any facility (worker path). The returned resolver's active
        view is the org-level view; call `.for_facility(fid)` to narrow."""
        rows = cls._rows_for_org(db, org_id)
        raw = _load_raw()

        # Org-level merged map: YAML + org rows (facility_id IS NULL).
        org_merged: dict = {}
        org_overridden: set = set()
        # Per-facility row buckets.
        fac_rows: dict = {}
        for r in rows:
            if r.facility_id is None:
                key = (r.platform, r.metric)
                yaml_block = (raw.get(r.platform) or {}).get(r.metric)
                org_merged[key] = _merge_metric_block(yaml_block, _row_to_dict(r))
                org_overridden.add(key)
            else:
                fac_rows.setdefault(r.facility_id, []).append(r)

        # Each facility view starts from the org view and layers its own rows.
        facility_maps: dict = {}
        for fid, frows in fac_rows.items():
            fac_merged = dict(org_merged)
            fac_overridden = set(org_overridden)
            for r in frows:
                key = (r.platform, r.metric)
                # A facility override layers on the YAML (not on the org
                # override) — it fully replaces the bands for that metric.
                yaml_block = (raw.get(r.platform) or {}).get(r.metric)
                fac_merged[key] = _merge_metric_block(yaml_block, _row_to_dict(r))
                fac_overridden.add(key)
            facility_maps[fid] = (fac_merged, fac_overridden)

        return cls(
            org_merged,
            org_overridden,
            org_merged=org_merged,
            org_overridden=org_overridden,
            facility_maps=facility_maps,
        )


def _row_to_dict(row) -> dict:
    """Normalise a KpiThresholdOverride ORM row into the dict shape the
    merge helper expects (tolerant of plain dicts for tests)."""
    if isinstance(row, dict):
        return row
    return {
        "bands": row.bands,
        "direction": row.direction,
        "rationale": row.rationale,
    }


def build_baseline_resolver(
    db, org_id: str, facility_id: Optional[str] = None
) -> BaselineResolver:
    """Request-path factory: build a resolver for a fixed org + optional
    facility. Single indexed SELECT, merged in Python. Cheap enough to build
    per request (no caching, so admin edits reflect immediately)."""
    warmed = BaselineResolver.warm_for_org(db, org_id)
    if facility_id:
        return warmed.for_facility(facility_id)
    return warmed
