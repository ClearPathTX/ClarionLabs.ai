"""Tests for facility-aware RLS policies (Epic 12 Phase 3.1).

Pure unit tests for the apply_facility_filter helper. The RLS policy
itself runs in Postgres and is exercised by integration tests against
the live DB (verified manually after migration 219 lands).

We test:
  - facility_id=None → no filter (all-facilities mode).
  - facility_id set, no overrides → simple `facility_id = X` filter.
  - facility_id set + overrides → `facility_id = X OR campaign_id IN (...)`.
  - Resolver / platform required when include_campaign_overrides=True.
  - Model without campaign_id rejects include_campaign_overrides=True.
"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from sqlalchemy import Column, Integer, String, create_engine
from sqlalchemy.orm import Session, declarative_base

from app.core.tenant import apply_facility_filter


Base = declarative_base()


class _FakeFacilityModel(Base):
    """A toy model with facility_id but no campaign_id."""
    __tablename__ = "_test_fake_facility"
    id = Column(Integer, primary_key=True)
    facility_id = Column(String(36))


class _FakeCampaignModel(Base):
    """A toy model with both facility_id and campaign_id."""
    __tablename__ = "_test_fake_campaign"
    id = Column(Integer, primary_key=True)
    facility_id = Column(String(36))
    campaign_id = Column(String(64))


@pytest.fixture
def db():
    """In-memory SQLite session for compiling queries."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = Session(engine)
    yield session
    session.close()


# ---------------------------------------------------------------------------
# Tests — basic facility filtering
# ---------------------------------------------------------------------------


class TestNoFacility:
    def test_none_facility_returns_unfiltered(self, db):
        """All-facilities mode — no filter applied."""
        q = db.query(_FakeFacilityModel)
        result = apply_facility_filter(q, _FakeFacilityModel, None)
        sql = str(result.statement.compile(compile_kwargs={"literal_binds": True}))
        assert "WHERE" not in sql.upper().split("FROM")[1]


class TestSimpleFilter:
    def test_facility_id_set_adds_equality_filter(self, db):
        q = db.query(_FakeFacilityModel)
        result = apply_facility_filter(q, _FakeFacilityModel, "fac-abc")
        sql = str(result.statement.compile(compile_kwargs={"literal_binds": True}))
        assert "facility_id" in sql
        assert "fac-abc" in sql


# ---------------------------------------------------------------------------
# Tests — campaign override path
# ---------------------------------------------------------------------------


class TestCampaignOverrides:
    def test_overrides_present_adds_or_clause(self, db):
        """When the resolver has override campaigns, the WHERE becomes
        `facility_id = X OR campaign_id IN (overrides)`."""
        resolver = MagicMock()
        resolver.get_facility_campaign_scope.return_value = (
            [],  # default_account_ids (unused by apply_facility_filter)
            ["camp-1", "camp-2"],  # override_campaign_ids
        )
        q = db.query(_FakeCampaignModel)
        result = apply_facility_filter(
            q,
            _FakeCampaignModel,
            "fac-A",
            include_campaign_overrides=True,
            resolver=resolver,
            platform="meta",
        )
        sql = str(result.statement.compile(compile_kwargs={"literal_binds": True}))
        assert "facility_id" in sql
        assert "campaign_id" in sql
        # Both override campaign IDs should appear
        assert "camp-1" in sql
        assert "camp-2" in sql

    def test_no_overrides_falls_back_to_simple_filter(self, db):
        """When the resolver returns no overrides, the OR clause is not
        added — the query degenerates to the simple facility_id filter."""
        resolver = MagicMock()
        resolver.get_facility_campaign_scope.return_value = ([], [])
        q = db.query(_FakeCampaignModel)
        result = apply_facility_filter(
            q,
            _FakeCampaignModel,
            "fac-A",
            include_campaign_overrides=True,
            resolver=resolver,
            platform="meta",
        )
        sql = str(result.statement.compile(compile_kwargs={"literal_binds": True}))
        # Should NOT have campaign_id in the WHERE — only facility_id.
        where_clause = sql.upper().split("WHERE")[1] if "WHERE" in sql.upper() else ""
        assert "CAMPAIGN_ID" not in where_clause


class TestValidation:
    def test_overrides_without_resolver_raises(self, db):
        q = db.query(_FakeCampaignModel)
        with pytest.raises(ValueError, match="resolver is required"):
            apply_facility_filter(
                q,
                _FakeCampaignModel,
                "fac-A",
                include_campaign_overrides=True,
                resolver=None,
                platform="meta",
            )

    def test_overrides_without_platform_raises(self, db):
        q = db.query(_FakeCampaignModel)
        resolver = MagicMock()
        with pytest.raises(ValueError, match="platform is required"):
            apply_facility_filter(
                q,
                _FakeCampaignModel,
                "fac-A",
                include_campaign_overrides=True,
                resolver=resolver,
                platform=None,
            )

    def test_overrides_on_model_without_campaign_id_raises(self, db):
        """A model without a campaign_id column can't use the override path."""
        q = db.query(_FakeFacilityModel)
        resolver = MagicMock()
        with pytest.raises(ValueError, match="has no campaign_id column"):
            apply_facility_filter(
                q,
                _FakeFacilityModel,
                "fac-A",
                include_campaign_overrides=True,
                resolver=resolver,
                platform="meta",
            )
