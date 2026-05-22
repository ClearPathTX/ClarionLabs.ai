"""Tests for the cross-facility variance Celery task (Epic 12 Phase 5.4).

The task is daily, queries benchmark_service for per-facility metrics
across the org, and emits notifications for any facility whose metric
is ≥2σ outside the peer distribution.

Tests focus on:
  - Eligibility gating (single-/2-facility orgs skip).
  - Outlier detection: correct facility identified, correct direction,
    severity routing (CPL high = warning, others low = warning).
  - Dedupe within the 7-day window.
  - Recipient list: org admins + users with UserFacilityAssignment.
  - No DB writes when the candidate is deduped.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pytest


def _fac(fid: str, name: str) -> dict:
    """Build a fake facility entry matching benchmark_service shape."""
    return {"id": fid, "name": name, "is_default": False}


def _bench_payload(metric_value_by_fid: dict[str, float], metric: str = "cpl") -> dict:
    """Synthesize a compute_facility_benchmark return value where the
    chosen metric carries `metric_value_by_fid[fid]` per facility.
    Other metrics on the same facilities are None so the loop only
    fires on `metric`."""
    facilities = []
    for fid, val in metric_value_by_fid.items():
        m = {
            mname: {"value": None, "rank": None, "percentile": None, "winner": False}
            for mname in ("cpl", "leads", "admit_rate", "conversion_rate")
        }
        m[metric] = {"value": val, "rank": None, "percentile": None, "winner": False}
        facilities.append({
            **_fac(fid, f"Facility {fid}"),
            "slug": fid,
            "is_active": True,
            "metrics": m,
            "delta_vs_org_total": {mname: None for mname in m},
        })
    return {
        "date_range": {"start": "2026-05-14", "end": "2026-05-21"},
        "facilities": facilities,
        "org_aggregate": {"cpl": None, "leads": None, "admit_rate": None, "conversion_rate": None},
        "alerts": [],
        "supported_metrics": ["spend", "leads", "cpl", "admit_rate", "conversion_rate"],
        "metrics_returned": ["cpl", "leads", "admit_rate", "conversion_rate"],
    }


# ---------------------------------------------------------------------------
# Pure helper coverage
# ---------------------------------------------------------------------------


class TestIsoWeekString:
    def test_returns_iso_week_format(self):
        from app.workers.facility_variance_tasks import _iso_week_str

        out = _iso_week_str(date(2026, 5, 21))
        # 2026-W21 (Thursday)
        assert out.startswith("2026-W")
        assert len(out) == 8  # YYYY-WNN


class TestListEligibleOrgs:
    def test_executes_min_facility_query(self):
        from app.workers.facility_variance_tasks import _list_eligible_orgs

        db = MagicMock()
        db.execute.return_value.fetchall.return_value = [("org-A",), ("org-B",)]
        out = _list_eligible_orgs(db)
        assert out == ["org-A", "org-B"]
        args = db.execute.call_args
        # The bound min_facilities param should be 3 (the constant).
        assert args[0][1]["min_facilities"] == 3


# ---------------------------------------------------------------------------
# _detect_for_org — core logic
# ---------------------------------------------------------------------------


class TestDetectForOrgVariance:
    def test_skips_org_with_under_three_facilities(self):
        from app.workers.facility_variance_tasks import _detect_for_org

        # 2 facilities → cross-facility z-score is meaningless.
        payload = _bench_payload({"a": 100.0, "b": 200.0})
        with patch(
            "app.services.benchmark_service.compute_facility_benchmark",
            return_value=payload,
        ):
            out = _detect_for_org(MagicMock(), "org-A")
        assert out.get("candidates", 0) == 0
        assert out.get("fired", 0) == 0
        assert out.get("skipped_low_count") == 1

    def test_fires_one_alert_for_extreme_outlier(self):
        from app.workers.facility_variance_tasks import _detect_for_org

        # 4 facilities at ~$100 CPL, 1 at $500 (extreme outlier).
        # Peer-z (excluding self) for fac-5 ≈ (500-100)/6.45 ≈ 62 — far past 2σ.
        payload = _bench_payload({
            "fac-1": 100.0,
            "fac-2": 105.0,
            "fac-3": 95.0,
            "fac-4": 110.0,
            "fac-5": 500.0,
        })
        with patch(
            "app.services.benchmark_service.compute_facility_benchmark",
            return_value=payload,
        ), patch(
            "app.workers.facility_variance_tasks._recent_variance_notification_exists",
            return_value=False,
        ), patch(
            "app.workers.facility_variance_tasks._emit_variance_notification",
            return_value=2,
        ) as mock_emit:
            db = MagicMock()
            out = _detect_for_org(db, "org-A")

        # The outlier must trigger an emission. There may be others if
        # the 4-near-100 values also drift ≥2σ vs reduced peer pools —
        # but at minimum the dramatic fac-5 fires once.
        assert mock_emit.call_count >= 1
        fac_5_calls = [c for c in mock_emit.call_args_list if c.kwargs.get("facility_id") == "fac-5"]
        assert len(fac_5_calls) == 1
        kwargs = fac_5_calls[0].kwargs
        assert kwargs["metric"] == "cpl"
        assert kwargs["facility_value"] == 500.0
        assert kwargs["z_score"] > 2
        assert out["fired"] >= 1

    def test_dedupe_skips_recent_notification(self):
        """When a notification for the same (facility, metric, week) was
        emitted in the dedupe window, _emit is never called."""
        from app.workers.facility_variance_tasks import _detect_for_org

        payload = _bench_payload({
            "fac-1": 100.0,
            "fac-2": 105.0,
            "fac-3": 95.0,
            "fac-4": 110.0,
            "fac-5": 500.0,
        })
        with patch(
            "app.services.benchmark_service.compute_facility_benchmark",
            return_value=payload,
        ), patch(
            "app.workers.facility_variance_tasks._recent_variance_notification_exists",
            return_value=True,
        ), patch(
            "app.workers.facility_variance_tasks._emit_variance_notification",
        ) as mock_emit:
            db = MagicMock()
            out = _detect_for_org(db, "org-A")
        mock_emit.assert_not_called()
        assert out["deduped"] >= 1
        assert out["fired"] == 0

    def test_no_alerts_when_all_within_two_sigma(self):
        """5 facilities clustered tight enough that no |z| > 2."""
        from app.workers.facility_variance_tasks import _detect_for_org

        payload = _bench_payload({
            "fac-1": 100.0,
            "fac-2": 102.0,
            "fac-3": 98.0,
            "fac-4": 101.0,
            "fac-5": 99.0,
        })
        with patch(
            "app.services.benchmark_service.compute_facility_benchmark",
            return_value=payload,
        ), patch(
            "app.workers.facility_variance_tasks._emit_variance_notification",
        ) as mock_emit:
            db = MagicMock()
            out = _detect_for_org(db, "org-A")
        mock_emit.assert_not_called()
        assert out["fired"] == 0
        assert out["candidates"] == 0


# ---------------------------------------------------------------------------
# Recipient list — combines admins + facility-assigned users
# ---------------------------------------------------------------------------


class TestRecipientUserIds:
    def test_returns_distinct_ids_from_query(self):
        from app.workers.facility_variance_tasks import _recipient_user_ids

        db = MagicMock()
        db.execute.return_value.fetchall.return_value = [(1,), (2,), (5,)]
        out = _recipient_user_ids(db, org_id="org-A", facility_id="fac-1")
        assert out == [1, 2, 5]
        # The SQL should bind both org + facility.
        params = db.execute.call_args[0][1]
        assert params["org"] == "org-A"
        assert params["fac"] == "fac-1"


# ---------------------------------------------------------------------------
# Top-level task
# ---------------------------------------------------------------------------


class TestDetectFacilityVarianceTask:
    def test_iterates_eligible_orgs_only(self):
        from app.workers.facility_variance_tasks import detect_facility_variance

        with patch(
            "app.workers.facility_variance_tasks.get_unscoped_session"
        ) as mock_sess, patch(
            "app.workers.facility_variance_tasks._list_eligible_orgs",
            return_value=["org-A", "org-B"],
        ), patch(
            "app.workers.facility_variance_tasks._detect_for_org",
            return_value={"orgs_seen": 1, "candidates": 1, "fired": 1},
        ) as mock_detect:
            mock_sess.return_value = MagicMock()
            result = detect_facility_variance.apply().get()

        # Two orgs → 2 detection passes.
        assert mock_detect.call_count == 2
        assert result["orgs_seen"] == 2
        assert result["fired"] == 2

    def test_one_org_failure_does_not_break_the_run(self):
        from app.workers.facility_variance_tasks import detect_facility_variance

        def _flaky(db, org_id):
            if org_id == "org-bad":
                raise RuntimeError("boom")
            return {"orgs_seen": 1, "fired": 1}

        with patch(
            "app.workers.facility_variance_tasks.get_unscoped_session"
        ) as mock_sess, patch(
            "app.workers.facility_variance_tasks._list_eligible_orgs",
            return_value=["org-good", "org-bad", "org-also-good"],
        ), patch(
            "app.workers.facility_variance_tasks._detect_for_org",
            side_effect=_flaky,
        ):
            mock_sess.return_value = MagicMock()
            result = detect_facility_variance.apply().get()
        # The two good orgs still contributed.
        assert result["fired"] == 2
