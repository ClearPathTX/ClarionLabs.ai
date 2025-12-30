"""
Tests for Google Ads Integration

Tests the GoogleAdsService and integration with recommendation conflict detection.
"""
import unittest
from unittest.mock import Mock, patch, MagicMock
from app.services.google_ads_service import (
    GoogleAdsService,
    is_keyword_paused_in_google_ads
)
from app.utils.recommendation_conflict_checker import RecommendationConflictChecker


class TestGoogleAdsService(unittest.TestCase):
    """Tests for GoogleAdsService"""

    @patch('app.services.google_ads_service.get_google_ads_client')
    def test_is_keyword_paused_true(self, mock_get_client):
        """Test checking if a keyword is paused (paused case)"""
        # Setup
        mock_client = Mock()
        mock_client.is_keyword_paused.return_value = True
        mock_get_client.return_value = mock_client

        # Execute
        result = GoogleAdsService.is_keyword_paused("paused keyword")

        # Verify
        self.assertTrue(result)
        mock_client.is_keyword_paused.assert_called_once_with("paused keyword")

    @patch('app.services.google_ads_service.get_google_ads_client')
    def test_is_keyword_paused_false(self, mock_get_client):
        """Test checking if a keyword is paused (enabled case)"""
        # Setup
        mock_client = Mock()
        mock_client.is_keyword_paused.return_value = False
        mock_get_client.return_value = mock_client

        # Execute
        result = GoogleAdsService.is_keyword_paused("enabled keyword")

        # Verify
        self.assertFalse(result)

    @patch('app.services.google_ads_service.get_google_ads_client')
    def test_is_keyword_paused_not_configured(self, mock_get_client):
        """Test when Google Ads client is not configured"""
        # Setup
        mock_get_client.return_value = None

        # Execute
        result = GoogleAdsService.is_keyword_paused("keyword")

        # Verify
        self.assertIsNone(result)

    @patch('app.services.google_ads_service.get_google_ads_client')
    def test_is_keyword_paused_error(self, mock_get_client):
        """Test error handling when checking pause status"""
        # Setup
        mock_client = Mock()
        mock_client.is_keyword_paused.side_effect = Exception("API error")
        mock_get_client.return_value = mock_client

        # Execute
        result = GoogleAdsService.is_keyword_paused("keyword")

        # Verify
        self.assertIsNone(result)

    @patch('app.services.google_ads_service.get_google_ads_client')
    def test_get_keyword_status_found(self, mock_get_client):
        """Test getting keyword status when keyword is found"""
        # Setup
        mock_client = Mock()
        mock_client.get_keyword_status.return_value = {
            "found": True,
            "keyword_text": "test keyword",
            "status": "enabled",
            "bid_dollars": 2.50,
            "ad_group_id": 12345,
            "ad_group_name": "Test Ad Group"
        }
        mock_get_client.return_value = mock_client

        # Execute
        result = GoogleAdsService.get_keyword_status("test keyword")

        # Verify
        self.assertIsNotNone(result)
        self.assertTrue(result["found"])
        self.assertEqual(result["status"], "enabled")
        self.assertEqual(result["bid_dollars"], 2.50)

    @patch('app.services.google_ads_service.get_google_ads_client')
    def test_get_keyword_status_not_found(self, mock_get_client):
        """Test getting keyword status when keyword is not found"""
        # Setup
        mock_client = Mock()
        mock_client.get_keyword_status.return_value = {
            "found": False,
            "error": "Keyword not found"
        }
        mock_get_client.return_value = mock_client

        # Execute
        result = GoogleAdsService.get_keyword_status("missing keyword")

        # Verify
        self.assertIsNone(result)

    @patch('app.services.google_ads_service.get_google_ads_client')
    def test_validate_pause_recommendation_already_paused(self, mock_get_client):
        """Test pause recommendation validation when keyword is already paused"""
        # Setup
        mock_client = Mock()
        mock_client.get_keyword_status.return_value = {
            "found": True,
            "status": "paused",
            "keyword_text": "test keyword"
        }
        mock_get_client.return_value = mock_client

        # Execute
        result = GoogleAdsService.validate_pause_recommendation("test keyword")

        # Verify
        self.assertFalse(result["valid"])
        self.assertEqual(result["current_status"], "paused")
        self.assertIn("already paused", result["reason"].lower())

    @patch('app.services.google_ads_service.get_google_ads_client')
    def test_validate_pause_recommendation_enabled(self, mock_get_client):
        """Test pause recommendation validation when keyword is enabled"""
        # Setup
        mock_client = Mock()
        mock_client.get_keyword_status.return_value = {
            "found": True,
            "status": "enabled",
            "keyword_text": "test keyword"
        }
        mock_get_client.return_value = mock_client

        # Execute
        result = GoogleAdsService.validate_pause_recommendation("test keyword")

        # Verify
        self.assertTrue(result["valid"])
        self.assertEqual(result["current_status"], "enabled")

    @patch('app.services.google_ads_service.get_google_ads_client')
    def test_validate_pause_recommendation_not_found(self, mock_get_client):
        """Test pause recommendation validation when keyword is not found"""
        # Setup
        mock_client = Mock()
        mock_client.get_keyword_status.return_value = {"found": False}
        mock_get_client.return_value = mock_client

        # Execute
        result = GoogleAdsService.validate_pause_recommendation("missing keyword")

        # Verify
        self.assertTrue(result["valid"])
        self.assertIsNone(result["current_status"])

    @patch('app.services.google_ads_service.get_google_ads_client')
    def test_validate_bid_adjustment_keyword_found(self, mock_get_client):
        """Test bid adjustment validation when keyword is found"""
        # Setup
        mock_client = Mock()
        mock_client.get_keyword_status.return_value = {
            "found": True,
            "status": "enabled",
            "keyword_text": "test keyword",
            "bid_dollars": 2.50
        }
        mock_get_client.return_value = mock_client

        # Execute
        result = GoogleAdsService.validate_bid_adjustment_recommendation("test keyword")

        # Verify
        self.assertTrue(result["valid"])
        self.assertEqual(result["current_bid"], 2.50)
        self.assertEqual(result["current_status"], "enabled")

    @patch('app.services.google_ads_service.get_google_ads_client')
    def test_validate_bid_adjustment_keyword_not_found(self, mock_get_client):
        """Test bid adjustment validation when keyword is not found"""
        # Setup
        mock_client = Mock()
        mock_client.get_keyword_status.return_value = {"found": False}
        mock_get_client.return_value = mock_client

        # Execute
        result = GoogleAdsService.validate_bid_adjustment_recommendation("missing keyword")

        # Verify
        self.assertFalse(result["valid"])
        self.assertIsNone(result["current_bid"])
        self.assertIn("not found", result["reason"].lower())

    @patch('app.services.google_ads_service.get_google_ads_client')
    def test_get_ad_group_keywords(self, mock_get_client):
        """Test fetching all keywords in an ad group"""
        # Setup
        mock_client = Mock()
        mock_client.get_ad_group_keywords.return_value = [
            {"keyword_text": "keyword 1", "status": "enabled", "bid_dollars": 1.50},
            {"keyword_text": "keyword 2", "status": "paused", "bid_dollars": 2.00},
        ]
        mock_get_client.return_value = mock_client

        # Execute
        result = GoogleAdsService.get_ad_group_keywords(12345)

        # Verify
        self.assertIsNotNone(result)
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0]["status"], "enabled")
        self.assertEqual(result[1]["status"], "paused")

    def test_is_keyword_paused_in_google_ads_helper(self):
        """Test the quick helper function"""
        with patch.object(GoogleAdsService, 'is_keyword_paused', return_value=True):
            result = is_keyword_paused_in_google_ads("paused keyword")
            self.assertTrue(result)

    def test_is_keyword_paused_in_google_ads_helper_false(self):
        """Test the quick helper function when not paused"""
        with patch.object(GoogleAdsService, 'is_keyword_paused', return_value=False):
            result = is_keyword_paused_in_google_ads("enabled keyword")
            self.assertFalse(result)

    def test_is_keyword_paused_in_google_ads_helper_error(self):
        """Test the quick helper function when error occurs"""
        with patch.object(GoogleAdsService, 'is_keyword_paused', return_value=None):
            result = is_keyword_paused_in_google_ads("keyword")
            self.assertFalse(result)


class TestConflictCheckerGoogleAdsIntegration(unittest.TestCase):
    """Tests for Google Ads integration with conflict detection"""

    @patch.object(RecommendationConflictChecker, '_check_google_ads_status')
    def test_check_conflicts_google_ads_paused_keyword(self, mock_ga_check):
        """Test conflict detection with Google Ads paused keyword"""
        # Setup
        mock_ga_check.return_value = {
            'has_conflict': True,
            'keywords': ['paused keyword'],
            'message': 'These keywords are already paused in Google Ads: paused keyword'
        }

        # We need to mock the database and other dependencies
        mock_db = Mock()
        mock_db.query.return_value.filter.return_value.all.return_value = []  # No recent conflicts

        # Execute - with minimal dependencies
        result = RecommendationConflictChecker.check_conflicts(
            db=mock_db,
            user_id=1,
            campaign_id=123,
            recommendation_type='Pause Keyword',
            recommendation_text='Pause [paused keyword]',
            recommendation_data=None,
            check_google_ads=True
        )

        # Verify
        self.assertTrue(result['has_conflict'])
        self.assertEqual(result['severity'], 'high')  # Google Ads conflicts are recent
        self.assertIsNotNone(result['google_ads_conflict'])
        self.assertTrue(result['google_ads_conflict']['has_conflict'])

    @patch.object(RecommendationConflictChecker, '_check_google_ads_status')
    def test_check_conflicts_google_ads_not_found(self, mock_ga_check):
        """Test conflict detection when keyword not found in Google Ads"""
        # Setup
        mock_ga_check.return_value = {
            'has_conflict': True,
            'keywords': ['missing keyword'],
            'message': 'These keywords were not found in Google Ads: missing keyword'
        }

        mock_db = Mock()
        mock_db.query.return_value.filter.return_value.all.return_value = []

        # Execute
        result = RecommendationConflictChecker.check_conflicts(
            db=mock_db,
            user_id=1,
            campaign_id=123,
            recommendation_type='Bid Adjustment',
            recommendation_text='Adjust [missing keyword] bid',
            recommendation_data=None,
            check_google_ads=True
        )

        # Verify
        self.assertTrue(result['has_conflict'])
        self.assertIsNotNone(result['google_ads_conflict'])
        self.assertIn('missing', result['google_ads_conflict']['message'].lower())

    @patch.object(RecommendationConflictChecker, '_check_google_ads_status')
    def test_check_conflicts_google_ads_disabled(self, mock_ga_check):
        """Test that Google Ads check can be disabled"""
        # Setup
        mock_db = Mock()
        mock_db.query.return_value.filter.return_value.all.return_value = []

        # Execute
        result = RecommendationConflictChecker.check_conflicts(
            db=mock_db,
            user_id=1,
            campaign_id=123,
            recommendation_type='Pause Keyword',
            recommendation_text='Pause [keyword]',
            recommendation_data=None,
            check_google_ads=False  # Disabled
        )

        # Verify
        mock_ga_check.assert_not_called()
        self.assertFalse(result['has_conflict'])

    @patch.object(RecommendationConflictChecker, '_check_google_ads_status')
    def test_check_conflicts_google_ads_no_keywords(self, mock_ga_check):
        """Test that Google Ads check is skipped when no keywords extracted"""
        # Setup
        mock_db = Mock()
        mock_db.query.return_value.filter.return_value.all.return_value = []

        # Execute
        result = RecommendationConflictChecker.check_conflicts(
            db=mock_db,
            user_id=1,
            campaign_id=123,
            recommendation_type='Scale Campaign',  # No keywords needed
            recommendation_text='Scale campaign',
            recommendation_data=None,
            check_google_ads=True
        )

        # Verify
        mock_ga_check.assert_not_called()

    def test_check_google_ads_status_pause_keyword(self):
        """Test Google Ads status check for pause keyword"""
        with patch.object(GoogleAdsService, 'is_keyword_paused', return_value=True):
            result = RecommendationConflictChecker._check_google_ads_status(
                'Pause Keyword',
                ['test keyword']
            )

            self.assertIsNotNone(result)
            self.assertTrue(result['has_conflict'])
            self.assertEqual(result['keywords'], ['test keyword'])
            self.assertIn('paused', result['message'].lower())

    def test_check_google_ads_status_bid_adjustment_not_found(self):
        """Test Google Ads status check for bid adjustment when keyword not found"""
        with patch.object(GoogleAdsService, 'get_keyword_status', return_value=None):
            result = RecommendationConflictChecker._check_google_ads_status(
                'Bid Adjustment',
                ['missing keyword']
            )

            self.assertIsNotNone(result)
            self.assertTrue(result['has_conflict'])
            self.assertIn('not found', result['message'].lower())

    def test_check_google_ads_status_multiple_keywords_mixed(self):
        """Test Google Ads status check with multiple keywords (some paused, some enabled)"""
        def mock_is_paused(keyword):
            return keyword == 'paused keyword'

        with patch.object(GoogleAdsService, 'is_keyword_paused', side_effect=mock_is_paused):
            result = RecommendationConflictChecker._check_google_ads_status(
                'Pause Keyword',
                ['paused keyword', 'enabled keyword']
            )

            self.assertIsNotNone(result)
            self.assertTrue(result['has_conflict'])
            self.assertEqual(result['keywords'], ['paused keyword'])

    def test_check_google_ads_status_no_conflict(self):
        """Test Google Ads status check when no conflict exists"""
        with patch.object(GoogleAdsService, 'is_keyword_paused', return_value=False):
            result = RecommendationConflictChecker._check_google_ads_status(
                'Pause Keyword',
                ['enabled keyword']
            )

            self.assertIsNone(result)

    def test_check_google_ads_status_error_handling(self):
        """Test error handling in Google Ads status check"""
        with patch.object(GoogleAdsService, 'is_keyword_paused', side_effect=Exception("API error")):
            result = RecommendationConflictChecker._check_google_ads_status(
                'Pause Keyword',
                ['keyword']
            )

            # Should not crash, returns None
            self.assertIsNone(result)


if __name__ == '__main__':
    # Run tests with verbosity
    suite = unittest.TestLoader().loadTestsFromModule(__import__(__name__))
    runner = unittest.TextTestRunner(verbosity=2)
    test_result = runner.run(suite)

    # Print summary
    print("\n" + "="*70)
    print("Google Ads Integration Test Summary")
    print("="*70)
    print(f"Tests Run: {test_result.testsRun}")
    print(f"Successes: {test_result.testsRun - len(test_result.failures) - len(test_result.errors)}")
    print(f"Failures: {len(test_result.failures)}")
    print(f"Errors: {len(test_result.errors)}")
    print("="*70)

    if test_result.wasSuccessful():
        print("\n✓ All tests passed!")
    else:
        print("\n✗ Some tests failed")
        if test_result.failures:
            print("\nFailures:")
            for test, traceback in test_result.failures:
                print(f"  - {test}: {traceback}")
        if test_result.errors:
            print("\nErrors:")
            for test, traceback in test_result.errors:
                print(f"  - {test}: {traceback}")
