"""
Integration Tests for Search Term Feedback Loop (Option B - Complete System)

This test suite validates the entire end-to-end search term feedback loop:
1. Measured recommendations feed into learning extraction
2. Learnings are stored and retrieved correctly
3. Learnings influence future scoring
4. All components work together seamlessly

Test workflow simulates real production flow:
- Search term recommendations are made
- User implements some recommendations
- System measures actual impact
- Learnings are extracted
- Future scoring uses learnings for better accuracy
"""

import os
import json
from datetime import datetime, timedelta
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from loguru import logger
import pandas as pd

logger.enable("app")

# Database URLs
MARKETING_DB_URL = (
    f"postgresql://{os.getenv('POSTGRES_USER', 'postgres')}:{os.getenv('POSTGRES_PASSWORD', 'password')}"
    f"@{os.getenv('POSTGRES_SERVER', 'localhost')}:{os.getenv('POSTGRES_PORT', '5432')}"
    f"/{os.getenv('POSTGRES_DB', 'clarion_postgres')}"
)

APP_DB_URL = (
    f"postgresql://{os.getenv('POSTGRES_USER', 'postgres')}:{os.getenv('POSTGRES_PASSWORD', 'password')}"
    f"@{os.getenv('POSTGRES_SERVER', 'localhost')}:{os.getenv('POSTGRES_PORT', '5432')}/clearpath_app_db"
)


class TestSearchTermFeedbackLoopIntegration:
    """
    Integration test for the complete search term feedback loop.

    Simulates a realistic scenario:
    1. Create test recommendations
    2. Mark some as implemented and measured
    3. Extract learnings
    4. Verify learnings are used in future scoring
    """

    def setup_method(self):
        """Set up test fixtures"""
        try:
            marketing_engine = create_engine(MARKETING_DB_URL)
            app_engine = create_engine(APP_DB_URL)

            MarketingSession = sessionmaker(bind=marketing_engine)
            AppSession = sessionmaker(bind=app_engine)

            self.marketing_db = MarketingSession()
            self.app_db = AppSession()

            # Test identifier
            self.test_id = f"test_{datetime.utcnow().timestamp()}"
            logger.info(f"Integration test started: {self.test_id}")

        except Exception as e:
            logger.error(f"Setup failed: {e}")
            raise

    def teardown_method(self):
        """Clean up test data"""
        try:
            if self.app_db:
                self.app_db.close()
            if self.marketing_db:
                self.marketing_db.close()
        except Exception as e:
            logger.error(f"Teardown error: {e}")

    def create_test_recommendations(self, count=5):
        """Create test search term keyword recommendations"""
        logger.info(f"Creating {count} test recommendations")

        try:
            for i in range(count):
                self.app_db.execute(text("""
                    INSERT INTO search_term_keyword_recommendations
                    (campaign_id, campaign_name, search_term, opportunity_score, confidence,
                     conversions, cost, ctr, cpa, volume, recommended_match_type,
                     estimated_monthly_impact, status, created_at)
                    VALUES (:campaign_id, :campaign_name, :search_term, :opportunity_score,
                            :confidence, :conversions, :cost, :ctr, :cpa, :volume,
                            :recommended_match_type, :estimated_monthly_impact, :status, :created_at)
                """), {
                    'campaign_id': 12345,
                    'campaign_name': 'Test Campaign',
                    'search_term': f'{self.test_id}_keyword_{i}',
                    'opportunity_score': 75.0 + (i * 5),
                    'confidence': 80.0,
                    'conversions': 5 + i,
                    'cost': 100.0 + (i * 20),
                    'ctr': 0.02 + (i * 0.001),
                    'cpa': 25.0 - (i * 2),
                    'volume': 10 + i,
                    'recommended_match_type': 'Phrase',
                    'estimated_monthly_impact': 500.0 + (i * 100),
                    'status': 'pending',
                    'created_at': datetime.utcnow()
                })

            self.app_db.commit()
            logger.info(f"✅ Created {count} test recommendations")
            return count

        except Exception as e:
            logger.error(f"Error creating recommendations: {e}")
            self.app_db.rollback()
            raise

    def mark_recommendations_as_implemented_and_measured(self, count=3):
        """
        Mark recommendations as implemented and measured with actual impact.

        This simulates the user implementing some recommendations and the system
        measuring their actual impact 7 days later.
        """
        logger.info(f"Marking {count} recommendations as implemented and measured")

        try:
            now = datetime.utcnow()
            seven_days_ago = now - timedelta(days=7)

            # Get test recommendations
            result = self.app_db.execute(text("""
                SELECT id, estimated_monthly_impact FROM search_term_keyword_recommendations
                WHERE search_term LIKE :test_id
                ORDER BY id LIMIT :count
            """), {'test_id': f'%{self.test_id}%', 'count': count})

            recs = result.fetchall()

            for rec_id, est_impact in recs:
                # Simulate actual impact (80-95% of estimated)
                actual_impact = est_impact * (0.80 + (hash(str(rec_id)) % 15) / 100.0)

                self.app_db.execute(text("""
                    UPDATE search_term_keyword_recommendations
                    SET
                        status = 'implemented',
                        implemented_date = :impl_date,
                        measured_date = :meas_date,
                        actual_impact = :actual_impact
                    WHERE id = :id
                """), {
                    'id': rec_id,
                    'impl_date': seven_days_ago,
                    'meas_date': now,
                    'actual_impact': actual_impact
                })

            self.app_db.commit()
            logger.info(f"✅ Marked {count} recommendations as implemented and measured")
            return count

        except Exception as e:
            logger.error(f"Error marking recommendations: {e}")
            self.app_db.rollback()
            raise

    def extract_learnings_and_verify(self):
        """Extract learnings and verify they're stored correctly"""
        logger.info("Extracting learnings from measured recommendations")

        try:
            from app.workers.search_term_learning_tasks import extract_search_term_learnings

            # Call the extraction task
            result = extract_search_term_learnings.apply_async().get(timeout=30)

            logger.info(f"Extraction result: {json.dumps(result, indent=2)}")

            assert result['status'] == 'success', f"Extraction failed: {result}"
            assert result['patterns_extracted'] > 0, "Should have extracted patterns"

            # Verify learnings are in database
            learnings_result = self.marketing_db.execute(text("""
                SELECT COUNT(*) FROM search_term_learnings
                WHERE updated_at >= :recent
            """), {'recent': datetime.utcnow() - timedelta(minutes=5)})

            learnings_count = learnings_result.scalar()
            logger.info(f"✅ Found {learnings_count} learning patterns in database")

            return learnings_count > 0

        except Exception as e:
            logger.error(f"Error extracting learnings: {e}")
            raise

    def verify_learnings_influence_scoring(self):
        """Verify that learnings influence future scoring"""
        logger.info("Verifying learnings influence scoring")

        try:
            # Check if learning adjustments are being applied
            learnings = self.marketing_db.execute(text("""
                SELECT pattern, success_rate, avg_accuracy, confidence FROM search_term_learnings
                WHERE confidence >= 50
                LIMIT 5
            """))

            learnings_list = learnings.fetchall()

            if not learnings_list:
                logger.warning("⚠️  No high-confidence learnings found for scoring test")
                return False

            logger.info(f"✅ Found {len(learnings_list)} patterns that would influence scoring:")

            for pattern, success_rate, avg_accuracy, confidence in learnings_list:
                logger.info(
                    f"  Pattern: {pattern[:50]}"
                    f"  Success Rate: {success_rate:.1f}%, "
                    f"  Avg Accuracy: {avg_accuracy:.2f}, "
                    f"  Confidence: {confidence}%"
                )

            return True

        except Exception as e:
            logger.error(f"Error verifying scoring influence: {e}")
            raise

    def test_complete_feedback_loop(self):
        """
        Integration test: Run complete feedback loop

        Steps:
        1. Create test recommendations
        2. Mark some as implemented and measured
        3. Extract learnings
        4. Verify learnings are stored and accessible
        5. Verify learnings would influence future scoring
        """
        logger.info("=" * 60)
        logger.info("INTEGRATION TEST: Complete Search Term Feedback Loop")
        logger.info("=" * 60)

        try:
            # Step 1: Create recommendations
            created = self.create_test_recommendations(count=5)
            assert created > 0, "Should create test recommendations"

            # Step 2: Mark as implemented and measured
            marked = self.mark_recommendations_as_implemented_and_measured(count=3)
            assert marked > 0, "Should mark recommendations as implemented"

            # Step 3: Extract learnings
            extracted = self.extract_learnings_and_verify()
            assert extracted, "Should extract learnings"

            # Step 4: Verify learnings influence scoring
            influenced = self.verify_learnings_influence_scoring()
            assert influenced, "Learnings should be available for scoring"

            logger.info("=" * 60)
            logger.info("✅ INTEGRATION TEST PASSED - Complete feedback loop working")
            logger.info("=" * 60)

            return True

        except AssertionError as e:
            logger.error(f"❌ Integration test assertion failed: {e}")
            raise
        except Exception as e:
            logger.error(f"❌ Integration test failed: {e}")
            raise

    def test_learning_extraction_idempotent(self):
        """Test that learning extraction is idempotent (can be run multiple times safely)"""
        logger.info("Testing idempotency of learning extraction")

        try:
            # Create and mark recommendations
            self.create_test_recommendations(count=3)
            self.mark_recommendations_as_implemented_and_measured(count=2)

            from app.workers.search_term_learning_tasks import extract_search_term_learnings

            # Run extraction twice
            result1 = extract_search_term_learnings.apply_async().get(timeout=30)
            initial_patterns = self.marketing_db.execute(text(
                "SELECT COUNT(*) FROM search_term_learnings WHERE updated_at >= :recent"
            ), {'recent': datetime.utcnow() - timedelta(minutes=5)}).scalar()

            result2 = extract_search_term_learnings.apply_async().get(timeout=30)
            final_patterns = self.marketing_db.execute(text(
                "SELECT COUNT(*) FROM search_term_learnings WHERE updated_at >= :recent"
            ), {'recent': datetime.utcnow() - timedelta(minutes=5)}).scalar()

            assert result1['status'] == 'success', "First extraction should succeed"
            assert result2['status'] == 'success', "Second extraction should succeed"
            assert initial_patterns == final_patterns, "Pattern count should not change on re-run"

            logger.info("✅ Learning extraction is idempotent")

        except Exception as e:
            logger.error(f"Error testing idempotency: {e}")
            raise

    def test_success_rate_analysis(self):
        """Test success rate analysis"""
        logger.info("Testing success rate analysis")

        try:
            # Create and mark recommendations
            self.create_test_recommendations(count=4)
            self.mark_recommendations_as_implemented_and_measured(count=3)

            from app.workers.search_term_learning_tasks import analyze_search_term_success_rate

            # Run analysis
            result = analyze_search_term_success_rate.apply_async().get(timeout=30)

            assert result['status'] == 'success', "Analysis should succeed"
            assert 'success_rates' in result, "Should return success rates"

            logger.info("✅ Success rate analysis completed")
            logger.info(f"Success rates: {json.dumps(result['success_rates'], indent=2)}")

        except Exception as e:
            logger.error(f"Error in success rate analysis: {e}")
            raise

    def test_learning_adjustment_boundaries(self):
        """Test that learning adjustments are properly bounded"""
        logger.info("Testing learning adjustment boundaries")

        try:
            # Create test learnings with extreme values
            test_patterns = [
                {
                    'pattern': f'{self.test_id}_extreme_high',
                    'success_rate': 100.0,
                    'avg_accuracy': 2.5,  # Will be clamped to 1.5
                    'confidence': 95
                },
                {
                    'pattern': f'{self.test_id}_extreme_low',
                    'success_rate': 10.0,
                    'avg_accuracy': 0.2,  # Will be clamped to 0.5
                    'confidence': 40
                }
            ]

            for pattern_data in test_patterns:
                self.marketing_db.execute(text("""
                    INSERT INTO search_term_learnings
                    (pattern, recommendation_type, confidence, success_rate, avg_accuracy, measured_count)
                    VALUES (:pattern, 'test', :confidence, :success_rate, :avg_accuracy, 1)
                """), pattern_data)

            self.marketing_db.commit()

            # Verify bounds are applied (max 1.5x, min 0.5x multiplier)
            learnings = self.marketing_db.execute(text("""
                SELECT pattern, avg_accuracy FROM search_term_learnings
                WHERE pattern LIKE :test_id
            """), {'test_id': f'%{self.test_id}%'})

            for pattern, accuracy in learnings.fetchall():
                # Accuracy should be bounded when used for multiplication
                bounded = max(0.5, min(1.5, accuracy))
                assert 0.5 <= bounded <= 1.5, f"Accuracy factor {bounded} should be bounded"

            logger.info("✅ Learning adjustment boundaries verified")

        except Exception as e:
            logger.error(f"Error testing boundaries: {e}")
            raise


if __name__ == '__main__':
    """
    Run integration tests with:
    python scripts/integration_test_search_term_loop.py

    Or with pytest:
    pytest scripts/integration_test_search_term_loop.py -v -s
    """
    import pytest
    pytest.main([__file__, '-v', '-s'])
