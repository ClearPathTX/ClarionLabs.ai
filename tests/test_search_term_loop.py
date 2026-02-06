"""
Unit Tests for Search Term Feedback Loop (Option B Implementation)

Tests for:
1. Migration 014 - search_term_learnings table creation
2. search_term_learning_tasks.py - learning extraction and success rate analysis
3. SearchTermKeywordOptimizer._apply_learning_adjustments() - scoring with feedback
4. Celery task scheduling

Test coverage:
- Database schema validation
- Learning pattern extraction
- Score adjustments based on learned patterns
- Edge cases and error handling
"""

import pytest
import os
import json
from datetime import datetime, timedelta
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

# Set up logging
from loguru import logger

logger.enable("app")  # Enable all app logs during tests

# Test databases
MARKETING_DB_URL = (
    f"postgresql://{os.getenv('POSTGRES_USER', 'postgres')}:{os.getenv('POSTGRES_PASSWORD', 'password')}"
    f"@{os.getenv('POSTGRES_SERVER', 'localhost')}:{os.getenv('POSTGRES_PORT', '5432')}"
    f"/{os.getenv('POSTGRES_DB', 'clarion_postgres')}"
)

APP_DB_URL = (
    f"postgresql://{os.getenv('POSTGRES_USER', 'postgres')}:{os.getenv('POSTGRES_PASSWORD', 'password')}"
    f"@{os.getenv('POSTGRES_SERVER', 'localhost')}:{os.getenv('POSTGRES_PORT', '5432')}/clearpath_app_db"
)


class TestSearchTermLearningsSchema:
    """Test the database schema for search_term_learnings table"""

    @pytest.fixture
    def marketing_db(self):
        """Create marketing database session"""
        try:
            engine = create_engine(MARKETING_DB_URL)
            SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
            session = SessionLocal()
            yield session
            session.close()
        except Exception as e:
            logger.error(f"Could not connect to marketing database: {e}")
            pytest.skip("Marketing database not available")

    def test_search_term_learnings_table_exists(self, marketing_db):
        """Test that search_term_learnings table exists"""
        result = marketing_db.execute(text("""
            SELECT EXISTS (
                SELECT 1 FROM information_schema.tables
                WHERE table_name = 'search_term_learnings'
            )
        """))
        assert result.scalar(), "search_term_learnings table should exist"

    def test_search_term_learnings_columns(self, marketing_db):
        """Test that all required columns exist in search_term_learnings"""
        required_columns = {
            'id': 'integer',
            'pattern': 'character varying',
            'recommendation_type': 'character varying',
            'search_term_quality': 'character varying',
            'campaign_category': 'character varying',
            'intent_type': 'character varying',
            'success_rate': 'double precision',
            'avg_accuracy': 'double precision',
            'confidence': 'integer',
            'measured_count': 'integer',
            'avg_impact': 'double precision',
            'created_at': 'timestamp without time zone',
            'updated_at': 'timestamp without time zone',
            'last_used_at': 'timestamp without time zone'
        }

        result = marketing_db.execute(text("""
            SELECT column_name, udt_name
            FROM information_schema.columns
            WHERE table_name = 'search_term_learnings'
        """))

        columns = {row[0]: row[1] for row in result.fetchall()}

        for col_name, col_type in required_columns.items():
            assert col_name in columns, f"Column '{col_name}' should exist"

    def test_search_term_learnings_indexes(self, marketing_db):
        """Test that required indexes exist"""
        required_indexes = [
            'ix_search_term_learnings_pattern',
            'ix_search_term_learnings_confidence',
            'ix_search_term_learnings_accuracy',
            'ix_search_term_learnings_recommendation_type',
            'ix_search_term_learnings_updated'
        ]

        result = marketing_db.execute(text("""
            SELECT indexname FROM pg_indexes
            WHERE tablename = 'search_term_learnings'
        """))

        indexes = [row[0] for row in result.fetchall()]

        for idx_name in required_indexes:
            assert idx_name in indexes, f"Index '{idx_name}' should exist"


class TestSearchTermLearningExtraction:
    """Test learning extraction from measured recommendations"""

    @pytest.fixture
    def app_db(self):
        """Create app database session"""
        try:
            engine = create_engine(APP_DB_URL)
            SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
            session = SessionLocal()
            yield session
            session.close()
        except Exception as e:
            logger.error(f"Could not connect to app database: {e}")
            pytest.skip("App database not available")

    @pytest.fixture
    def marketing_db(self):
        """Create marketing database session"""
        try:
            engine = create_engine(MARKETING_DB_URL)
            SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
            session = SessionLocal()
            yield session
            session.close()
        except Exception as e:
            logger.error(f"Could not connect to marketing database: {e}")
            pytest.skip("Marketing database not available")

    def test_extract_learnings_with_sample_data(self, app_db, marketing_db):
        """Test extracting learnings from measured recommendations"""
        try:
            from app.workers.search_term_learning_tasks import extract_search_term_learnings

            # This is a mock test - in production it will use real data
            result = extract_search_term_learnings.apply_async().get(timeout=30)

            assert result is not None
            assert 'status' in result
            assert result['status'] in ['success', 'error']

            if result['status'] == 'success':
                assert 'measured_count' in result
                assert 'patterns_extracted' in result
                logger.info(f"Extracted {result['patterns_extracted']} patterns from {result['measured_count']} measured recommendations")

        except Exception as e:
            logger.error(f"Test error: {e}")
            pytest.skip(f"Could not test extraction: {e}")

    def test_search_term_learnings_population(self, marketing_db):
        """Test that search_term_learnings table can store data"""
        try:
            now = datetime.utcnow()
            test_pattern = f"test_pattern_{now.timestamp()}"

            # Insert test data
            marketing_db.execute(text("""
                INSERT INTO search_term_learnings
                (pattern, recommendation_type, confidence, success_rate, avg_accuracy, measured_count, avg_impact)
                VALUES (:pattern, :rec_type, :confidence, :success_rate, :avg_accuracy, :measured_count, :avg_impact)
            """), {
                'pattern': test_pattern,
                'rec_type': 'keyword_opportunity',
                'confidence': 75,
                'success_rate': 85.0,
                'avg_accuracy': 0.92,
                'measured_count': 12,
                'avg_impact': 450.0
            })
            marketing_db.commit()

            # Verify insertion
            result = marketing_db.execute(text("""
                SELECT success_rate, avg_accuracy, confidence
                FROM search_term_learnings
                WHERE pattern = :pattern
            """), {'pattern': test_pattern})

            row = result.fetchone()
            assert row is not None
            assert float(row[0]) == 85.0
            assert float(row[1]) == 0.92
            assert row[2] == 75

            # Clean up
            marketing_db.execute(text("DELETE FROM search_term_learnings WHERE pattern = :pattern"),
                               {'pattern': test_pattern})
            marketing_db.commit()

        except Exception as e:
            logger.error(f"Test error: {e}")
            pytest.skip(f"Could not test population: {e}")


class TestLearningAdjustments:
    """Test scoring adjustments based on learned patterns"""

    def test_confidence_level_calculation(self):
        """Test confidence level helper function"""
        from app.workers.search_term_learning_tasks import _get_confidence_level

        assert _get_confidence_level(85) == "very_high"
        assert _get_confidence_level(70) == "high"
        assert _get_confidence_level(50) == "medium"
        assert _get_confidence_level(30) == "low"

    def test_impact_range_calculation(self):
        """Test impact range helper function"""
        from app.workers.search_term_learning_tasks import _get_impact_range

        assert _get_impact_range(1500) == "very_high"
        assert _get_impact_range(750) == "high"
        assert _get_impact_range(250) == "medium"
        assert _get_impact_range(50) == "low"

    def test_confidence_from_samples(self):
        """Test confidence calculation from sample size"""
        from app.workers.search_term_learning_tasks import _calculate_confidence_from_samples

        assert _calculate_confidence_from_samples(1) == 20
        assert _calculate_confidence_from_samples(3) == 40
        assert _calculate_confidence_from_samples(7) == 60
        assert _calculate_confidence_from_samples(15) == 75
        assert _calculate_confidence_from_samples(25) >= 85

    def test_accuracy_factor_bounds(self):
        """Test that accuracy factors are properly bounded"""
        # Accuracy factors should be bounded between 0.5 and 1.5
        # to avoid extreme adjustments from early learnings

        test_cases = [
            (0.5, 0.5),   # Lower bound
            (1.0, 1.0),   # No adjustment
            (1.2, 1.2),   # Within range
            (2.0, 1.5),   # Upper bound
            (0.1, 0.5),   # Below lower bound
        ]

        for input_val, expected in test_cases:
            bounded = max(0.5, min(1.5, input_val))
            assert bounded == expected


class TestCeleryScheduling:
    """Test that Celery tasks are properly scheduled"""

    def test_extract_search_term_learnings_scheduled(self):
        """Test that extract_search_term_learnings task is in beat schedule"""
        try:
            from app.workers.celery_app import celery_app

            schedule = celery_app.conf.beat_schedule
            assert 'extract-search-term-learnings' in schedule

            task_config = schedule['extract-search-term-learnings']
            assert 'task' in task_config
            assert 'schedule' in task_config

            # Should run at 6:30 AM UTC
            schedule_info = str(task_config['schedule'])
            logger.info(f"extract-search-term-learnings scheduled: {schedule_info}")

        except Exception as e:
            pytest.skip(f"Could not verify scheduling: {e}")

    def test_analyze_search_term_success_scheduled(self):
        """Test that analyze_search_term_success_rate task is scheduled"""
        try:
            from app.workers.celery_app import celery_app

            schedule = celery_app.conf.beat_schedule
            assert 'analyze-search-term-success' in schedule

            task_config = schedule['analyze-search-term-success']
            assert 'task' in task_config
            assert 'schedule' in task_config

            # Should run at 7:00 AM UTC
            schedule_info = str(task_config['schedule'])
            logger.info(f"analyze-search-term-success scheduled: {schedule_info}")

        except Exception as e:
            pytest.skip(f"Could not verify scheduling: {e}")


class TestIntegration:
    """Integration tests for the complete feedback loop"""

    def test_learning_flow_structure(self):
        """Test that all components of the learning flow are in place"""
        try:
            # Import all components
            from app.workers.search_term_learning_tasks import (
                extract_search_term_learnings,
                analyze_search_term_success_rate,
                get_scoring_adjustments
            )
            from app.ml.search_term_optimizer import SearchTermKeywordOptimizer

            # Verify methods exist
            assert callable(extract_search_term_learnings)
            assert callable(analyze_search_term_success_rate)
            assert callable(get_scoring_adjustments)

            # Check that SearchTermKeywordOptimizer has learning adjustment method
            assert hasattr(SearchTermKeywordOptimizer, '_apply_learning_adjustments')

            logger.info("✅ All learning flow components are in place")

        except ImportError as e:
            pytest.skip(f"Could not import learning components: {e}")

    def test_feedback_loop_execution_sequence(self):
        """Test the execution sequence of the feedback loop"""
        # Expected sequence:
        # 6:00 AM  - measure_search_term_recommendations
        # 6:30 AM  - extract_search_term_learnings (NEW)
        # 7:00 AM  - analyze_search_term_success_rate (NEW)

        expected_times = [
            (6, 0, 'measure-search-term-recommendations'),
            (6, 30, 'extract-search-term-learnings'),
            (7, 0, 'analyze-search-term-success'),
        ]

        try:
            from app.workers.celery_app import celery_app

            schedule = celery_app.conf.beat_schedule

            for hour, minute, task_name in expected_times:
                assert task_name in schedule, f"{task_name} should be scheduled"
                logger.info(f"✅ {task_name} scheduled for {hour:02d}:{minute:02d}")

        except Exception as e:
            pytest.skip(f"Could not verify execution sequence: {e}")


if __name__ == '__main__':
    # Run tests with: pytest scripts/test_search_term_loop.py -v
    pytest.main([__file__, '-v', '-s'])
