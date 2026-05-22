"""Tests for the compare_facilities analyst tool (Epic 12 Phase 5.3).

The handler is gated to org admins / owners and returns JSON Claude
can narrate. Tests focus on the auth gate + the response shape.
"""
from __future__ import annotations

import asyncio
import json
from unittest.mock import MagicMock, patch

import pytest


def _run(coro):
    """Run an async coroutine in a fresh event loop.

    Using `asyncio.run` (rather than `get_event_loop`) avoids cross-test
    state when pytest invokes multiple async-helper tests in the same
    file. The latter reuses a closed loop the second time around and
    coroutines never get awaited.
    """
    return asyncio.run(coro)


@pytest.fixture
def executor_factory():
    """Build an AnalystToolExecutor with a controllable OrganizationMember role."""
    from app.llm.analyst_tools import AnalystToolExecutor

    def _build(role: str = "admin"):
        db = MagicMock()
        membership = MagicMock()
        membership.role = role
        db.query.return_value.filter.return_value.first.return_value = (
            membership if role else None
        )

        executor = AnalystToolExecutor(
            db=db,
            organization_id="org-A",
            user_id=42,
            accessible_meta_accounts=None,
            user_type="saas",
            is_rep_admin=False,
        )
        return executor, db

    return _build


class TestToolRegistration:
    def test_compare_facilities_in_definitions(self):
        from app.llm.analyst_tools import ANALYST_TOOL_DEFINITIONS

        names = [t["name"] for t in ANALYST_TOOL_DEFINITIONS]
        assert "compare_facilities" in names

    def test_compare_facilities_dispatched(self, executor_factory):
        from app.llm.analyst_tools import AnalystToolExecutor

        assert hasattr(AnalystToolExecutor, "_handle_compare_facilities")


class TestAuthGate:
    def test_non_admin_gets_polite_refusal(self, executor_factory):
        executor, _db = executor_factory(role="member")
        out = _run(
            executor._handle_compare_facilities(
                {
                    "metric": "cpl",
                    "start_date": "2026-04-21",
                    "end_date": "2026-05-21",
                }
            )
        )
        payload = json.loads(out)
        assert "error" in payload
        assert "admin" in payload["error"].lower()

    def test_missing_membership_gets_refusal(self, executor_factory):
        from app.llm.analyst_tools import AnalystToolExecutor

        db = MagicMock()
        db.query.return_value.filter.return_value.first.return_value = None
        executor = AnalystToolExecutor(
            db=db,
            organization_id="org-A",
            user_id=99,
            user_type="saas",
        )
        out = _run(
            executor._handle_compare_facilities(
                {
                    "metric": "cpl",
                    "start_date": "2026-04-21",
                    "end_date": "2026-05-21",
                }
            )
        )
        payload = json.loads(out)
        assert "error" in payload

    def test_admin_can_call(self, executor_factory):
        executor, _db = executor_factory(role="admin")
        # Stub the benchmark service so we don't hit the DB.
        fake_payload = {
            "date_range": {"start": "2026-04-21", "end": "2026-05-21"},
            "facilities": [
                {
                    "id": "fac-a", "name": "Laguna", "is_default": False,
                    "metrics": {
                        "cpl": {"value": 100.0, "rank": 1, "percentile": 100, "winner": True},
                    },
                    "delta_vs_org_total": {"cpl": -50.0},
                },
                {
                    "id": "fac-b", "name": "Seaside", "is_default": True,
                    "metrics": {
                        "cpl": {"value": 200.0, "rank": 2, "percentile": 50, "winner": False},
                    },
                    "delta_vs_org_total": {"cpl": 50.0},
                },
            ],
            "org_aggregate": {"cpl": 150.0},
            "alerts": [],
            "supported_metrics": ["spend", "leads", "cpl", "admit_rate", "conversion_rate"],
            "metrics_returned": ["cpl"],
        }
        with patch(
            "app.services.benchmark_service.compute_facility_benchmark",
            return_value=fake_payload,
        ):
            out = _run(
                executor._handle_compare_facilities(
                    {
                        "metric": "cpl",
                        "start_date": "2026-04-21",
                        "end_date": "2026-05-21",
                    }
                )
            )
        payload = json.loads(out)
        assert "error" not in payload
        assert payload["metric"] == "cpl"
        assert len(payload["ranked"]) == 2
        # Laguna (rank=1) should be first under best_to_worst.
        assert payload["ranked"][0]["facility_id"] == "fac-a"
        assert payload["ranked"][0]["winner"] is True

    def test_owner_role_also_accepted(self, executor_factory):
        executor, _db = executor_factory(role="owner")
        with patch(
            "app.services.benchmark_service.compute_facility_benchmark",
            return_value={
                "date_range": {"start": "2026-04-21", "end": "2026-05-21"},
                "facilities": [],
                "org_aggregate": {"cpl": None},
                "alerts": [],
                "supported_metrics": ["cpl"],
                "metrics_returned": ["cpl"],
            },
        ):
            out = _run(
                executor._handle_compare_facilities(
                    {
                        "metric": "cpl",
                        "start_date": "2026-04-21",
                        "end_date": "2026-05-21",
                    }
                )
            )
        payload = json.loads(out)
        assert "error" not in payload


class TestInputValidation:
    def test_unknown_metric_returns_error(self, executor_factory):
        executor, _db = executor_factory(role="admin")
        out = _run(
            executor._handle_compare_facilities(
                {
                    "metric": "made_up",
                    "start_date": "2026-04-21",
                    "end_date": "2026-05-21",
                }
            )
        )
        payload = json.loads(out)
        assert "error" in payload
        assert "Unknown metric" in payload["error"]

    def test_limit_default_is_10(self, executor_factory):
        executor, _db = executor_factory(role="admin")
        # 20 facilities → only first 10 returned.
        facs = [
            {
                "id": f"fac-{i}", "name": f"F{i}", "is_default": False,
                "metrics": {"cpl": {"value": float(i), "rank": i, "percentile": 100 - i * 5, "winner": i == 1}},
                "delta_vs_org_total": {"cpl": 0.0},
            }
            for i in range(1, 21)
        ]
        with patch(
            "app.services.benchmark_service.compute_facility_benchmark",
            return_value={
                "date_range": {"start": "2026-04-21", "end": "2026-05-21"},
                "facilities": facs,
                "org_aggregate": {"cpl": 10.5},
                "alerts": [],
                "supported_metrics": ["cpl"],
                "metrics_returned": ["cpl"],
            },
        ):
            out = _run(
                executor._handle_compare_facilities(
                    {
                        "metric": "cpl",
                        "start_date": "2026-04-21",
                        "end_date": "2026-05-21",
                    }
                )
            )
        payload = json.loads(out)
        assert len(payload["ranked"]) == 10

    def test_worst_to_best_reverses_order(self, executor_factory):
        executor, _db = executor_factory(role="admin")
        facs = [
            {
                "id": "fac-a", "name": "A", "is_default": False,
                "metrics": {"cpl": {"value": 100.0, "rank": 1, "percentile": 100, "winner": True}},
                "delta_vs_org_total": {"cpl": -50.0},
            },
            {
                "id": "fac-b", "name": "B", "is_default": False,
                "metrics": {"cpl": {"value": 200.0, "rank": 2, "percentile": 50, "winner": False}},
                "delta_vs_org_total": {"cpl": 50.0},
            },
        ]
        with patch(
            "app.services.benchmark_service.compute_facility_benchmark",
            return_value={
                "date_range": {"start": "2026-04-21", "end": "2026-05-21"},
                "facilities": facs,
                "org_aggregate": {"cpl": 150.0},
                "alerts": [],
                "supported_metrics": ["cpl"],
                "metrics_returned": ["cpl"],
            },
        ):
            out = _run(
                executor._handle_compare_facilities(
                    {
                        "metric": "cpl",
                        "start_date": "2026-04-21",
                        "end_date": "2026-05-21",
                        "sort_order": "worst_to_best",
                    }
                )
            )
        payload = json.loads(out)
        # worst_to_best reverses the rank ordering — rank=2 first.
        assert payload["ranked"][0]["facility_id"] == "fac-b"
        assert payload["ranked"][1]["facility_id"] == "fac-a"
