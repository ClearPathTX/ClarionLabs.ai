"""Unit tests for facility_goals_api (Epic 12 Phase 5.5).

Tests focus on the schema validators + the close-prior-active helper.
End-to-end DB exercise lives in integration smoke (see plan
verification section) since the live route is thin.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError


class TestFacilityGoalCreateValidation:
    """The FacilityGoalCreate schema rejects unknown metrics and periods."""

    def test_metric_must_be_known(self):
        from app.routes.facility_goals_api import FacilityGoalCreate

        with pytest.raises(ValidationError) as ei:
            FacilityGoalCreate(
                metric="made_up_metric",
                target_value=Decimal("180.00"),
                period="monthly",
            )
        assert "metric must be one of" in str(ei.value)

    def test_period_must_be_known(self):
        from app.routes.facility_goals_api import FacilityGoalCreate

        with pytest.raises(ValidationError) as ei:
            FacilityGoalCreate(
                metric="cpl",
                target_value=Decimal("180.00"),
                period="yearly",
            )
        assert "period must be" in str(ei.value)

    def test_happy_path(self):
        from app.routes.facility_goals_api import FacilityGoalCreate

        out = FacilityGoalCreate(
            metric="cpl",
            target_value=Decimal("180.00"),
            period="monthly",
        )
        assert out.metric == "cpl"
        assert out.target_value == Decimal("180.00")
        assert out.period == "monthly"
        assert out.effective_from is None  # caller fills with today

    def test_each_supported_metric(self):
        """The SUPPORTED_GOAL_METRICS list controls accepted inputs."""
        from app.routes.facility_goals_api import (
            FacilityGoalCreate,
            SUPPORTED_GOAL_METRICS,
        )
        for metric in SUPPORTED_GOAL_METRICS:
            obj = FacilityGoalCreate(
                metric=metric,
                target_value=Decimal("1.0"),
                period="weekly",
            )
            assert obj.metric == metric


class TestFacilityGoalUpdateValidation:
    def test_partial_payload_allowed(self):
        from app.routes.facility_goals_api import FacilityGoalUpdate

        # Either field optional.
        FacilityGoalUpdate(target_value=Decimal("200.0"))
        FacilityGoalUpdate(period="quarterly")
        FacilityGoalUpdate()  # no-op patch is also valid

    def test_invalid_period_rejected(self):
        from app.routes.facility_goals_api import FacilityGoalUpdate

        with pytest.raises(ValidationError):
            FacilityGoalUpdate(period="biweekly")


class TestCloseActiveGoalHelper:
    """`_close_active_goal` marks prior active rows for the same
    (facility, metric) as ended today + inactive."""

    def test_closes_all_active_rows_for_metric(self):
        from app.routes.facility_goals_api import _close_active_goal

        row1 = MagicMock()
        row1.is_active = True
        row1.effective_to = None
        row2 = MagicMock()
        row2.is_active = True
        row2.effective_to = None

        db = MagicMock()
        db.query.return_value.filter.return_value.all.return_value = [row1, row2]

        _close_active_goal(db, facility_id="fac-1", metric="cpl")

        assert row1.is_active is False
        assert row2.is_active is False
        # Both got effective_to set to today.
        assert row1.effective_to == date.today()
        assert row2.effective_to == date.today()

    def test_preserves_existing_effective_to(self):
        """An already-ended row keeps its explicit effective_to date."""
        from app.routes.facility_goals_api import _close_active_goal

        explicit = date(2026, 1, 15)
        row = MagicMock()
        row.is_active = True
        row.effective_to = explicit

        db = MagicMock()
        db.query.return_value.filter.return_value.all.return_value = [row]

        _close_active_goal(db, facility_id="fac-1", metric="cpl")
        assert row.is_active is False
        assert row.effective_to == explicit  # NOT overwritten

    def test_no_op_when_no_active_rows(self):
        from app.routes.facility_goals_api import _close_active_goal

        db = MagicMock()
        db.query.return_value.filter.return_value.all.return_value = []
        _close_active_goal(db, facility_id="fac-1", metric="cpl")
        # No exception, no row mutation needed.


class TestModelImport:
    """FacilityGoal model loads and has the expected columns."""

    def test_has_required_columns(self):
        from app.models.sqlalchemy_models import FacilityGoal

        cols = {c.name for c in FacilityGoal.__table__.columns}
        for required in (
            "id", "organization_id", "facility_id", "metric",
            "target_value", "period", "effective_from",
            "effective_to", "is_active", "created_at",
            "created_by_user_id",
        ):
            assert required in cols, f"FacilityGoal missing {required}"
