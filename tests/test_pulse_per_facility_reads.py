"""Per-facility Pulse/Command read-path invariants (2026-06-03).

Pure-logic coverage for the facility breakdown on the command_center_api read
side: each insight/anomaly/brief carries a facility pill, the Today's Signal
preview gathers + ranks across the accessible facilities, and org-level-only
orgs fall back to the aggregate. DB-touching endpoint behavior is exercised
against the live DB in-session; these pin the helpers + the signal builder.
"""
from __future__ import annotations

import os
import sys
from unittest.mock import MagicMock

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("SECRET_KEY", "test_secret_key_for_pulse_per_facility")
os.environ.setdefault("ANTHROPIC_API_KEY", "test_anthropic_key")

_THIS_DIR = os.path.dirname(__file__)
_ROOT = os.path.dirname(_THIS_DIR)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from app.routes import command_center_api as cc  # noqa: E402

NAME_MAP = {"fac-a": "Sunrise", "fac-b": "Coastal"}


# ---------------------------------------------------------------------------
# _facility_pill / _facility_roster
# ---------------------------------------------------------------------------


class TestFacilityPill:
    def test_null_facility_is_no_pill(self):
        assert cc._facility_pill(None, NAME_MAP) is None
        assert cc._facility_pill("", NAME_MAP) is None

    def test_known_facility_returns_id_name(self):
        assert cc._facility_pill("fac-a", NAME_MAP) == {"id": "fac-a", "name": "Sunrise"}

    def test_unknown_facility_id_omits_pill(self):
        # archived/legacy id absent from the active name map → no pill
        assert cc._facility_pill("fac-zzz", NAME_MAP) is None


class TestFacilityRoster:
    def test_empty_for_org_level_only(self):
        assert cc._facility_roster({}) == []

    def test_sorted_by_name(self):
        roster = cc._facility_roster(NAME_MAP)
        assert roster == [
            {"id": "fac-b", "name": "Coastal"},
            {"id": "fac-a", "name": "Sunrise"},
        ]


# ---------------------------------------------------------------------------
# _signal_rank
# ---------------------------------------------------------------------------


class TestSignalRank:
    def test_string_severities(self):
        assert cc._signal_rank("CRITICAL") < cc._signal_rank("warning")
        assert cc._signal_rank("warning") < cc._signal_rank("info")
        assert cc._signal_rank("HIGH") < cc._signal_rank("MEDIUM") < cc._signal_rank("LOW")

    def test_numeric_priority(self):
        assert cc._signal_rank(1) < cc._signal_rank(3)

    def test_unknown_is_midrank_not_top(self):
        assert cc._signal_rank("banana") > cc._signal_rank("critical")
        assert cc._signal_rank(None) == 9


# ---------------------------------------------------------------------------
# _build_signal_preview — the top-N cross-facility Pulse preview
# ---------------------------------------------------------------------------


def _ctx(facility=None, facility_id=None, facility_ids=None):
    c = MagicMock()
    c.facility = facility
    c.facility_id = facility_id
    c.facility_ids = facility_ids
    return c


def _patch_latest(monkeypatch, by_facility: dict):
    """Patch _latest_takeaway so combined rows resolve per facility from a
    {facility_id: (insights, actions)} map. Returns a fake row tuple matching
    the _shape_takeaway index contract (insights=row[5], actions=row[6])."""
    def fake(db, org_id, report_type, facility_id=None):
        if report_type != "combined":
            return None
        if facility_id not in by_facility:
            return None
        insights, actions = by_facility[facility_id]
        # row indices: 0 report_type,1 generated_at,2 ps,3 pe,4 model,5 insights,6 actions,7 id
        import datetime as _dt
        return ("combined", _dt.datetime(2026, 6, 1), None, None, "claude",
                insights, actions, 999)
    monkeypatch.setattr(cc, "_latest_takeaway", fake)


def test_signal_preview_multi_facility_tags_each_item(monkeypatch):
    _patch_latest(monkeypatch, {
        "fac-a": ([{"title": "A urgent", "severity": "critical", "body": ""}],
                  [{"action": "do A", "priority": "HIGH", "impact": "", "timeline": ""}]),
        "fac-b": ([{"title": "B mild", "severity": "info", "body": ""}],
                  [{"action": "do B", "priority": "LOW", "impact": "", "timeline": ""}]),
    })
    ctx = _ctx(facility_ids=["fac-a", "fac-b"])
    out = cc._build_signal_preview(MagicMock(), "org-1", ctx, NAME_MAP)

    assert out["state"] == "ready"
    # Each item carries its facility pill
    facs = {i["title"]: i["facility"] for i in out["insights"]}
    assert facs["A urgent"] == {"id": "fac-a", "name": "Sunrise"}
    assert facs["B mild"] == {"id": "fac-b", "name": "Coastal"}
    # Sorted: the critical (fac-a) insight ranks above the info (fac-b) one
    assert out["insights"][0]["title"] == "A urgent"
    # Actions: HIGH before LOW
    assert out["recommended_actions"][0]["action"] == "do A"


def test_signal_preview_mine_only_pulls_users_facilities(monkeypatch):
    # fac-c exists in the org but is NOT in the user's mine list → never pulled
    _patch_latest(monkeypatch, {
        "fac-a": ([{"title": "A", "severity": "warning", "body": ""}], []),
        "fac-c": ([{"title": "C-LEAK", "severity": "critical", "body": ""}], []),
    })
    ctx = _ctx(facility_ids=["fac-a"])  # only fac-a
    out = cc._build_signal_preview(MagicMock(), "org-1", ctx, NAME_MAP)
    titles = [i["title"] for i in out["insights"]]
    assert titles == ["A"]
    assert "C-LEAK" not in titles


def test_signal_preview_org_level_only_uses_aggregate(monkeypatch):
    # No facilities in the name map (org-level-only). Admin "all" path → pulls
    # the NULL-facility aggregate row.
    _patch_latest(monkeypatch, {
        None: ([{"title": "Org aggregate", "severity": "warning", "body": ""}], []),
    })
    ctx = _ctx(facility=None, facility_id=None, facility_ids=None)
    out = cc._build_signal_preview(MagicMock(), "org-1", ctx, {})
    assert [i["title"] for i in out["insights"]] == ["Org aggregate"]
    assert out["insights"][0]["facility"] is None  # no pill for org-level


def test_signal_preview_empty_when_no_takeaways(monkeypatch):
    _patch_latest(monkeypatch, {})
    # also block the google/meta fallback
    monkeypatch.setattr(cc, "_latest_takeaway", lambda *a, **k: None)
    ctx = _ctx(facility_ids=["fac-a", "fac-b"])
    out = cc._build_signal_preview(MagicMock(), "org-1", ctx, NAME_MAP)
    assert out["state"] == "empty"
