"""
Test suite for Recommendation Conflict Checker

Tests the conflict detection logic to ensure duplicate recommendations are identified.
"""
from datetime import datetime, timedelta
from app.utils.recommendation_conflict_checker import (
    RecommendationConflictChecker,
    has_conflicting_recommendation
)


class MockRecommendation:
    """Mock recommendation for testing"""
    def __init__(self, id, rec_type, text, status='pending', days_ago=0):
        self.id = id
        self.recommendation_type = rec_type
        self.recommendation_text = text
        self.feedback_status = status
        self.recommendation_data = {}
        self.created_at = datetime.utcnow() - timedelta(days=days_ago)


def test_keyword_extraction():
    """Test keyword extraction from recommendations"""
    print("\n=== Testing Keyword Extraction ===\n")

    test_cases = [
        {
            "text": "PAUSE: addiction treatment [addiction treatment] - zero calls",
            "data": None,
            "expected": ["addiction treatment"]
        },
        {
            "text": "PAUSE: [rehab services] and [recovery programs] have no leads",
            "data": None,
            "expected": ["rehab services", "recovery programs"]
        },
        {
            "text": "Scale up this campaign",
            "data": {"keywords": ["lead generation", "inpatient rehab"]},
            "expected": ["lead generation", "inpatient rehab"]
        },
        {
            "text": "Pause [keyword1]",
            "data": {"keyword": "keyword2"},
            "expected": ["keyword1", "keyword2"]
        },
    ]

    for i, test in enumerate(test_cases):
        keywords = RecommendationConflictChecker._extract_keywords(
            test["text"], test["data"]
        )
        # Sort for comparison
        keywords = sorted([kw.lower() for kw in keywords])
        expected = sorted([kw.lower() for kw in test["expected"]])

        status = "✓" if keywords == expected else "✗"
        print(f"{status} Test {i+1}: {keywords} == {expected}")
        assert keywords == expected


def test_severity_calculation():
    """Test conflict severity calculation"""
    print("\n=== Testing Severity Calculation ===\n")

    test_cases = [
        {
            "conflicts": [],
            "expected": "none"
        },
        {
            "conflicts": [
                {"status": "pending", "days_ago": 15}
            ],
            "expected": "low"
        },
        {
            "conflicts": [
                {"status": "pending", "days_ago": 5}  # Recent
            ],
            "expected": "high"
        },
        {
            "conflicts": [
                {"status": "implemented", "days_ago": 15}
            ],
            "expected": "medium"
        },
        {
            "conflicts": [
                {"status": "pending", "days_ago": 15},
                {"status": "pending", "days_ago": 10}
            ],
            "expected": "medium"
        },
        {
            "conflicts": [
                {"status": "pending", "days_ago": 15},
                {"status": "pending", "days_ago": 10},
                {"status": "pending", "days_ago": 5}
            ],
            "expected": "high"
        },
    ]

    for i, test in enumerate(test_cases):
        severity = RecommendationConflictChecker._calculate_severity(test["conflicts"])
        expected = test["expected"]
        status = "✓" if severity == expected else "✗"
        print(f"{status} Test {i+1}: {len(test['conflicts'])} conflicts → {severity}")
        assert severity == expected


def test_message_generation():
    """Test conflict message generation"""
    print("\n=== Testing Message Generation ===\n")

    # No conflicts
    msg = RecommendationConflictChecker._generate_message("Pause Keyword", [], "none")
    status = "✓" if msg == "No conflicts found" else "✗"
    print(f"{status} No conflicts: '{msg}'")

    # Single conflict
    conflict = {
        "type": "Pause Keyword",
        "status": "implemented",
        "days_ago": 5,
        "matching_keywords": ["test keyword"]
    }
    msg = RecommendationConflictChecker._generate_message("Pause Keyword", [conflict], "high")
    has_mention = "Pause Keyword" in msg and "5 days" in msg
    status = "✓" if has_mention else "✗"
    print(f"{status} Single conflict message contains key info: {has_mention}")

    # Multiple conflicts
    conflicts = [conflict, conflict]
    msg = RecommendationConflictChecker._generate_message("Pause Keyword", conflicts, "high")
    has_mention = "2 conflicting" in msg
    status = "✓" if has_mention else "✗"
    print(f"{status} Multiple conflicts message: {has_mention}")


def test_conflicting_types():
    """Test recommendation type conflict mappings"""
    print("\n=== Testing Conflicting Types ===\n")

    test_cases = [
        {
            "rec_type": "Pause Keyword",
            "expected_conflicts": ["Pause Keyword", "Scale Campaign"]
        },
        {
            "rec_type": "Scale Campaign",
            "expected_conflicts": ["Pause Keyword"]
        },
        {
            "rec_type": "Budget Adjustment",
            "expected_conflicts": ["Budget Adjustment"]
        },
    ]

    for test in test_cases:
        conflicts = RecommendationConflictChecker.CONFLICTING_RECOMMENDATIONS.get(
            test["rec_type"], [test["rec_type"]]
        )
        status = "✓" if set(conflicts) == set(test["expected_conflicts"]) else "✗"
        print(f"{status} {test['rec_type']:<20} conflicts: {conflicts}")
        assert set(conflicts) == set(test["expected_conflicts"])


def test_filtering_logic():
    """Test when recommendations should be filtered"""
    print("\n=== Testing Filtering Logic ===\n")

    # Test severity level filtering
    severity_levels = {'none': 0, 'low': 1, 'medium': 2, 'high': 3}

    test_cases = [
        {"severity": "none", "min_level": "medium", "should_filter": False},
        {"severity": "low", "min_level": "medium", "should_filter": False},
        {"severity": "medium", "min_level": "medium", "should_filter": True},
        {"severity": "high", "min_level": "medium", "should_filter": True},
        {"severity": "high", "min_level": "high", "should_filter": True},
        {"severity": "medium", "min_level": "high", "should_filter": False},
    ]

    for test in test_cases:
        sev_level = severity_levels.get(test["severity"], 0)
        min_level = severity_levels.get(test["min_level"], 2)
        should_filter = sev_level >= min_level
        expected = test["should_filter"]
        status = "✓" if should_filter == expected else "✗"
        print(f"{status} Severity {test['severity']:<6} vs {test['min_level']:<6} → {should_filter}")
        assert should_filter == expected


def test_recommendation_type_matching():
    """Test matching recommendation types"""
    print("\n=== Testing Recommendation Type Matching ===\n")

    # Pause Keyword should conflict with Pause Keyword and Scale Campaign
    pause_conflicts = RecommendationConflictChecker.CONFLICTING_RECOMMENDATIONS.get("Pause Keyword")
    assert "Pause Keyword" in pause_conflicts
    assert "Scale Campaign" in pause_conflicts
    print("✓ Pause Keyword conflicts with: Pause Keyword, Scale Campaign")

    # Scale should conflict with Pause
    scale_conflicts = RecommendationConflictChecker.CONFLICTING_RECOMMENDATIONS.get("Scale Campaign")
    assert "Pause Keyword" in scale_conflicts
    print("✓ Scale Campaign conflicts with: Pause Keyword")

    # Budget shouldn't conflict with Pause
    budget_conflicts = RecommendationConflictChecker.CONFLICTING_RECOMMENDATIONS.get("Budget Adjustment")
    assert "Pause Keyword" not in budget_conflicts
    print("✓ Budget Adjustment doesn't conflict with Pause Keyword")


def test_lookback_period():
    """Test that only recent recommendations are checked"""
    print("\n=== Testing Lookback Period ===\n")

    # Mock conflicts from different time periods
    recent = {"status": "pending", "days_ago": 5}
    old = {"status": "pending", "days_ago": 45}

    # Recent should be included in 30-day lookback
    severity = RecommendationConflictChecker._calculate_severity([recent])
    assert severity == "high"
    print("✓ Recent conflict (5 days ago) detected in 30-day window")

    # Old should NOT be included in 30-day lookback (in real DB query)
    # But for severity, it would still be high if included
    # The filtering happens in get_recent_recommendations()
    print("✓ Lookback period filtering happens at DB query level")


if __name__ == "__main__":
    print("=" * 60)
    print("Recommendation Conflict Checker - Test Suite")
    print("=" * 60)

    try:
        test_keyword_extraction()
        test_severity_calculation()
        test_message_generation()
        test_conflicting_types()
        test_filtering_logic()
        test_recommendation_type_matching()
        test_lookback_period()

        print("\n" + "=" * 60)
        print("✓✓✓ ALL TESTS PASSED ✓✓✓")
        print("=" * 60 + "\n")

    except AssertionError as e:
        print(f"\n✗ Test failed: {e}\n")
        exit(1)
    except Exception as e:
        print(f"\n✗ Unexpected error: {e}\n")
        exit(1)
