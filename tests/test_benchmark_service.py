"""Unit tests for benchmark_service.compute_facility_benchmark (Epic 12 Phase 5.1).

The route handler is a thin parser+auth wrapper over this function; testing
the service directly is where the leverage is. We mock the derivation
helpers + the resolver so each test fully controls the metric numbers
each facility returns, then assert the rank/percentile/alert shape that
the route would have returned.

Mirrors the SQLAlchemy-less style of tests/test_facility_derivation.py:
we never run real SQL, just verify the math + the response shape.
"""
from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock, patch

import pytest

from app.services.benchmark_service import (
    SUPPORTED_METRICS,
    _rank_metric,
    _zscore,
    compute_facility_benchmark,
)


# ---------------------------------------------------------------------------
# Pure-math helpers
# ---------------------------------------------------------------------------


class TestRankMetric:
    def test_higher_is_better(self):
        # leads: higher = better
        out = _rank_metric(
            [("a", 100.0), ("b", 50.0), ("c", 75.0)],
            lower_is_better=False,
        )
        assert out["a"]["rank"] == 1
        assert out["a"]["winner"] is True
        assert out["b"]["rank"] == 3
        assert out["c"]["rank"] == 2

    def test_lower_is_better(self):
        # cpl: lower = better
        out = _rank_metric(
            [("a", 200.0), ("b", 100.0), ("c", 150.0)],
            lower_is_better=True,
        )
        assert out["b"]["rank"] == 1
        assert out["b"]["winner"] is True
        assert out["c"]["rank"] == 2
        assert out["a"]["rank"] == 3

    def test_none_values_get_no_rank(self):
        out = _rank_metric(
            [("a", 100.0), ("b", None), ("c", 50.0)],
            lower_is_better=False,
        )
        assert out["b"]["rank"] is None
        assert out["b"]["winner"] is False
        assert out["a"]["rank"] == 1
        assert out["c"]["rank"] == 2

    def test_percentile_top_is_100_bottom_is_low(self):
        out = _rank_metric(
            [("a", 1.0), ("b", 2.0), ("c", 3.0), ("d", 4.0), ("e", 5.0)],
            lower_is_better=False,
        )
        assert out["e"]["percentile"] == 100  # best
        assert out["a"]["percentile"] == 20   # worst, 1/5 = 20%


class TestZScore:
    def test_returns_none_when_too_few_peers(self):
        assert _zscore(10.0, [5.0, 7.0]) is None  # n=2, < 3

    def test_returns_none_when_value_is_none(self):
        assert _zscore(None, [1.0, 2.0, 3.0]) is None

    def test_returns_none_when_stdev_is_zero(self):
        # All peers identical → stdev=0 → meaningless z-score.
        assert _zscore(10.0, [5.0, 5.0, 5.0]) is None

    def test_computes_z_score(self):
        # Mean = 5, stdev = sqrt(((1-5)² + (5-5)² + (9-5)²) / 2) = sqrt(16) = 4
        # z(13) = (13 - 5) / 4 = 2.0
        z = _zscore(13.0, [1.0, 5.0, 9.0])
        assert z is not None
        assert round(z, 2) == 2.0


# ---------------------------------------------------------------------------
# compute_facility_benchmark — service-level
# ---------------------------------------------------------------------------


def _stub_facility(fid: str, name: str, is_default: bool = False) -> MagicMock:
    """Build a MagicMock facility that walks like a SQLAlchemy Facility row."""
    f = MagicMock()
    f.id = fid
    f.name = name
    f.slug = name.lower().replace(" ", "-")
    f.is_active = True
    f.is_default = is_default
    return f


@pytest.fixture
def stub_db_with_facilities():
    """Patch the Facility query to return a controlled list."""
    facilities = [
        _stub_facility("fac-a", "Laguna"),
        _stub_facility("fac-b", "Seaside"),
        _stub_facility("fac-c", "Wellness Haven", is_default=True),
    ]

    db = MagicMock()
    # The service calls:
    #   db.query(Facility).filter(...).order_by(Facility.name).all()
    # Walk the chain — every method returns a MagicMock except .all().
    query_mock = MagicMock()
    query_mock.filter.return_value.order_by.return_value.all.return_value = facilities
    db.query.return_value = query_mock
    return db, facilities


def _patch_metrics(side_effect_map: dict):
    """Patch `_facility_raw_metrics` with a per-facility-id lookup.

    side_effect_map: { facility_id_or_None: {raw metric dict} }
    """
    def _side_effect(db, *, org_id, facility_id, start_date, end_date, resolver):
        return side_effect_map.get(facility_id, {m: None for m in SUPPORTED_METRICS})

    return patch(
        "app.services.benchmark_service._facility_raw_metrics",
        side_effect=_side_effect,
    )


class TestComputeFacilityBenchmark:
    def test_ranks_facilities_and_picks_cpl_winner(self, stub_db_with_facilities):
        db, _facs = stub_db_with_facilities
        per_fac_metrics = {
            "fac-a": {"spend": 1000.0, "leads": 10, "cpl": 100.0,
                       "admit_rate": 0.5, "conversion_rate": 0.3},
            "fac-b": {"spend": 2000.0, "leads": 10, "cpl": 200.0,
                       "admit_rate": 0.4, "conversion_rate": 0.2},
            "fac-c": {"spend": 1500.0, "leads": 10, "cpl": 150.0,
                       "admit_rate": 0.6, "conversion_rate": 0.4},
            None: {"spend": 4500.0, "leads": 30, "cpl": 150.0,
                   "admit_rate": 0.5, "conversion_rate": 0.3},
        }
        with _patch_metrics(per_fac_metrics), patch(
            "app.services.benchmark_service.FacilityResolver"
        ):
            out = compute_facility_benchmark(
                db,
                org_id="org-X",
                start_date=date(2026, 5, 1),
                end_date=date(2026, 5, 21),
            )

        assert {f["id"] for f in out["facilities"]} == {"fac-a", "fac-b", "fac-c"}
        # CPL: a=100 (best, lower is better), b=200 (worst), c=150 (middle)
        cpl_by_fid = {f["id"]: f["metrics"]["cpl"] for f in out["facilities"]}
        assert cpl_by_fid["fac-a"]["rank"] == 1
        assert cpl_by_fid["fac-a"]["winner"] is True
        assert cpl_by_fid["fac-b"]["rank"] == 3
        assert cpl_by_fid["fac-c"]["rank"] == 2

        # admit_rate: c (0.6) > a (0.5) > b (0.4)
        adm = {f["id"]: f["metrics"]["admit_rate"]["rank"] for f in out["facilities"]}
        assert adm == {"fac-c": 1, "fac-a": 2, "fac-b": 3}

    def test_returns_org_aggregate(self, stub_db_with_facilities):
        db, _facs = stub_db_with_facilities
        per_fac_metrics = {
            "fac-a": {m: 1.0 for m in SUPPORTED_METRICS},
            "fac-b": {m: 2.0 for m in SUPPORTED_METRICS},
            "fac-c": {m: 3.0 for m in SUPPORTED_METRICS},
            None: {m: 99.0 for m in SUPPORTED_METRICS},
        }
        with _patch_metrics(per_fac_metrics), patch(
            "app.services.benchmark_service.FacilityResolver"
        ):
            out = compute_facility_benchmark(
                db,
                org_id="org-X",
                start_date=date(2026, 5, 1),
                end_date=date(2026, 5, 21),
            )
        for m in SUPPORTED_METRICS:
            assert out["org_aggregate"][m] == 99.0

    def test_delta_vs_org_total(self, stub_db_with_facilities):
        db, _facs = stub_db_with_facilities
        # CPL: a=100, b=200, c=150. Org-avg=150 (artificial).
        per_fac_metrics = {
            "fac-a": {"spend": 0, "leads": 0, "cpl": 100.0,
                      "admit_rate": None, "conversion_rate": None},
            "fac-b": {"spend": 0, "leads": 0, "cpl": 200.0,
                      "admit_rate": None, "conversion_rate": None},
            "fac-c": {"spend": 0, "leads": 0, "cpl": 150.0,
                      "admit_rate": None, "conversion_rate": None},
            None: {"spend": 0, "leads": 0, "cpl": 150.0,
                   "admit_rate": None, "conversion_rate": None},
        }
        with _patch_metrics(per_fac_metrics), patch(
            "app.services.benchmark_service.FacilityResolver"
        ):
            out = compute_facility_benchmark(
                db,
                org_id="org-X",
                start_date=date(2026, 5, 1),
                end_date=date(2026, 5, 21),
            )
        deltas = {f["id"]: f["delta_vs_org_total"]["cpl"] for f in out["facilities"]}
        assert deltas["fac-a"] == -50.0  # $50 below org avg
        assert deltas["fac-b"] == 50.0
        assert deltas["fac-c"] == 0.0

    def test_emits_outlier_alert_on_high_cpl(self, stub_db_with_facilities):
        # Build 5 facilities: 4 at ~$100 CPL, 1 at $500 CPL.
        # z-score of the outlier should be > 2.
        db = MagicMock()
        facs = [
            _stub_facility(f"fac-{i}", f"Facility {i}")
            for i in range(1, 6)
        ]
        db.query.return_value.filter.return_value.order_by.return_value.all.return_value = facs

        per_fac_metrics = {
            "fac-1": {"spend": 0, "leads": 0, "cpl": 100.0,
                      "admit_rate": None, "conversion_rate": None},
            "fac-2": {"spend": 0, "leads": 0, "cpl": 105.0,
                      "admit_rate": None, "conversion_rate": None},
            "fac-3": {"spend": 0, "leads": 0, "cpl": 95.0,
                      "admit_rate": None, "conversion_rate": None},
            "fac-4": {"spend": 0, "leads": 0, "cpl": 110.0,
                      "admit_rate": None, "conversion_rate": None},
            "fac-5": {"spend": 0, "leads": 0, "cpl": 500.0,  # outlier
                      "admit_rate": None, "conversion_rate": None},
            None: {"spend": 0, "leads": 0, "cpl": 150.0,
                   "admit_rate": None, "conversion_rate": None},
        }
        with _patch_metrics(per_fac_metrics), patch(
            "app.services.benchmark_service.FacilityResolver"
        ):
            out = compute_facility_benchmark(
                db,
                org_id="org-X",
                start_date=date(2026, 5, 1),
                end_date=date(2026, 5, 21),
            )

        cpl_alerts = [a for a in out["alerts"] if a["metric"] == "cpl"]
        assert len(cpl_alerts) == 1
        assert cpl_alerts[0]["facility_id"] == "fac-5"
        # High CPL = bad → warn severity.
        assert cpl_alerts[0]["severity"] == "warn"

    def test_skips_alerts_when_fewer_than_three_facilities(self):
        db = MagicMock()
        facs = [
            _stub_facility("fac-a", "Laguna"),
            _stub_facility("fac-b", "Seaside"),
        ]
        db.query.return_value.filter.return_value.order_by.return_value.all.return_value = facs

        per_fac_metrics = {
            "fac-a": {m: 1.0 for m in SUPPORTED_METRICS},
            "fac-b": {m: 1000.0 for m in SUPPORTED_METRICS},
            None: {m: 500.0 for m in SUPPORTED_METRICS},
        }
        with _patch_metrics(per_fac_metrics), patch(
            "app.services.benchmark_service.FacilityResolver"
        ):
            out = compute_facility_benchmark(
                db,
                org_id="org-X",
                start_date=date(2026, 5, 1),
                end_date=date(2026, 5, 21),
            )
        # No alerts: n < 3 facilities means z-score is meaningless.
        assert out["alerts"] == []

    def test_single_facility_org_returns_one_row(self):
        db = MagicMock()
        facs = [_stub_facility("fac-only", "Sole Facility")]
        db.query.return_value.filter.return_value.order_by.return_value.all.return_value = facs

        per_fac_metrics = {
            "fac-only": {"spend": 1000.0, "leads": 10, "cpl": 100.0,
                         "admit_rate": 0.5, "conversion_rate": 0.3},
            None: {"spend": 1000.0, "leads": 10, "cpl": 100.0,
                   "admit_rate": 0.5, "conversion_rate": 0.3},
        }
        with _patch_metrics(per_fac_metrics), patch(
            "app.services.benchmark_service.FacilityResolver"
        ):
            out = compute_facility_benchmark(
                db,
                org_id="org-solo",
                start_date=date(2026, 5, 1),
                end_date=date(2026, 5, 21),
            )

        assert len(out["facilities"]) == 1
        row = out["facilities"][0]
        # With 1 facility, every metric is "winner" with rank=1 (trivially).
        assert row["metrics"]["cpl"]["rank"] == 1
        assert row["metrics"]["cpl"]["winner"] is True
        # No outlier alerts possible with N=1.
        assert out["alerts"] == []

    def test_unknown_metric_dropped_silently(self, stub_db_with_facilities):
        db, _facs = stub_db_with_facilities
        per_fac_metrics = {
            "fac-a": {m: 1.0 for m in SUPPORTED_METRICS},
            "fac-b": {m: 2.0 for m in SUPPORTED_METRICS},
            "fac-c": {m: 3.0 for m in SUPPORTED_METRICS},
            None: {m: 99.0 for m in SUPPORTED_METRICS},
        }
        with _patch_metrics(per_fac_metrics), patch(
            "app.services.benchmark_service.FacilityResolver"
        ):
            out = compute_facility_benchmark(
                db,
                org_id="org-X",
                start_date=date(2026, 5, 1),
                end_date=date(2026, 5, 21),
                metrics=["cpl", "made_up_metric"],
            )
        # Bad metric dropped; cpl kept.
        assert out["metrics_returned"] == ["cpl"]

    def test_response_carries_date_range_and_supported_metrics(
        self, stub_db_with_facilities
    ):
        db, _facs = stub_db_with_facilities
        per_fac_metrics = {
            "fac-a": {m: 1.0 for m in SUPPORTED_METRICS},
            "fac-b": {m: 2.0 for m in SUPPORTED_METRICS},
            "fac-c": {m: 3.0 for m in SUPPORTED_METRICS},
            None: {m: 0.0 for m in SUPPORTED_METRICS},
        }
        with _patch_metrics(per_fac_metrics), patch(
            "app.services.benchmark_service.FacilityResolver"
        ):
            out = compute_facility_benchmark(
                db,
                org_id="org-X",
                start_date=date(2026, 5, 1),
                end_date=date(2026, 5, 21),
            )
        assert out["date_range"]["start"] == "2026-05-01"
        assert out["date_range"]["end"] == "2026-05-21"
        assert set(out["supported_metrics"]) == set(SUPPORTED_METRICS)
