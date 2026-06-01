"""Tests for per-tenant KPI threshold overrides (Epic 12 — benchmarks).

Covers the substrate (Phase A):
  - kpi_threshold_overrides + new Facility columns round-trip under SQLite
  - BaselineResolver merge precedence: facility > org > YAML default
  - classify(..., resolver=...) honours overrides; no-resolver path unchanged
  - render_baselines_for_prompt annotates overridden metrics

The CRUD API + band validator are exercised in test_kpi_thresholds_api.py
once Phase C lands.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from app.llm.kpi_baselines import (
    BaselineResolver,
    band_for,
    build_baseline_resolver,
    classify,
    render_baselines_for_prompt,
)
from app.models.sqlalchemy_models import Facility, KpiThresholdOverride
from tests.conftest import ORG_A_ID


# ---------------------------------------------------------------------------
# SQLite round-trip
# ---------------------------------------------------------------------------
def test_facility_bh_columns_round_trip(db_session, seed_orgs):
    fac = Facility(
        id="fac-rt-1",
        organization_id=ORG_A_ID,
        name="Maple Moon",
        slug="maple-moon",
        bed_count=42,
        level_of_care="residential",
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    db_session.add(fac)
    db_session.commit()
    got = db_session.query(Facility).filter_by(id="fac-rt-1").one()
    assert got.bed_count == 42
    assert got.level_of_care == "residential"


def test_kpi_threshold_override_round_trip(db_session, seed_orgs):
    row = KpiThresholdOverride(
        id=str(uuid.uuid4()),
        organization_id=ORG_A_ID,
        facility_id=None,
        platform="meta_ads",
        metric="cpl",
        bands=[{"tier": "good", "min": 0, "max": 200, "label": "fine"}],
    )
    db_session.add(row)
    db_session.commit()
    got = (
        db_session.query(KpiThresholdOverride)
        .filter_by(organization_id=ORG_A_ID, platform="meta_ads", metric="cpl")
        .one()
    )
    assert got.facility_id is None
    assert got.bands[0]["tier"] == "good"
    assert got.is_active is True


# ---------------------------------------------------------------------------
# Backward compatibility — no resolver behaves exactly as before
# ---------------------------------------------------------------------------
def test_classify_no_resolver_unchanged():
    # >= 75 is the global "action" band for meta CPL.
    assert classify("meta_ads", "cpl", 80.0).band == "action"
    # < 30 is excellent.
    assert classify("meta_ads", "cpl", 25.0).band == "excellent"


def test_render_no_resolver_is_default_text():
    out = render_baselines_for_prompt("meta_ads")
    assert "global behavioral-health defaults" in out
    assert "(customized)" not in out


def test_band_for_helper():
    # Dashboard convenience wrapper — returns just the band string.
    assert band_for("meta_ads", "cpl", 80.0) == "action"
    assert band_for("meta_ads", "cpl", 25.0) == "excellent"
    # None value and unknown metric both return None (never raise).
    assert band_for("meta_ads", "cpl", None) is None
    assert band_for("meta_ads", "made_up", 5.0) is None


def test_band_for_honors_resolver(db_session, seed_orgs):
    _seed_override(
        db_session,
        facility_id=None,
        platform="meta_ads",
        metric="cpl",
        bands=[{"tier": "good", "min": 0, "max": 200, "label": "org-fine"}],
    )
    resolver = build_baseline_resolver(db_session, ORG_A_ID)
    assert band_for("meta_ads", "cpl", 80.0, resolver) == "good"


def test_ambient_resolver_fallback(db_session, seed_orgs):
    """Phase D — classify() with no explicit resolver falls back to the ambient
    one set via set_active_resolver (used by methodology_rules + chips, which
    call classify() with no resolver arg). An explicit arg still wins; reset
    restores global behaviour so it never leaks across requests."""
    from app.llm.kpi_baselines import set_active_resolver, reset_active_resolver

    _seed_override(
        db_session,
        facility_id=None,
        platform="meta_ads",
        metric="cpl",
        bands=[{"tier": "good", "min": 0, "max": 200, "label": "org-fine"}],
    )
    resolver = build_baseline_resolver(db_session, ORG_A_ID)

    # No ambient → global default.
    assert classify("meta_ads", "cpl", 80.0).band == "action"

    token = set_active_resolver(resolver)
    try:
        # No explicit resolver arg → ambient override applies (this is the
        # path methodology_rules + chips take).
        assert classify("meta_ads", "cpl", 80.0).band == "good"
        # band_for() also flows through the ambient resolver.
        assert band_for("meta_ads", "cpl", 80.0) == "good"
    finally:
        reset_active_resolver(token)

    # After reset, back to global.
    assert classify("meta_ads", "cpl", 80.0).band == "action"


# ---------------------------------------------------------------------------
# Resolver merge precedence: facility > org > YAML
# ---------------------------------------------------------------------------
def _seed_override(db, *, facility_id, platform, metric, bands, direction=None):
    db.add(
        KpiThresholdOverride(
            id=str(uuid.uuid4()),
            organization_id=ORG_A_ID,
            facility_id=facility_id,
            platform=platform,
            metric=metric,
            bands=bands,
            direction=direction,
        )
    )
    db.commit()


def test_org_override_changes_band(db_session, seed_orgs):
    # Org redefines meta CPL so anything under $200 is "good".
    _seed_override(
        db_session,
        facility_id=None,
        platform="meta_ads",
        metric="cpl",
        bands=[{"tier": "good", "min": 0, "max": 200, "label": "org-fine"}],
    )
    resolver = build_baseline_resolver(db_session, ORG_A_ID)
    assert resolver.has_any_override()
    assert resolver.is_overridden("meta_ads", "cpl")
    # 80 would be "action" globally, but "good" under the org override.
    assert classify("meta_ads", "cpl", 80.0, resolver=resolver).band == "good"
    # A metric with no override falls back to the YAML default.
    assert classify("meta_ads", "ctr", 1.5, resolver=resolver).band == "good"


def test_facility_override_beats_org(db_session, seed_orgs):
    fac = Facility(
        id="fac-A",
        organization_id=ORG_A_ID,
        name="A",
        slug="a",
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    db_session.add(fac)
    db_session.commit()
    # Org: 80 -> good. Facility A: 80 -> action.
    _seed_override(
        db_session,
        facility_id=None,
        platform="meta_ads",
        metric="cpl",
        bands=[{"tier": "good", "min": 0, "max": 200, "label": "org-fine"}],
    )
    _seed_override(
        db_session,
        facility_id="fac-A",
        platform="meta_ads",
        metric="cpl",
        bands=[{"tier": "action", "min": 0, "max": 1000, "label": "facA-bad"}],
    )
    warm = BaselineResolver.warm_for_org(db_session, ORG_A_ID)
    # Org-level view
    assert classify("meta_ads", "cpl", 80.0, resolver=warm).band == "good"
    # Facility A view — its own override wins
    fac_a = warm.for_facility("fac-A")
    assert classify("meta_ads", "cpl", 80.0, resolver=fac_a).band == "action"
    # A facility with no override of its own inherits the org view
    fac_b = warm.for_facility("fac-B")
    assert classify("meta_ads", "cpl", 80.0, resolver=fac_b).band == "good"


def test_render_annotates_overridden_metric(db_session, seed_orgs):
    _seed_override(
        db_session,
        facility_id=None,
        platform="meta_ads",
        metric="cpl",
        bands=[{"tier": "good", "min": 0, "max": 200, "label": "org-fine"}],
    )
    resolver = build_baseline_resolver(db_session, ORG_A_ID)
    out = render_baselines_for_prompt("meta_ads", resolver=resolver)
    assert "**cpl** **(customized)**" in out
    assert "set by this customer" in out
    # A non-overridden metric is NOT tagged.
    assert "**ctr** **(customized)**" not in out


def test_resolver_no_overrides_renders_default(db_session, seed_orgs):
    # An org with zero override rows produces the default (cacheable) text.
    resolver = build_baseline_resolver(db_session, ORG_A_ID)
    assert not resolver.has_any_override()
    out = render_baselines_for_prompt("meta_ads", resolver=resolver)
    assert "global behavioral-health defaults" in out
    assert "(customized)" not in out
