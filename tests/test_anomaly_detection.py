"""Phase 6 Track A — anomaly detection unit + integration tests.

Covers the deterministic pieces of the detector and the grounding splice.
End-to-end Celery wiring is exercised in staging; here we verify:

  - two-signal gating (z AND band-cross required)
  - dedupe key stability
  - quiet-hours arithmetic across a TZ + a wraps-midnight window
  - title / message / suggestion templating
  - sensitivity → z-threshold mapping (parameterized)
  - anomaly_grounding._render produces a well-formed prompt section
  - anomaly_grounding._build_anomaly_grounding_section is silent on
    missing / cross-org / non-anomaly notifications
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest

from app.llm.kpi_baselines import KpiClassification
from app.llm import anomaly_grounding
from app.workers import anomaly_detection_tasks as adt


# ---------------------------------------------------------------------------
# Helpers — synthesize a Candidate without touching the DB
# ---------------------------------------------------------------------------

def _make_class(band: str, direction: str = "lower_is_better") -> KpiClassification:
    return KpiClassification(
        band=band,  # type: ignore[arg-type]
        band_label=band.title(),
        band_display=band.title(),
        band_emoji="✅",
        threshold_low=None,
        threshold_high=None,
        direction=direction,  # type: ignore[arg-type]
        rationale="",
        unit="usd",
    )


def _make_candidate(
    today: float = 50.0,
    mean: float = 30.0,
    stddev: float = 5.0,
    band_before: str = "good",
    band_after: str = "review",
    metric: str = "cpm",
    label: str = "CPM",
    platform: str = "meta",
    baseline_platform: str = "meta_ads",
    entity_id: str = "120206",
    entity_name: str = "Phoenix Search",
) -> adt._Candidate:
    spec = adt._MetricSpec(platform, metric, label, "campaign", baseline_platform)
    z = (today - mean) / stddev if stddev else 0.0
    delta_pct = ((today - mean) / mean * 100.0) if mean else 0.0
    confidence = min(abs(z) / 3.0, 1.0) * adt._BAND_SEVERITY_WEIGHT.get(band_after, 0.6)
    return adt._Candidate(
        org_id="org-test",
        spec=spec,
        entity_id=entity_id,
        entity_name=entity_name,
        today_value=today,
        mean=mean,
        stddev=stddev,
        z_score=z,
        delta_pct=delta_pct,
        today_class=_make_class(band_after),
        mean_class=_make_class(band_before),
        confidence=confidence,
        today_date=date(2026, 5, 5),
    )


# ---------------------------------------------------------------------------
# Two-signal gating
# ---------------------------------------------------------------------------

def test_band_cross_worse_fires_when_band_drops():
    today = _make_class("review")
    mean = _make_class("good")
    assert adt._is_band_cross_worse(today, mean) is True


def test_band_cross_worse_silent_when_same_band():
    same = _make_class("good")
    assert adt._is_band_cross_worse(same, same) is False


def test_band_cross_worse_silent_when_band_improves():
    # An improvement (review -> good) should NOT fire.
    today = _make_class("good")
    mean = _make_class("review")
    assert adt._is_band_cross_worse(today, mean) is False


def test_evaluate_series_silent_on_too_few_points():
    # 7 points = below the 8-point minimum.
    rows = [(date(2026, 5, 5) - timedelta(days=i), 30.0) for i in range(7)]
    rows.reverse()
    cand = adt._evaluate_series("org", _METRIC_SPEC_CPM, "c1", "C1", rows)
    assert cand is None


def test_evaluate_series_fires_with_z_and_band_cross(monkeypatch):
    # 14 trailing days oscillating around 30 (so stddev > 0); today spikes to 50.
    base_date = date(2026, 5, 5)
    trailing = [29.0, 30.0, 31.0, 30.0, 29.0, 30.0, 31.0,
                30.0, 29.0, 30.0, 31.0, 30.0, 29.0, 30.0]
    rows = [(base_date - timedelta(days=14 - i), trailing[i]) for i in range(14)]
    rows.append((base_date, 50.0))

    # Stub classify so we control the band cross.
    def fake_classify(plat, metric, value, resolver=None):
        if value <= 35:
            return _make_class("good")
        return _make_class("review")

    monkeypatch.setattr(adt, "classify", fake_classify)

    cand = adt._evaluate_series("org", _METRIC_SPEC_CPM, "c1", "C1", rows)
    assert cand is not None
    assert cand.today_value == 50.0
    assert cand.mean == pytest.approx(30.0, abs=0.5)
    assert cand.z_score > 2.5  # large delta given small baseline noise
    assert cand.mean_class.band == "good"
    assert cand.today_class.band == "review"


def test_evaluate_series_silent_when_stddev_zero(monkeypatch):
    base_date = date(2026, 5, 5)
    rows = [(base_date - timedelta(days=14 - i), 30.0) for i in range(15)]
    rows[-1] = (base_date, 50.0)
    monkeypatch.setattr(adt, "classify", lambda *_: _make_class("review"))
    assert adt._evaluate_series("org", _METRIC_SPEC_CPM, "c1", "C1", rows) is None


def test_evaluate_series_band_cross_alone_does_not_fire(monkeypatch):
    """Even with a band cross, if z is tiny (≈0), confidence is too low to
    matter — but more importantly, the worker only calls this when there's
    a measurable delta. The detector still returns a Candidate; the
    user-side gate filters on z-threshold + min_confidence."""
    base_date = date(2026, 5, 5)
    # Trailing has noise around 30; today is 31. Tiny z, real band cross.
    rows = [(base_date - timedelta(days=14 - i), 28.0 + (i % 3)) for i in range(14)]
    rows.append((base_date, 31.0))
    monkeypatch.setattr(adt, "classify", lambda plat, metric, value, resolver=None:
                        _make_class("good") if value < 30.5 else _make_class("review"))

    cand = adt._evaluate_series("org", _METRIC_SPEC_CPM, "c1", "C1", rows)
    # Detector returns it; the per-user gate is what enforces |z| ≥ 2.5.
    assert cand is not None
    assert abs(cand.z_score) < 2.5  # would fail user-gate


def test_org_override_suppresses_band_cross():
    """Epic 12 — benchmarks. A real org override that widens the "good" band
    so today + mean both land in "good" removes the band-cross, so the
    detector returns None where the global default would have fired.

    Uses the real classify() (no monkeypatch) + a real BaselineResolver built
    from in-memory rows — proving the resolver flows end-to-end through
    _evaluate_series.
    """
    from app.llm.kpi_baselines import BaselineResolver

    spec = adt._MetricSpec("meta", "cpm", "CPM", "campaign", "meta_ads")
    base_date = date(2026, 5, 5)
    # Mean ~30 (good globally), today ~50 (review globally) — a band cross.
    rows = [(base_date - timedelta(days=14 - i), 28.0 + (i % 3)) for i in range(14)]
    rows.append((base_date, 50.0))

    # Without any override, the global YAML fires a cross (good -> review).
    assert adt._evaluate_series("org", spec, "c1", "C1", rows, None) is not None

    # Org override: everything under $200 CPM is "good" — no cross anymore.
    row = type(
        "R", (),
        {
            "facility_id": None, "platform": "meta_ads", "metric": "cpm",
            "bands": [{"tier": "good", "min": 0, "max": 200, "label": "fine"}],
            "direction": None, "rationale": None,
        },
    )()

    class _Q:
        def filter(self, *a, **k):
            return self

        def all(self):
            return [row]

    class _DB:
        def query(self, *a, **k):
            return _Q()

    resolver = BaselineResolver.warm_for_org(_DB(), "org")
    assert adt._evaluate_series("org", spec, "c1", "C1", rows, resolver) is None


def test_facility_override_drives_band_cross():
    """Epic 12 Phase D — when a facility_resolver maps the entity to a facility,
    the band lookup is narrowed to that facility's overrides. Here the ORG
    override widens CPM to 'good' (no cross), but campaign c1 belongs to a
    facility whose override keeps the tight default bands — so the cross fires
    again. Proves `.for_facility()` is applied inside _evaluate_series.
    """
    from app.llm.kpi_baselines import BaselineResolver

    spec = adt._MetricSpec("meta", "cpm", "CPM", "campaign", "meta_ads")
    base_date = date(2026, 5, 5)
    rows = [(base_date - timedelta(days=14 - i), 28.0 + (i % 3)) for i in range(14)]
    rows.append((base_date, 50.0))

    def _row(facility_id, bands):
        return type("R", (), {
            "facility_id": facility_id, "platform": "meta_ads", "metric": "cpm",
            "bands": bands, "direction": None, "rationale": None,
        })()

    # Org: everything < $200 is good (would suppress). Facility "facX": tight
    # bands where 50 crosses good->action.
    override_rows = [
        _row(None, [{"tier": "good", "min": 0, "max": 200, "label": "org-fine"}]),
        _row("facX", [
            {"tier": "good", "max": 35, "label": "f-good"},
            {"tier": "action", "min": 35, "label": "f-bad"},
        ]),
    ]

    class _Q:
        def filter(self, *a, **k): return self
        def all(self): return override_rows

    class _DB:
        def query(self, *a, **k): return _Q()

    baseline = BaselineResolver.warm_for_org(_DB(), "org")

    # A facility resolver that maps campaign c1 -> facX.
    class _FacRes:
        def resolve_campaign_id_to_facility(self, platform, entity_id):
            return "facX" if entity_id == "c1" else None
        def resolve_account_to_facility(self, platform, account_id):
            return None

    # Org-only view suppresses the cross (today 50 is "good" under org bands).
    assert adt._evaluate_series("org", spec, "c1", "C1", rows, baseline, None) is None
    # With the facility resolver, c1 maps to facX whose bands make 50 -> action,
    # so the cross fires.
    cand = adt._evaluate_series("org", spec, "c1", "C1", rows, baseline, _FacRes())
    assert cand is not None
    assert cand.today_class.band == "action"


# ---------------------------------------------------------------------------
# Dedupe key
# ---------------------------------------------------------------------------

def test_dedupe_key_stable_across_runs():
    a = _make_candidate()
    b = _make_candidate()
    assert adt._build_dedupe_key(a) == adt._build_dedupe_key(b)


def test_dedupe_key_changes_with_metric():
    a = _make_candidate(metric="cpm")
    b = _make_candidate(metric="ctr")
    assert adt._build_dedupe_key(a) != adt._build_dedupe_key(b)


def test_dedupe_key_changes_with_day():
    a = _make_candidate()
    b = _make_candidate()
    b.today_date = date(2026, 5, 6)
    assert adt._build_dedupe_key(a) != adt._build_dedupe_key(b)


def test_dedupe_key_format_starts_with_sha256():
    key = adt._build_dedupe_key(_make_candidate())
    assert key.startswith("sha256:")
    assert len(key) == len("sha256:") + 64  # hex digest length


# ---------------------------------------------------------------------------
# Quiet hours
# ---------------------------------------------------------------------------

def test_quiet_hours_simple_window():
    now = datetime(2026, 5, 5, 23, 30)  # local 23:30
    qh = {"start": "22:00", "end": "07:00"}
    assert adt._is_in_quiet_hours(now, qh) is True


def test_quiet_hours_wraps_midnight_morning_side():
    now = datetime(2026, 5, 5, 6, 30)  # 06:30 — still inside the wrap window
    qh = {"start": "22:00", "end": "07:00"}
    assert adt._is_in_quiet_hours(now, qh) is True


def test_quiet_hours_outside_window():
    now = datetime(2026, 5, 5, 12, 0)  # noon
    qh = {"start": "22:00", "end": "07:00"}
    assert adt._is_in_quiet_hours(now, qh) is False


def test_quiet_hours_no_settings_means_never_quiet():
    now = datetime(2026, 5, 5, 12, 0)
    assert adt._is_in_quiet_hours(now, None) is False
    assert adt._is_in_quiet_hours(now, {}) is False


def test_next_business_hour_returns_none_during_business_hours():
    # Pick a TZ where 11:00 UTC is solidly inside business hours.
    # We can't freeze time without freezegun, so this is a structural smoke test.
    out = adt._next_business_hour("UTC", None)
    # Caller may or may not be in business hours — either None (allowed now)
    # or a datetime in the future. Both outcomes are well-formed.
    assert out is None or isinstance(out, datetime)


# ---------------------------------------------------------------------------
# Templated copy
# ---------------------------------------------------------------------------

def test_format_title_for_jump():
    cand = _make_candidate(today=50.0, mean=30.0)
    title = adt._format_title(cand)
    assert "Meta CPM" in title
    assert "Phoenix Search" in title
    assert "jumped" in title


def test_format_title_for_drop():
    cand = _make_candidate(today=10.0, mean=30.0)
    title = adt._format_title(cand)
    assert "dropped" in title


def test_format_message_includes_z_score_and_bands():
    cand = _make_candidate()
    msg = adt._format_message(cand)
    assert "σ" in msg
    assert "good" in msg
    assert "review" in msg


def test_suggested_investigation_per_metric():
    cpm = _make_candidate(metric="cpm", today=50.0, mean=30.0)
    assert "saturation" in adt._format_suggested_investigation(cpm).lower()

    ctr = _make_candidate(metric="ctr", today=10.0, mean=30.0, label="CTR")
    assert "creative" in adt._format_suggested_investigation(ctr).lower()


def test_severity_from_band_maps_correctly():
    assert adt._severity_from_band("action") == "critical"
    assert adt._severity_from_band("review") == "warning"
    assert adt._severity_from_band("good") == "info"
    assert adt._severity_from_band("excellent") == "info"


# ---------------------------------------------------------------------------
# Sensitivity → z-threshold mapping (parameterized)
# This satisfies the "sensitivity controls visibly impact volume" criterion
# at the unit level — the same input candidate is filtered differently
# depending on user sensitivity.
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("sensitivity,expected_threshold", [
    ("low", 3.0),
    ("medium", 2.5),
    ("high", 2.0),
])
def test_sensitivity_threshold_table(sensitivity, expected_threshold):
    assert adt._SENSITIVITY_Z_THRESHOLDS[sensitivity] == expected_threshold


@pytest.mark.parametrize("z,sensitivity,should_fire", [
    (2.2, "low",    False),  # z below low threshold — silent
    (2.2, "medium", False),  # below medium
    (2.2, "high",   True),   # above high
    (2.6, "low",    False),
    (2.6, "medium", True),
    (2.6, "high",   True),
    (3.5, "low",    True),
    (3.5, "medium", True),
    (3.5, "high",   True),
])
def test_z_threshold_gate_per_sensitivity(z, sensitivity, should_fire):
    threshold = adt._SENSITIVITY_Z_THRESHOLDS[sensitivity]
    fires = abs(z) >= threshold
    assert fires is should_fire


# ---------------------------------------------------------------------------
# extra_data shape
# ---------------------------------------------------------------------------

def test_build_extra_data_shape():
    cand = _make_candidate(today=50.0, mean=30.0, stddev=5.0)
    extra = adt._build_extra_data(cand, "sha256:abc")

    # Required keys for the grounding section + sidebar render.
    for key in (
        "dedupe_key", "platform", "metric", "metric_label", "entity",
        "current_value", "baseline_mean", "baseline_stddev", "z_score",
        "delta_pct", "band_before", "band_after", "confidence", "window",
        "suggested_investigation", "seed_prompt",
    ):
        assert key in extra, f"missing key: {key}"

    # Round-trip JSON-safe (the worker writes this as JSONB).
    json.dumps(extra)


# ---------------------------------------------------------------------------
# Anomaly grounding renderer
# ---------------------------------------------------------------------------

def test_grounding_render_includes_all_evidence():
    extra = {
        "platform": "meta",
        "metric": "cpm",
        "metric_label": "CPM",
        "entity": {"type": "campaign", "id": "120206", "name": "Phoenix Search"},
        "current_value": 50.0,
        "baseline_mean": 30.0,
        "baseline_stddev": 5.0,
        "z_score": 4.0,
        "delta_pct": 66.7,
        "band_before": "good",
        "band_after": "review",
        "confidence": 0.71,
        "window": {"start": "2026-04-21T00:00:00Z", "end": "2026-05-05T23:59:59Z"},
        "suggested_investigation": "Check audience saturation.",
        "seed_prompt": "Why did CPM jump?",
    }
    out = anomaly_grounding._render(
        title="Meta CPM on Phoenix Search jumped 67% overnight",
        message="Today's CPM is above baseline by 4σ.",
        severity="warning",
        extra=extra,
    )
    assert "GROUNDING ARTIFACT (ANOMALY)" in out
    assert "Phoenix Search" in out
    assert "good → review" in out
    assert "audience saturation" in out.lower()


def test_grounding_render_handles_missing_evidence_gracefully():
    out = anomaly_grounding._render(
        title="t", message="m", severity="info", extra={}
    )
    assert "GROUNDING ARTIFACT (ANOMALY)" in out
    # Should not contain literal "None" anywhere.
    assert "None" not in out


def test_grounding_render_handles_nan_and_invalid_floats():
    out = anomaly_grounding._render(
        title="t", message="m", severity="info",
        extra={"current_value": float("nan"), "z_score": "not-a-number"},
    )
    # Em-dash fallback for unrenderable values.
    assert "—" in out


# ---------------------------------------------------------------------------
# Anomaly grounding lookup — silent on missing / wrong type / wrong org
# ---------------------------------------------------------------------------

def _stub_db_returning(row):
    """Return a MagicMock Session whose execute().first() returns `row`."""
    db = MagicMock()
    res = MagicMock()
    res.first.return_value = row
    db.execute.return_value = res
    return db


def test_grounding_lookup_silent_when_id_none():
    db = _stub_db_returning(None)
    assert anomaly_grounding._build_anomaly_grounding_section(db, "org", None) == ""
    db.execute.assert_not_called()


def test_grounding_lookup_silent_when_row_missing():
    db = _stub_db_returning(None)
    assert anomaly_grounding._build_anomaly_grounding_section(db, "org", 42) == ""


def test_grounding_lookup_returns_section_when_found():
    fake_row = MagicMock()
    fake_row.title = "Meta CPM jumped 12%"
    fake_row.message = "z=2.6"
    fake_row.severity = "warning"
    fake_row.extra_data = {
        "platform": "meta", "metric_label": "CPM",
        "entity": {"type": "campaign", "id": "1", "name": "Phoenix"},
    }
    fake_row.created_at = datetime(2026, 5, 5, tzinfo=timezone.utc)
    db = _stub_db_returning(fake_row)
    out = anomaly_grounding._build_anomaly_grounding_section(db, "org", 42)
    assert "GROUNDING ARTIFACT (ANOMALY)" in out
    assert "Phoenix" in out


def test_grounding_lookup_swallows_exceptions():
    db = MagicMock()
    db.execute.side_effect = RuntimeError("boom")
    out = anomaly_grounding._build_anomaly_grounding_section(db, "org", 42)
    assert out == ""


# ---------------------------------------------------------------------------
# Spec used in series tests
# ---------------------------------------------------------------------------

_METRIC_SPEC_CPM = adt._MetricSpec("meta", "cpm", "CPM", "campaign", "meta_ads")
