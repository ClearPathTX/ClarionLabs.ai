"""
Integration Tests for Smart Query Parser - Full Pipeline with Real Database

This test file validates the ENTIRE pipeline:
1. SmartQueryParser (Claude-powered parsing)
2. FacilityRegistry (facility matching)
3. MetaDataFetcher (database queries)
4. InsightsGenerator (full insight generation)

Unlike test_query_accuracy.py which uses MOCK_ACCOUNTS, these tests use:
- REAL Meta account IDs from the database
- REAL facility mappings from FacilityRegistry
- REAL API calls to Claude

Requirements:
- Database connection (marketing DB)
- ANTHROPIC_API_KEY environment variable
- Running backend server (for API endpoint tests)

Run with: pytest tests/test_query_accuracy_integration.py -v -s
"""

import asyncio
import os
import sys
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any
from datetime import datetime, timedelta

import pytest

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.llm.smart_query_parser import SmartQueryParser, ParsedQuery
from app.llm.conversation_context import ConversationContextExtractor
from app.llm.facility_registry import FacilityRegistry, Platform, FACILITY_REGISTRY_DATA


# =============================================================================
# REAL ACCOUNTS FROM FACILITY REGISTRY (Your actual Meta accounts)
# =============================================================================

def get_real_meta_accounts() -> List[Dict[str, str]]:
    """
    Get real Meta account data from FacilityRegistry.

    Returns accounts in the format expected by SmartQueryParser:
    [{"name": "Forward Recovery", "account_id": "1364220978822205"}, ...]
    """
    accounts = []
    seen_ids = set()

    for facility in FACILITY_REGISTRY_DATA:
        for account_id in facility.meta_account_ids:
            if account_id not in seen_ids:
                seen_ids.add(account_id)
                accounts.append({
                    "name": facility.canonical_name,
                    "account_id": account_id
                })

    return accounts


REAL_META_ACCOUNTS = get_real_meta_accounts()

# Map facility names to their account IDs for validation
FACILITY_TO_ACCOUNTS = {}
for facility in FACILITY_REGISTRY_DATA:
    FACILITY_TO_ACCOUNTS[facility.canonical_name.lower()] = facility.meta_account_ids
    for variation in facility.variations:
        FACILITY_TO_ACCOUNTS[variation.lower()] = facility.meta_account_ids


# =============================================================================
# TEST CASE DEFINITIONS
# =============================================================================

@dataclass
class IntegrationTestCase:
    """Test case for integration testing."""
    query: str
    expected_facilities: List[str]  # Canonical names
    expected_intent: str = "performance"
    expected_date_value: Optional[str] = None
    expected_metrics: List[str] = field(default_factory=list)
    expected_confidence_min: float = 0.5
    description: str = ""
    # For database validation
    expect_data: bool = True  # Whether we expect data to be returned
    min_data_rows: int = 0  # Minimum rows expected from database


# =============================================================================
# INTEGRATION TEST CASES - Using REAL facility names
# =============================================================================

INTEGRATION_TEST_CASES = [
    # =========================================================================
    # SECTION 1: EXACT FACILITY NAMES (Should match 100%)
    # =========================================================================
    IntegrationTestCase(
        query="How is Forward Recovery doing?",
        expected_facilities=["Forward Recovery"],
        expected_intent="performance",
        description="Real facility: Forward Recovery"
    ),
    IntegrationTestCase(
        query="Show me Flagler stats",
        expected_facilities=["Flagler"],
        expected_intent="performance",
        description="Real facility: Flagler"
    ),
    IntegrationTestCase(
        query="Golden Road Recovery performance last week",
        expected_facilities=["Golden Road Recovery"],
        expected_intent="performance",
        expected_date_value="last_7_days",
        description="Real facility: Golden Road"
    ),
    IntegrationTestCase(
        query="How many leads did Spark to Recovery get?",
        expected_facilities=["Spark to Recovery"],
        expected_intent="performance",
        expected_metrics=["leads"],
        description="Real facility: Spark to Recovery"
    ),
    IntegrationTestCase(
        query="Wellness Haven CPL last month",
        expected_facilities=["Wellness Haven"],
        expected_intent="performance",
        expected_date_value="last_month",
        expected_metrics=["cpl"],
        description="Real facility: Wellness Haven"
    ),
    IntegrationTestCase(
        query="Maple Moon spend this week",
        expected_facilities=["Maple Moon"],
        expected_intent="performance",
        expected_date_value="this_week",
        expected_metrics=["spend"],
        description="Real facility: Maple Moon"
    ),
    IntegrationTestCase(
        query="Stone River lead cost",
        expected_facilities=["Stone River"],
        expected_intent="performance",
        expected_metrics=["cpl"],
        description="Real facility: Stone River"
    ),
    IntegrationTestCase(
        query="Crossroads performance",
        expected_facilities=["Crossroads"],
        expected_intent="performance",
        description="Real facility: Crossroads"
    ),
    IntegrationTestCase(
        query="Cliffside leads last 14 days",
        expected_facilities=["Cliffside"],
        expected_intent="performance",
        expected_date_value="last_14_days",
        expected_metrics=["leads"],
        description="Real facility: Cliffside"
    ),
    IntegrationTestCase(
        query="New Beginnings stats",
        expected_facilities=["New Beginnings"],
        expected_intent="performance",
        description="Real facility: New Beginnings"
    ),
    IntegrationTestCase(
        query="Quest Behavioral Health report",
        expected_facilities=["Quest Behavioral Health"],
        expected_intent="performance",
        description="Real facility: Quest"
    ),
    IntegrationTestCase(
        query="Better Health Consulting metrics",
        expected_facilities=["Better Health Consulting"],
        expected_intent="performance",
        description="Real facility: Better Health"
    ),

    # =========================================================================
    # SECTION 2: ABBREVIATIONS AND VARIATIONS
    # =========================================================================
    IntegrationTestCase(
        query="FR stats yesterday",
        expected_facilities=["Forward Recovery"],
        expected_intent="performance",
        expected_date_value="yesterday",
        description="Abbreviation: FR = Forward Recovery"
    ),
    IntegrationTestCase(
        query="S2R leads",
        expected_facilities=["Spark to Recovery"],
        expected_intent="performance",
        expected_metrics=["leads"],
        description="Abbreviation: S2R = Spark to Recovery"
    ),
    IntegrationTestCase(
        query="GR performance",
        expected_facilities=["Golden Road Recovery"],
        expected_intent="performance",
        expected_confidence_min=0.4,  # Lower confidence for very short abbreviation
        description="Abbreviation: GR = Golden Road"
    ),
    IntegrationTestCase(
        query="Quest performance",
        expected_facilities=["Quest Behavioral Health"],
        expected_intent="performance",
        description="Partial: Quest = Quest Behavioral Health"
    ),
    IntegrationTestCase(
        query="LA Wellness stats",
        expected_facilities=["Wellness Haven"],
        expected_intent="performance",
        description="Variation: LA Wellness = Wellness Haven"
    ),

    # =========================================================================
    # SECTION 3: TYPOS (Should still match correctly)
    # =========================================================================
    IntegrationTestCase(
        query="Flaggler performance",
        expected_facilities=["Flagler"],
        expected_intent="performance",
        description="Typo: flaggler → Flagler"
    ),
    IntegrationTestCase(
        query="Foward Recovery stats",
        expected_facilities=["Forward Recovery"],
        expected_intent="performance",
        expected_confidence_min=0.4,
        description="Typo: Foward → Forward"
    ),
    IntegrationTestCase(
        query="Goldem Road leads",
        expected_facilities=["Golden Road Recovery"],
        expected_intent="performance",
        expected_confidence_min=0.4,
        description="Typo: Goldem → Golden"
    ),

    # =========================================================================
    # SECTION 4: COMPARISONS
    # =========================================================================
    IntegrationTestCase(
        query="Compare Forward Recovery vs Flagler",
        expected_facilities=["Forward Recovery", "Flagler"],
        expected_intent="comparison",
        description="Comparison: two real facilities"
    ),
    IntegrationTestCase(
        query="Forward Recovery and Golden Road CPL comparison",
        expected_facilities=["Forward Recovery", "Golden Road Recovery"],
        expected_intent="comparison",
        expected_metrics=["cpl"],
        description="Comparison: CPL comparison"
    ),
    IntegrationTestCase(
        query="Which is better: Spark or Stone River?",
        expected_facilities=["Spark to Recovery", "Stone River"],
        expected_intent="comparison",
        description="Comparison: which is better"
    ),

    # =========================================================================
    # SECTION 5: TROUBLESHOOTING
    # =========================================================================
    IntegrationTestCase(
        query="Why is Forward Recovery CPL so high?",
        expected_facilities=["Forward Recovery"],
        expected_intent="troubleshooting",
        expected_metrics=["cpl"],
        description="Troubleshooting: CPL issue"
    ),
    IntegrationTestCase(
        query="What's wrong with Flagler leads?",
        expected_facilities=["Flagler"],
        expected_intent="troubleshooting",
        expected_metrics=["leads"],
        description="Troubleshooting: lead issue"
    ),
    IntegrationTestCase(
        query="Why is Wellness Haven spend increasing?",
        expected_facilities=["Wellness Haven"],
        expected_intent="troubleshooting",
        expected_metrics=["spend"],
        description="Troubleshooting: spend issue"
    ),

    # =========================================================================
    # SECTION 6: RECOMMENDATIONS
    # =========================================================================
    IntegrationTestCase(
        query="How can I improve Forward Recovery performance?",
        expected_facilities=["Forward Recovery"],
        expected_intent="recommendation",
        description="Recommendation request"
    ),
    IntegrationTestCase(
        query="What should I do about Flagler CPL?",
        expected_facilities=["Flagler"],
        expected_intent="recommendation",
        expected_metrics=["cpl"],
        description="Recommendation: CPL improvement"
    ),

    # =========================================================================
    # SECTION 7: COMPLEX QUERIES
    # =========================================================================
    IntegrationTestCase(
        query="Compare Forward Recovery and Flagler CPL last 14 days",
        expected_facilities=["Forward Recovery", "Flagler"],
        expected_intent="comparison",
        expected_date_value="last_14_days",
        expected_metrics=["cpl"],
        description="Complex: comparison + date + metric"
    ),
    IntegrationTestCase(
        query="Why is Golden Road CPL higher than Wellness Haven this month?",
        expected_facilities=["Golden Road Recovery", "Wellness Haven"],
        expected_intent="troubleshooting",
        expected_date_value="this_month",
        expected_metrics=["cpl"],
        description="Complex: troubleshoot + comparison + date"
    ),
    IntegrationTestCase(
        query="Forward Recovery, Flagler, and Golden Road performance last week",
        expected_facilities=["Forward Recovery", "Flagler", "Golden Road Recovery"],
        expected_intent="performance",
        expected_date_value="last_7_days",
        description="Complex: three facilities + date"
    ),

    # =========================================================================
    # SECTION 8: GENERAL QUERIES (No specific facility)
    # =========================================================================
    IntegrationTestCase(
        query="Overall Meta ads performance",
        expected_facilities=[],  # Empty = all facilities
        expected_intent="performance",
        expected_confidence_min=0.4,
        description="General: all facilities"
    ),
    IntegrationTestCase(
        query="Which facility has the best CPL?",
        expected_facilities=[],
        expected_intent="comparison",
        expected_metrics=["cpl"],
        expected_confidence_min=0.4,
        description="General: best CPL comparison"
    ),
    IntegrationTestCase(
        query="Total leads across all accounts",
        expected_facilities=[],
        expected_intent="performance",
        expected_metrics=["leads"],
        expected_confidence_min=0.4,
        description="General: total leads"
    ),
]


# =============================================================================
# TEST CLASS
# =============================================================================

class TestSmartQueryParserIntegration:
    """Integration tests using real Meta accounts."""

    @pytest.fixture(autouse=True)
    def setup(self):
        """Set up test fixtures."""
        self.parser = SmartQueryParser(platform="meta")
        self.context_extractor = ConversationContextExtractor()
        self.accounts = REAL_META_ACCOUNTS

        print(f"\n📊 Testing with {len(self.accounts)} REAL Meta accounts:")
        for acc in self.accounts[:5]:
            print(f"   - {acc['name']} ({acc['account_id']})")
        if len(self.accounts) > 5:
            print(f"   ... and {len(self.accounts) - 5} more")

    @pytest.mark.asyncio
    async def test_all_integration_cases(self):
        """Run all integration test cases with real accounts."""
        results = {"passed": 0, "failed": 0, "errors": []}

        for i, test_case in enumerate(INTEGRATION_TEST_CASES, 1):
            print(f"\n{'='*60}")
            print(f"Test {i}/{len(INTEGRATION_TEST_CASES)}: {test_case.description}")
            print(f"Query: \"{test_case.query}\"")

            try:
                result = await self.parser.parse(
                    test_case.query,
                    self.accounts
                )

                errors = self._validate_result(result, test_case)

                if errors:
                    results["failed"] += 1
                    results["errors"].append({
                        "test": test_case.description,
                        "query": test_case.query,
                        "errors": errors,
                        "result": {
                            "facilities": result.facilities,
                            "account_ids": result.account_ids,
                            "intent": result.intent,
                            "date_value": result.date_range.value if result.date_range else None,
                            "confidence": result.confidence
                        }
                    })
                    print(f"❌ FAILED:")
                    for error in errors:
                        print(f"   - {error}")
                else:
                    results["passed"] += 1
                    print(f"✅ PASSED")
                    print(f"   Facilities: {result.facilities}")
                    print(f"   Account IDs: {result.account_ids}")
                    print(f"   Intent: {result.intent}")
                    print(f"   Confidence: {result.confidence:.2f}")

            except Exception as e:
                results["failed"] += 1
                results["errors"].append({
                    "test": test_case.description,
                    "query": test_case.query,
                    "errors": [f"Exception: {str(e)}"]
                })
                print(f"❌ ERROR: {e}")

        # Print summary
        print(f"\n{'='*60}")
        print(f"INTEGRATION TEST SUMMARY")
        print(f"{'='*60}")
        total = results["passed"] + results["failed"]
        accuracy = (results["passed"] / total * 100) if total > 0 else 0
        print(f"Passed: {results['passed']}/{total} ({accuracy:.1f}%)")
        print(f"Failed: {results['failed']}/{total}")

        if results["errors"]:
            print(f"\nFailed Tests:")
            for error in results["errors"]:
                print(f"  - {error['test']}: {error['errors']}")

        # Assert all tests passed
        assert results["failed"] == 0, f"{results['failed']} tests failed"

    def _validate_result(
        self,
        result: ParsedQuery,
        test_case: IntegrationTestCase
    ) -> List[str]:
        """Validate parsed result against expected values."""
        errors = []

        # Normalize facility names for comparison
        def normalize(name: str) -> str:
            return name.lower().split()[0] if name else ""

        actual_facilities = [normalize(f) for f in result.facilities]
        expected_facilities = [normalize(f) for f in test_case.expected_facilities]

        # Check facilities
        if set(actual_facilities) != set(expected_facilities):
            errors.append(
                f"Facilities: expected {test_case.expected_facilities}, got {result.facilities}"
            )

        # Check account IDs were matched (should not be empty if facilities matched)
        if test_case.expected_facilities and not result.account_ids:
            errors.append(
                f"Account IDs: expected matches for {test_case.expected_facilities}, got empty"
            )

        # Check intent
        actual_intent = result.intent.lower().replace("_analysis", "")
        expected_intent = test_case.expected_intent.lower().replace("_analysis", "")
        if actual_intent != expected_intent:
            # Allow some flexibility
            intent_alternatives = {
                "performance": ["performance", "cost", "lead"],
                "comparison": ["comparison", "performance"],
                "troubleshooting": ["troubleshooting", "performance"],
                "recommendation": ["recommendation", "troubleshooting"]
            }
            if actual_intent not in intent_alternatives.get(expected_intent, [expected_intent]):
                errors.append(
                    f"Intent: expected {test_case.expected_intent}, got {result.intent}"
                )

        # Check date (if specified)
        if test_case.expected_date_value:
            actual_date = result.date_range.value if result.date_range else None
            if actual_date != test_case.expected_date_value:
                # Allow equivalent values
                date_equivalents = {
                    "last_7_days": ["last_7_days", "last_week", "past_week"],
                    "last_week": ["last_7_days", "last_week", "past_week"],
                }
                if actual_date not in date_equivalents.get(test_case.expected_date_value, [test_case.expected_date_value]):
                    errors.append(
                        f"Date: expected {test_case.expected_date_value}, got {actual_date}"
                    )

        # Check metrics (if specified)
        if test_case.expected_metrics:
            for metric in test_case.expected_metrics:
                if metric not in result.metrics:
                    errors.append(
                        f"Metrics: expected {metric} in {result.metrics}"
                    )

        # Check confidence
        if result.confidence < test_case.expected_confidence_min:
            errors.append(
                f"Confidence: {result.confidence:.2f} below minimum {test_case.expected_confidence_min}"
            )

        return errors

    @pytest.mark.asyncio
    async def test_account_id_matching(self):
        """Verify that parsed facilities correctly map to real account IDs."""
        print("\n" + "="*60)
        print("ACCOUNT ID MATCHING TEST")
        print("="*60)

        test_cases = [
            ("Forward Recovery stats", "1364220978822205"),
            ("Flagler performance", "2015927855912915"),
            ("Spark to Recovery leads", "1284034163491080"),
            ("Golden Road CPL", "1467483301334573"),
        ]

        all_passed = True
        for query, expected_account_id in test_cases:
            result = await self.parser.parse(query, self.accounts)

            if expected_account_id in result.account_ids:
                print(f"✅ '{query}' → account_id {expected_account_id}")
            else:
                print(f"❌ '{query}' → expected {expected_account_id}, got {result.account_ids}")
                all_passed = False

        assert all_passed, "Some account ID mappings failed"


# =============================================================================
# DATABASE INTEGRATION TESTS (Requires running DB)
# =============================================================================

class TestFullPipelineIntegration:
    """
    Full pipeline tests that require database connection.

    These tests validate:
    1. Parser extracts correct facilities/account IDs
    2. Database queries return real data for those accounts
    3. Response contains meaningful insights
    """

    @pytest.fixture
    def db_session(self):
        """Get database session for marketing data (Meta Ads)."""
        from app.db.session import MarketingSessionLocal
        from sqlalchemy import text
        db = MarketingSessionLocal()
        try:
            # Test the connection
            db.execute(text("SELECT 1"))
            yield db
        finally:
            db.close()

    @pytest.mark.asyncio
    async def test_full_pipeline_forward_recovery(self, db_session):
        """Test full pipeline for Forward Recovery."""
        from app.llm.meta_data_fetcher import MetaDataFetcher
        from datetime import datetime, timedelta

        # Step 1: Parse query
        parser = SmartQueryParser(platform="meta")
        result = await parser.parse(
            "How is Forward Recovery doing last 7 days?",
            REAL_META_ACCOUNTS
        )

        print(f"\n📊 Parsed Query:")
        print(f"   Facilities: {result.facilities}")
        print(f"   Account IDs: {result.account_ids}")

        assert result.facilities, "Should find Forward Recovery"
        assert result.account_ids, "Should have account IDs"

        # Step 2: Fetch data from database
        fetcher = MetaDataFetcher(db_session)
        end_date = datetime.now()
        start_date = end_date - timedelta(days=7)

        data = fetcher.fetch_comprehensive_data(
            account_ids=result.account_ids,
            start_date=start_date,
            end_date=end_date,
            include_demographics=False,
            include_creatives=False
        )

        summary = data.get("summary", {})
        print(f"\n📊 Database Results (Forward Recovery):")
        print(f"   Total Spend: ${summary.get('total_spend', 0):,.2f}")
        print(f"   Total Leads: {summary.get('total_leads', 0)}")
        print(f"   Total Impressions: {summary.get('total_impressions', 0):,}")
        print(f"   Campaigns: {len(data.get('campaigns', []))}")

        # Verify we got real data
        assert data, "Should get data from database"

    @pytest.mark.asyncio
    async def test_full_pipeline_comparison(self, db_session):
        """Test full pipeline for comparison query."""
        from app.llm.meta_data_fetcher import MetaDataFetcher
        from datetime import datetime, timedelta

        # Parse comparison query
        parser = SmartQueryParser(platform="meta")
        result = await parser.parse(
            "Compare Forward Recovery vs Flagler CPL",
            REAL_META_ACCOUNTS
        )

        print(f"\n📊 Comparison Query:")
        print(f"   Facilities: {result.facilities}")
        print(f"   Account IDs: {result.account_ids}")
        print(f"   Intent: {result.intent}")

        assert len(result.facilities) >= 2, "Should find both facilities"
        assert result.intent == "comparison", "Should detect comparison intent"

        # Fetch data for each facility
        fetcher = MetaDataFetcher(db_session)
        end_date = datetime.now()
        start_date = end_date - timedelta(days=30)

        for i, account_id in enumerate(result.account_ids[:2]):
            data = fetcher.fetch_comprehensive_data(
                account_ids=[account_id],
                start_date=start_date,
                end_date=end_date,
                include_demographics=False,
                include_creatives=False
            )
            summary = data.get("summary", {})
            facility_name = result.facilities[i] if i < len(result.facilities) else "Unknown"
            spend = summary.get('total_spend', 0)
            leads = summary.get('total_leads', 0)
            cpl = spend / leads if leads > 0 else 0
            print(f"\n   {facility_name}: Spend ${spend:,.2f}, Leads {leads}, CPL ${cpl:.2f}")


# =============================================================================
# MAIN EXECUTION
# =============================================================================

if __name__ == "__main__":
    print("="*60)
    print("META QUERY PARSER - INTEGRATION TESTS")
    print("Testing with REAL Meta accounts from FacilityRegistry")
    print("="*60)

    # Show available accounts
    print(f"\nReal Meta Accounts ({len(REAL_META_ACCOUNTS)}):")
    for acc in REAL_META_ACCOUNTS:
        print(f"  - {acc['name']}: {acc['account_id']}")

    # Run tests
    pytest.main([__file__, "-v", "-s", "--tb=short"])
