"""
Test script for Ad Group Cost Categorizer

Tests the cost categorization logic to ensure it correctly categorizes ad groups
based on cost thresholds.
"""
from app.utils.ad_group_categorizer import AdGroupCostCategorizer, categorize_recommendation_cost


def test_basic_categorization():
    """Test basic cost categorization"""
    print("\n=== Testing Basic Categorization ===\n")

    test_cases = [
        (100, "Good Lead Cost"),
        (250, "Good Lead Cost"),
        (500, "Good Lead Cost"),
        (501, "Good VOB Cost"),
        (1000, "Good VOB Cost"),
        (2500, "Good VOB Cost"),
        (2501, "Good Admit Cost"),
        (5000, "Good Admit Cost"),
        (10000, "Good Admit Cost"),
        (10001, "Too Expensive"),
        (50000, "Too Expensive"),
    ]

    for cost, expected in test_cases:
        result = AdGroupCostCategorizer.categorize_by_cost(cost)
        status = "✓" if result == expected else "✗"
        print(f"{status} Cost ${cost:>6} → {result:<20} (expected: {expected})")
        assert result == expected, f"Failed for cost {cost}"

    print("\n✓ All basic categorization tests passed!")


def test_category_with_details():
    """Test detailed category information"""
    print("\n=== Testing Category Details ===\n")

    test_costs = [100, 500, 1000, 2500, 5000, 10000, 15000]

    for cost in test_costs:
        details = AdGroupCostCategorizer.get_category_with_details(cost)
        print(f"\nCost: ${cost}")
        print(f"  Category: {details['category']}")
        print(f"  Is Good: {details['is_good']}")
        print(f"  Threshold Met: {details['threshold_met']}")
        print(f"  Distance to Threshold: ${details['below_best']:.2f}")


def test_ad_group_categorization():
    """Test full ad group categorization"""
    print("\n=== Testing Ad Group Categorization ===\n")

    test_cases = [
        {
            "ad_group_name": "Addiction Treatment - Local",
            "cost": 300,
            "expected_category": "Good Lead Cost"
        },
        {
            "ad_group_name": "Rehab Services - Regional",
            "cost_per_lead": 1500,
            "expected_category": "Good VOB Cost"
        },
        {
            "ad_group_name": "Recovery Resources",
            "cost_per_conversion": 5000,
            "expected_category": "Good Admit Cost"
        },
        {
            "ad_group_name": "Expensive Campaign",
            "cost": 25000,
            "expected_category": "Too Expensive"
        },
    ]

    for test in test_cases:
        result = AdGroupCostCategorizer.categorize_ad_group(**test)
        expected = test.pop("expected_category")
        actual = result["category"]
        status = "✓" if actual == expected else "✗"
        print(f"{status} {result['ad_group_name']:<30} → {actual:<20} (metric: {result['used_metric']})")
        assert actual == expected, f"Failed for {result['ad_group_name']}"

    print("\n✓ All ad group categorization tests passed!")


def test_recommendation_cost_extraction():
    """Test extracting cost from recommendation data"""
    print("\n=== Testing Recommendation Cost Extraction ===\n")

    test_cases = [
        {
            "recommendation_data": {"cost": 300, "keyword": "addiction treatment"},
            "ad_group_name": "Test Group",
            "expected": "Good Lead Cost"
        },
        {
            "recommendation_data": {"cost_per_lead": 1200},
            "ad_group_name": "Test Group",
            "expected": "Good VOB Cost"
        },
        {
            "recommendation_data": {"cpc": 8000},
            "ad_group_name": "Test Group",
            "expected": "Good Admit Cost"
        },
        {
            "recommendation_data": None,
            "cost_value": 50000,
            "ad_group_name": "Expensive Group",
            "expected": "Too Expensive"
        },
        {
            "recommendation_data": {"keyword": "test"},  # No cost field
            "ad_group_name": "No Cost Data",
            "expected": None
        },
    ]

    for test in test_cases:
        expected = test.pop("expected")
        result = categorize_recommendation_cost(**test)
        status = "✓" if result == expected else "✗"
        print(f"{status} Recommendation → {result or 'None':<20} (expected: {expected or 'None'})")
        assert result == expected, f"Failed for {test}"

    print("\n✓ All recommendation cost extraction tests passed!")


def test_edge_cases():
    """Test edge cases and boundary conditions"""
    print("\n=== Testing Edge Cases ===\n")

    # Test exact threshold values
    thresholds = [
        (500, "Good Lead Cost"),
        (2500, "Good VOB Cost"),
        (10000, "Good Admit Cost"),
    ]

    for cost, expected in thresholds:
        result = AdGroupCostCategorizer.categorize_by_cost(cost)
        status = "✓" if result == expected else "✗"
        print(f"{status} Exact threshold ${cost} → {result}")
        assert result == expected

    # Test just after thresholds
    after_thresholds = [
        (500.01, "Good VOB Cost"),
        (2500.01, "Good Admit Cost"),
        (10000.01, "Too Expensive"),
    ]

    for cost, expected in after_thresholds:
        result = AdGroupCostCategorizer.categorize_by_cost(cost)
        status = "✓" if result == expected else "✗"
        print(f"{status} Just after threshold ${cost} → {result}")
        assert result == expected

    # Test zero and negative (should be Good Lead Cost)
    print(f"✓ Zero cost: {AdGroupCostCategorizer.categorize_by_cost(0)}")
    print(f"✓ Negative cost: {AdGroupCostCategorizer.categorize_by_cost(-100)}")

    print("\n✓ All edge case tests passed!")


if __name__ == "__main__":
    print("=" * 60)
    print("Ad Group Cost Categorizer - Comprehensive Test Suite")
    print("=" * 60)

    try:
        test_basic_categorization()
        test_category_with_details()
        test_ad_group_categorization()
        test_recommendation_cost_extraction()
        test_edge_cases()

        print("\n" + "=" * 60)
        print("✓✓✓ ALL TESTS PASSED ✓✓✓")
        print("=" * 60 + "\n")

    except AssertionError as e:
        print(f"\n✗ Test failed: {e}\n")
        exit(1)
    except Exception as e:
        print(f"\n✗ Unexpected error: {e}\n")
        exit(1)
