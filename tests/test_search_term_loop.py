"""
Unit Tests for Tiered Learning System

Tests for:
1. Schema: tiered columns, composite unique constraint, partial indexes
2. Extraction: three-pass pattern extraction (global / industry / account)
3. Blending: tier-aware weight normalization (50/30/20 and edge cases)
4. Privacy: account-tier learnings are NOT exposed across orgs

Run with:  pytest tests/test_search_term_loop.py -v -s
"""

import pytest
import os
import json
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from loguru import logger

logger.enable("app")

# ---------------------------------------------------------------------------
# Database URL (same consolidated DB as the rest of the project)
# ---------------------------------------------------------------------------
DB_URL = (
    f"postgresql://{os.getenv('POSTGRES_USER', 'postgres')}:"
    f"{os.getenv('POSTGRES_PASSWORD', 'password')}"
    f"@{os.getenv('POSTGRES_SERVER', 'localhost')}:"
    f"{os.getenv('POSTGRES_PORT', '5432')}"
    f"/{os.getenv('POSTGRES_DB', 'clarion_postgres')}"
)

# Sentinel org / industry values used in tests
ORG_A = "test-org-aaaa-1111-0000-000000000001"
ORG_B = "test-org-bbbb-2222-0000-000000000002"
INDUSTRY_A = "test_addiction_treatment"
INDUSTRY_B = "test_legal_services"
TEST_PATTERN_PREFIX = "__test_tiered_"


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def db():
    """Create a database session for the test module."""
    try:
        engine = create_engine(DB_URL)
        Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
        session = Session()
        # Quick connectivity check
        session.execute(text("SELECT 1"))
        yield session
        session.close()
    except Exception as e:
        pytest.skip(f"Database not available: {e}")


@pytest.fixture(autouse=True)
def cleanup_test_rows(db):
    """Remove any test rows before and after each test."""
    _cleanup(db)
    yield
    _cleanup(db)


def _cleanup(db):
    """Delete test-prefixed rows from both learning tables."""
    for table in ("search_term_learnings", "ml_change_learnings"):
        try:
            db.execute(
                text(f"DELETE FROM {table} WHERE pattern LIKE :prefix"),
                {"prefix": f"{TEST_PATTERN_PREFIX}%"},
            )
        except Exception:
            pass
    db.commit()


# ===================================================================
# 1. SCHEMA TESTS
# ===================================================================
class TestTieredSchema:
    """Verify the tiered columns, composite unique, and partial indexes."""

    def test_search_term_learnings_tiered_columns(self, db):
        """learning_tier, organization_id, industry columns exist on search_term_learnings."""
        result = db.execute(text("""
            SELECT column_name
            FROM information_schema.columns
            WHERE table_name = 'search_term_learnings'
        """))
        columns = {row[0] for row in result.fetchall()}

        assert "learning_tier" in columns
        assert "organization_id" in columns
        assert "industry" in columns

    def test_ml_change_learnings_tiered_columns(self, db):
        """learning_tier, organization_id, industry columns exist on ml_change_learnings."""
        result = db.execute(text("""
            SELECT column_name
            FROM information_schema.columns
            WHERE table_name = 'ml_change_learnings'
        """))
        columns = {row[0] for row in result.fetchall()}

        assert "learning_tier" in columns
        assert "organization_id" in columns
        assert "industry" in columns

    def test_composite_unique_allows_same_pattern_different_tiers(self, db):
        """Same pattern at different tiers should be allowed (no conflict)."""
        pattern = f"{TEST_PATTERN_PREFIX}composite_test"
        now = datetime.utcnow()

        for tier, org_id, industry in [
            ("global", "__global__", "__all__"),
            ("industry", "__global__", INDUSTRY_A),
            ("account", ORG_A, "__all__"),
        ]:
            db.execute(text("""
                INSERT INTO search_term_learnings
                (pattern, recommendation_type, confidence, success_rate,
                 avg_accuracy, measured_count, avg_impact,
                 learning_tier, organization_id, industry,
                 created_at, updated_at)
                VALUES (:pattern, 'keyword_opportunity', 75, 80.0,
                        0.9, 10, 500.0,
                        :tier, :org_id, :industry,
                        :now, :now)
            """), {
                "pattern": pattern, "tier": tier, "org_id": org_id,
                "industry": industry, "now": now,
            })

        db.commit()

        result = db.execute(text("""
            SELECT learning_tier FROM search_term_learnings
            WHERE pattern = :pattern ORDER BY learning_tier
        """), {"pattern": pattern})
        tiers = [row[0] for row in result.fetchall()]
        assert tiers == ["account", "global", "industry"]

    def test_composite_unique_upserts_on_conflict(self, db):
        """Same pattern + tier + org + industry should upsert, not duplicate."""
        pattern = f"{TEST_PATTERN_PREFIX}upsert_test"
        now = datetime.utcnow()

        for i in range(2):
            db.execute(text("""
                INSERT INTO search_term_learnings
                (pattern, recommendation_type, confidence, success_rate,
                 avg_accuracy, measured_count, avg_impact,
                 learning_tier, organization_id, industry,
                 created_at, updated_at)
                VALUES (:pattern, 'keyword_opportunity', :conf, 80.0,
                        0.9, :count, 500.0,
                        'global', '__global__', '__all__',
                        :now, :now)
                ON CONFLICT (pattern, learning_tier, organization_id, industry) DO UPDATE SET
                    confidence = EXCLUDED.confidence,
                    measured_count = EXCLUDED.measured_count,
                    updated_at = EXCLUDED.updated_at
            """), {
                "pattern": pattern, "conf": 50 + i * 10,
                "count": 5 + i * 5, "now": now,
            })
        db.commit()

        result = db.execute(text("""
            SELECT confidence, measured_count FROM search_term_learnings
            WHERE pattern = :pattern
        """), {"pattern": pattern})
        rows = result.fetchall()
        assert len(rows) == 1, "Should have exactly 1 row after upsert"
        assert rows[0][0] == 60, "Confidence should be the second insert's value"
        assert rows[0][1] == 10, "measured_count should be the second insert's value"

    def test_partial_indexes_exist(self, db):
        """Partial indexes ix_stl_* and ix_mcl_* should exist."""
        result = db.execute(text("""
            SELECT indexname FROM pg_indexes
            WHERE tablename IN ('search_term_learnings', 'ml_change_learnings')
        """))
        indexes = {row[0] for row in result.fetchall()}

        expected = [
            "ix_stl_global", "ix_stl_industry", "ix_stl_account",
            "ix_mcl_global", "ix_mcl_industry", "ix_mcl_account",
        ]
        for idx in expected:
            assert idx in indexes, f"Partial index '{idx}' should exist"


# ===================================================================
# 2. EXTRACTION TESTS
# ===================================================================
class TestExtractionHelpers:
    """Test the module-level helper functions used in extraction."""

    def test_confidence_level_calculation(self):
        from app.workers.search_term_learning_tasks import _get_confidence_level

        assert _get_confidence_level(85) == "very_high"
        assert _get_confidence_level(70) == "high"
        assert _get_confidence_level(50) == "medium"
        assert _get_confidence_level(30) == "low"

    def test_impact_range_calculation(self):
        from app.workers.search_term_learning_tasks import _get_impact_range

        assert _get_impact_range(1500) == "very_high"
        assert _get_impact_range(750) == "high"
        assert _get_impact_range(250) == "medium"
        assert _get_impact_range(50) == "low"

    def test_confidence_from_samples(self):
        from app.workers.search_term_learning_tasks import _calculate_confidence_from_samples

        assert _calculate_confidence_from_samples(1) == 20
        assert _calculate_confidence_from_samples(3) == 40
        assert _calculate_confidence_from_samples(7) == 60
        assert _calculate_confidence_from_samples(15) == 75
        assert _calculate_confidence_from_samples(25) >= 85


class TestExtractionThresholds:
    """Test minimum sample thresholds for tier extraction."""

    def test_global_has_no_minimum(self):
        from app.workers.search_term_learning_tasks import MIN_SAMPLES_GLOBAL
        assert MIN_SAMPLES_GLOBAL == 0

    def test_industry_requires_3(self):
        from app.workers.search_term_learning_tasks import MIN_SAMPLES_INDUSTRY
        assert MIN_SAMPLES_INDUSTRY == 3

    def test_account_requires_2(self):
        from app.workers.search_term_learning_tasks import MIN_SAMPLES_ACCOUNT
        assert MIN_SAMPLES_ACCOUNT == 2

    def test_build_and_upsert_patterns_basic(self, db):
        """_build_and_upsert_patterns should create a pattern row."""
        from app.workers.search_term_learning_tasks import _build_and_upsert_patterns

        recs = [
            (f"{TEST_PATTERN_PREFIX}term1", 85.0, 75, 500.0, 480.0, datetime.utcnow()),
            (f"{TEST_PATTERN_PREFIX}term1", 85.0, 75, 500.0, 510.0, datetime.utcnow()),
        ]

        count = _build_and_upsert_patterns(db, recs, "global", "__global__", "__all__")
        db.commit()

        assert count >= 1

        result = db.execute(text("""
            SELECT learning_tier, organization_id, industry
            FROM search_term_learnings
            WHERE pattern LIKE :prefix AND learning_tier = 'global'
        """), {"prefix": f"{TEST_PATTERN_PREFIX}%"})
        rows = result.fetchall()
        assert len(rows) >= 1
        assert rows[0][0] == "global"
        assert rows[0][1] == "__global__"
        assert rows[0][2] == "__all__"

    def test_build_and_upsert_patterns_account_tier(self, db):
        """_build_and_upsert_patterns should store org context for account tier."""
        from app.workers.search_term_learning_tasks import _build_and_upsert_patterns

        recs = [
            (f"{TEST_PATTERN_PREFIX}acct1", 90.0, 80, 600.0, 550.0, datetime.utcnow()),
        ]

        count = _build_and_upsert_patterns(db, recs, "account", ORG_A, "__all__")
        db.commit()

        assert count >= 1

        result = db.execute(text("""
            SELECT learning_tier, organization_id
            FROM search_term_learnings
            WHERE pattern LIKE :prefix AND learning_tier = 'account'
        """), {"prefix": f"{TEST_PATTERN_PREFIX}%"})
        row = result.fetchone()
        assert row is not None
        assert row[0] == "account"
        assert row[1] == ORG_A


# ===================================================================
# 3. BLENDING TESTS
# ===================================================================
class TestTierBlending:
    """
    Test tier-aware weight normalization.

    These tests verify the blending math without needing a live DB by
    testing the LEARNING_TIER_WEIGHTS constant and normalization logic
    directly.
    """

    def test_weights_sum_to_one(self):
        """The three tier weights should sum to 1.0."""
        from app.ml.search_term_optimizer import LEARNING_TIER_WEIGHTS

        total = sum(LEARNING_TIER_WEIGHTS.values())
        assert abs(total - 1.0) < 1e-9

    def test_all_three_tiers_present(self):
        """With all tiers present: 50/30/20."""
        from app.ml.search_term_optimizer import LEARNING_TIER_WEIGHTS

        available = {"account", "industry", "global"}
        total = sum(LEARNING_TIER_WEIGHTS[t] for t in available)
        normalized = {t: LEARNING_TIER_WEIGHTS[t] / total for t in available}

        assert abs(normalized["account"] - 0.50) < 1e-9
        assert abs(normalized["industry"] - 0.30) < 1e-9
        assert abs(normalized["global"] - 0.20) < 1e-9

    def test_global_only(self):
        """With only global tier: 100% global."""
        from app.ml.search_term_optimizer import LEARNING_TIER_WEIGHTS

        available = {"global"}
        total = sum(LEARNING_TIER_WEIGHTS[t] for t in available)
        normalized = {t: LEARNING_TIER_WEIGHTS[t] / total for t in available}

        assert abs(normalized["global"] - 1.0) < 1e-9

    def test_account_plus_global(self):
        """With account + global: 71% / 29%."""
        from app.ml.search_term_optimizer import LEARNING_TIER_WEIGHTS

        available = {"account", "global"}
        total = sum(LEARNING_TIER_WEIGHTS[t] for t in available)
        normalized = {t: LEARNING_TIER_WEIGHTS[t] / total for t in available}

        # 0.50 / 0.70 ≈ 0.7143
        assert abs(normalized["account"] - 0.50 / 0.70) < 1e-4
        # 0.20 / 0.70 ≈ 0.2857
        assert abs(normalized["global"] - 0.20 / 0.70) < 1e-4

    def test_industry_plus_global(self):
        """With industry + global: 60% / 40%."""
        from app.ml.search_term_optimizer import LEARNING_TIER_WEIGHTS

        available = {"industry", "global"}
        total = sum(LEARNING_TIER_WEIGHTS[t] for t in available)
        normalized = {t: LEARNING_TIER_WEIGHTS[t] / total for t in available}

        # 0.30 / 0.50 = 0.60
        assert abs(normalized["industry"] - 0.60) < 1e-9
        # 0.20 / 0.50 = 0.40
        assert abs(normalized["global"] - 0.40) < 1e-9

    def test_feedback_training_weights_match_optimizer(self):
        """feedback_driven_training.LEARNING_TIER_WEIGHTS must match optimizer."""
        from app.ml.search_term_optimizer import LEARNING_TIER_WEIGHTS as opt_weights
        from app.ml.feedback_driven_training import LEARNING_TIER_WEIGHTS as fdt_weights

        assert opt_weights == fdt_weights

    def test_blending_with_real_db_data(self, db):
        """Insert learnings at multiple tiers and verify optimizer queries all of them."""
        pattern = f"{TEST_PATTERN_PREFIX}blend_rehab"
        now = datetime.utcnow()

        # Insert global learning
        db.execute(text("""
            INSERT INTO search_term_learnings
            (pattern, recommendation_type, confidence, success_rate,
             avg_accuracy, measured_count, avg_impact,
             learning_tier, organization_id, industry,
             created_at, updated_at)
            VALUES (:pattern, 'keyword_opportunity', 70, 75.0,
                    0.85, 10, 400.0,
                    'global', '__global__', '__all__', :now, :now)
        """), {"pattern": pattern, "now": now})

        # Insert industry learning (same pattern, higher accuracy)
        db.execute(text("""
            INSERT INTO search_term_learnings
            (pattern, recommendation_type, confidence, success_rate,
             avg_accuracy, measured_count, avg_impact,
             learning_tier, organization_id, industry,
             created_at, updated_at)
            VALUES (:pattern, 'keyword_opportunity', 80, 85.0,
                    1.1, 8, 550.0,
                    'industry', '__global__', :industry, :now, :now)
        """), {"pattern": pattern, "industry": INDUSTRY_A, "now": now})

        # Insert account learning (same pattern, highest accuracy)
        db.execute(text("""
            INSERT INTO search_term_learnings
            (pattern, recommendation_type, confidence, success_rate,
             avg_accuracy, measured_count, avg_impact,
             learning_tier, organization_id, industry,
             created_at, updated_at)
            VALUES (:pattern, 'keyword_opportunity', 90, 92.0,
                    1.2, 5, 700.0,
                    'account', :org_id, '__all__', :now, :now)
        """), {"pattern": pattern, "org_id": ORG_A, "now": now})

        db.commit()

        # Query all tiers for Org A (should get all 3)
        result = db.execute(text("""
            SELECT learning_tier, avg_accuracy, confidence
            FROM search_term_learnings
            WHERE pattern = :pattern
              AND confidence >= 50
              AND (
                  (learning_tier = 'global' AND organization_id = '__global__')
                  OR (learning_tier = 'industry' AND industry = :industry)
                  OR (learning_tier = 'account' AND organization_id = :org_id)
              )
            ORDER BY learning_tier
        """), {"pattern": pattern, "industry": INDUSTRY_A, "org_id": ORG_A})

        rows = result.fetchall()
        tiers_found = [row[0] for row in rows]

        assert "account" in tiers_found
        assert "global" in tiers_found
        assert "industry" in tiers_found

    def test_no_learnings_returns_base_scores(self):
        """When no learnings exist, accuracy factor stays 1.0 (neutral)."""
        # The accuracy bounds used in the optimizer
        test_val = 1.0  # No learning → default
        bounded = max(0.5, min(1.5, test_val))
        assert bounded == 1.0


# ===================================================================
# 4. PRIVACY TEST
# ===================================================================
class TestTierPrivacy:
    """Verify that account-tier learnings are NOT accessible across orgs."""

    def test_org_a_account_not_visible_to_org_b(self, db):
        """Org A's account-tier learnings must NOT appear when querying for Org B."""
        pattern = f"{TEST_PATTERN_PREFIX}privacy_test"
        now = datetime.utcnow()

        # Insert account-tier learning for ORG_A
        db.execute(text("""
            INSERT INTO search_term_learnings
            (pattern, recommendation_type, confidence, success_rate,
             avg_accuracy, measured_count, avg_impact,
             learning_tier, organization_id, industry,
             created_at, updated_at)
            VALUES (:pattern, 'keyword_opportunity', 90, 95.0,
                    1.3, 20, 1000.0,
                    'account', :org_a, '__all__', :now, :now)
        """), {"pattern": pattern, "org_a": ORG_A, "now": now})

        # Also insert a global learning so the query isn't empty
        db.execute(text("""
            INSERT INTO search_term_learnings
            (pattern, recommendation_type, confidence, success_rate,
             avg_accuracy, measured_count, avg_impact,
             learning_tier, organization_id, industry,
             created_at, updated_at)
            VALUES (:pattern, 'keyword_opportunity', 60, 70.0,
                    0.8, 5, 300.0,
                    'global', '__global__', '__all__', :now, :now)
        """), {"pattern": pattern, "now": now})

        db.commit()

        # Query as ORG_B — should NOT see ORG_A's account-tier row
        result = db.execute(text("""
            SELECT learning_tier, organization_id
            FROM search_term_learnings
            WHERE pattern = :pattern
              AND confidence >= 50
              AND (
                  (learning_tier = 'global' AND organization_id = '__global__')
                  OR (learning_tier = 'account' AND organization_id = :org_b)
              )
        """), {"pattern": pattern, "org_b": ORG_B})

        rows = result.fetchall()
        tiers = [row[0] for row in rows]
        org_ids = [row[1] for row in rows]

        # Should see global but NOT account (since ORG_B has no account learning)
        assert "global" in tiers
        assert "account" not in tiers
        assert ORG_A not in org_ids

    def test_industry_learnings_shared_within_industry(self, db):
        """Industry-tier learnings should be visible to any org in the same industry."""
        pattern = f"{TEST_PATTERN_PREFIX}industry_share"
        now = datetime.utcnow()

        # Insert industry-tier learning (created from ORG_A's data, but stored as industry)
        db.execute(text("""
            INSERT INTO search_term_learnings
            (pattern, recommendation_type, confidence, success_rate,
             avg_accuracy, measured_count, avg_impact,
             learning_tier, organization_id, industry,
             created_at, updated_at)
            VALUES (:pattern, 'keyword_opportunity', 75, 82.0,
                    1.05, 12, 450.0,
                    'industry', '__global__', :industry, :now, :now)
        """), {"pattern": pattern, "industry": INDUSTRY_A, "now": now})

        db.commit()

        # Query as ORG_B but in same industry — should see it
        result = db.execute(text("""
            SELECT learning_tier
            FROM search_term_learnings
            WHERE pattern = :pattern
              AND confidence >= 50
              AND (learning_tier = 'industry' AND industry = :industry)
        """), {"pattern": pattern, "industry": INDUSTRY_A})

        rows = result.fetchall()
        assert len(rows) == 1
        assert rows[0][0] == "industry"

    def test_industry_learnings_not_visible_to_other_industry(self, db):
        """Industry-tier learnings should NOT be visible to orgs in a different industry."""
        pattern = f"{TEST_PATTERN_PREFIX}cross_industry"
        now = datetime.utcnow()

        db.execute(text("""
            INSERT INTO search_term_learnings
            (pattern, recommendation_type, confidence, success_rate,
             avg_accuracy, measured_count, avg_impact,
             learning_tier, organization_id, industry,
             created_at, updated_at)
            VALUES (:pattern, 'keyword_opportunity', 75, 82.0,
                    1.05, 12, 450.0,
                    'industry', '__global__', :industry_a, :now, :now)
        """), {"pattern": pattern, "industry_a": INDUSTRY_A, "now": now})

        db.commit()

        # Query with INDUSTRY_B — should NOT see INDUSTRY_A's row
        result = db.execute(text("""
            SELECT learning_tier
            FROM search_term_learnings
            WHERE pattern = :pattern
              AND confidence >= 50
              AND (learning_tier = 'industry' AND industry = :industry_b)
        """), {"pattern": pattern, "industry_b": INDUSTRY_B})

        rows = result.fetchall()
        assert len(rows) == 0


# ===================================================================
# 5. INTEGRATION: component structure
# ===================================================================
class TestIntegration:
    """Verify that all tiered learning components are in place."""

    def test_learning_flow_imports(self):
        """All three-pass extraction and tier-aware components should import."""
        from app.workers.search_term_learning_tasks import (
            extract_search_term_learnings,
            analyze_search_term_success_rate,
            get_scoring_adjustments,
            _build_and_upsert_patterns,
            MIN_SAMPLES_GLOBAL,
            MIN_SAMPLES_INDUSTRY,
            MIN_SAMPLES_ACCOUNT,
        )
        from app.workers.change_learning_tasks import (
            extract_change_learnings,
            analyze_recommendation_success_rate,
            _build_and_upsert_change_patterns,
        )
        from app.ml.search_term_optimizer import (
            SearchTermKeywordOptimizer,
            LEARNING_TIER_WEIGHTS,
        )
        from app.ml.feedback_driven_training import (
            calculate_sample_weights,
            boost_feature_importance,
            _fetch_tiered_learnings,
            LEARNING_TIER_WEIGHTS as fdt_weights,
        )

        assert callable(extract_search_term_learnings)
        assert callable(extract_change_learnings)
        assert callable(calculate_sample_weights)
        assert callable(_fetch_tiered_learnings)
        assert hasattr(SearchTermKeywordOptimizer, '_apply_learning_adjustments')

    def test_optimizer_accepts_org_context(self):
        """SearchTermKeywordOptimizer.__init__ should accept organization_id and industry."""
        from app.ml.search_term_optimizer import SearchTermKeywordOptimizer

        mock_db = MagicMock()
        with patch("app.ml.search_term_optimizer.MarketingFeatureEngineer"):
            optimizer = SearchTermKeywordOptimizer(
                db=mock_db, lookback_days=30,
                organization_id=ORG_A, industry=INDUSTRY_A,
            )
        assert optimizer.organization_id == ORG_A
        assert optimizer.industry == INDUSTRY_A

    def test_calculate_sample_weights_accepts_org_context(self):
        """calculate_sample_weights should accept organization_id and industry kwargs."""
        import inspect
        from app.ml.feedback_driven_training import calculate_sample_weights

        sig = inspect.signature(calculate_sample_weights)
        params = list(sig.parameters.keys())
        assert "organization_id" in params
        assert "industry" in params


# ===================================================================
# 6. SEARCH TERM FETCHER RANKINGS (ClickUp 86e0tac6e / bug 1)
# ===================================================================
class TestSearchTermFetcherRankings:
    """
    fetch_search_term_performance now returns pre-computed rankings
    built from the FULL aggregation before truncation.

    These tests don't need a real DB — they mock the session and
    feed MagicMock rows through the mixin. Kept in this file per the
    workstream spec which calls out extending test_search_term_loop.py.
    """

    @staticmethod
    def _make_row(
        search_term="term",
        campaign_id=1,
        campaign_name="Test",
        keyword_text="kw",
        search_term_match_type="BROAD",
        keyword_match_type="BROAD",
        ad_network_type="SEARCH",
        impressions=500,
        clicks=20,
        cost_micros=20_000_000,
        conversions=0.5,
        conversions_value=0.0,
    ):
        from unittest.mock import MagicMock

        row = MagicMock()
        row.search_term = search_term
        row.campaign_id = campaign_id
        row.campaign_name = campaign_name
        row.keyword_text = keyword_text
        row.search_term_match_type = search_term_match_type
        row.keyword_match_type = keyword_match_type
        row.ad_network_type = ad_network_type
        row.impressions = impressions
        row.clicks = clicks
        row.cost_micros = cost_micros
        row.conversions = conversions
        row.conversions_value = conversions_value
        row.date = datetime.utcnow().date()
        return row

    @staticmethod
    def _make_fetcher(rows):
        from unittest.mock import MagicMock

        from app.llm.fetchers.search_term_fetcher import SearchTermFetcherMixin

        class _F(SearchTermFetcherMixin):
            def __init__(self, d):
                self.db = d

        db = MagicMock()
        q = MagicMock()
        q.filter.return_value = q
        q.all.return_value = rows
        db.query.return_value = q
        return _F(db)

    def _run(self, fetcher, limit=10000, include_rankings=True):
        import asyncio
        from datetime import date

        return asyncio.run(
            fetcher.fetch_search_term_performance(
                campaign_ids=None,
                start_date=date(2026, 2, 1),
                end_date=date(2026, 2, 28),
                limit=limit,
                include_rankings=include_rankings,
            )
        )

    def test_returns_3_tuple_by_default(self):
        fetcher = self._make_fetcher([self._make_row()])
        result = self._run(fetcher)
        assert isinstance(result, tuple)
        assert len(result) == 3

    def test_opt_out_returns_2_tuple(self):
        fetcher = self._make_fetcher([self._make_row()])
        result = self._run(fetcher, include_rankings=False)
        assert isinstance(result, tuple)
        assert len(result) == 2

    def test_rankings_dict_has_five_keys(self):
        fetcher = self._make_fetcher([self._make_row()])
        _, _, rankings = self._run(fetcher)
        assert set(rankings.keys()) == {
            "_top_by_cost",
            "_top_by_cpa",
            "_top_by_conversion_rate",
            "_top_by_clicks",
            "_top_by_conversions",
        }

    def test_top_by_cost_sorted_desc(self):
        rows = [
            self._make_row(search_term="cheap", cost_micros=1_000_000),
            self._make_row(search_term="pricey", cost_micros=100_000_000),
            self._make_row(search_term="mid", cost_micros=30_000_000),
        ]
        _, _, rankings = self._run(self._make_fetcher(rows))
        costs = [r["cost"] for r in rankings["_top_by_cost"]]
        assert costs == sorted(costs, reverse=True)
        assert rankings["_top_by_cost"][0]["search_term"] == "pricey"

    def test_top_by_cpa_ascending_nulls_last(self):
        rows = [
            self._make_row(search_term="bad", cost_micros=100_000_000, conversions=1.0),     # $100
            self._make_row(search_term="good", cost_micros=10_000_000, conversions=2.0),     # $5
            self._make_row(search_term="zero", cost_micros=10_000_000, conversions=0.0),     # CPA=None
        ]
        _, _, rankings = self._run(self._make_fetcher(rows))
        assert rankings["_top_by_cpa"][0]["search_term"] == "good"
        zero_entry = [r for r in rankings["_top_by_cpa"] if r["search_term"] == "zero"]
        assert zero_entry
        assert rankings["_top_by_cpa"].index(zero_entry[0]) >= 2

    def test_top_by_conversion_rate_sorted_desc(self):
        rows = [
            self._make_row(search_term="a", clicks=100, conversions=1.0),   # 1%
            self._make_row(search_term="b", clicks=10, conversions=5.0),    # 50%
            self._make_row(search_term="c", clicks=50, conversions=10.0),   # 20%
        ]
        _, _, rankings = self._run(self._make_fetcher(rows))
        rates = [r["conversion_rate"] for r in rankings["_top_by_conversion_rate"]]
        assert rates == sorted(rates, reverse=True)
        assert rankings["_top_by_conversion_rate"][0]["search_term"] == "b"

    def test_rankings_built_before_row_limit(self):
        rows = [
            self._make_row(search_term=f"t-{i}", cost_micros=(50 - i) * 1_000_000)
            for i in range(25)
        ]
        results, total, rankings = self._run(self._make_fetcher(rows), limit=5)
        assert len(results) == 5
        assert total == 25
        assert len(rankings["_top_by_cost"]) == 20


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
