#!/usr/bin/env python3
"""
Test script to validate the new universal weighted scoring logic.
Tests various scenarios to ensure the scoring works as expected.
"""

def calculate_outcome_score_test(change_data: dict) -> str:
    """
    Test version of the new outcome scoring function.
    """
    score = 0.0
    has_data = False

    # 1. Conversions change (40% weight) - PRIMARY METRIC
    conversions_change = change_data.get("conversions_change_pct")
    if conversions_change is not None:
        has_data = True
        if conversions_change > 5:
            score += 1.0 * 0.40  # +0.40
        elif conversions_change < -5:
            score -= 1.0 * 0.40  # -0.40

    # 2. Cost per conversion change (30% weight) - EFFICIENCY
    cost_per_conv_change = change_data.get("cost_per_conversion_change_pct")
    if cost_per_conv_change is None:
        # Try to calculate from raw metrics
        conversions_before = change_data.get("conversions_before")
        conversions_after = change_data.get("conversions_after")
        cost_before = change_data.get("cost_before")
        cost_after = change_data.get("cost_after")

        if (conversions_before and conversions_after and
            cost_before is not None and cost_after is not None and
            conversions_before > 0 and conversions_after > 0):

            cpa_before = cost_before / conversions_before
            cpa_after = cost_after / conversions_after
            cost_per_conv_change = ((cpa_after - cpa_before) / cpa_before) * 100

    if cost_per_conv_change is not None:
        has_data = True
        # Lower CPA is better, so negative change is positive
        if cost_per_conv_change < -5:
            score += 1.0 * 0.30  # +0.30
        elif cost_per_conv_change > 5:
            score -= 1.0 * 0.30  # -0.30

    # 3. CTR change (20% weight) - QUALITY INDICATOR
    ctr_change = change_data.get("ctr_change_pct")
    if ctr_change is None:
        # Try to calculate from raw metrics
        clicks_before = change_data.get("clicks_before")
        clicks_after = change_data.get("clicks_after")
        impressions_before = change_data.get("impressions_before")
        impressions_after = change_data.get("impressions_after")

        if (clicks_before is not None and clicks_after is not None and
            impressions_before and impressions_after and
            impressions_before > 0 and impressions_after > 0):

            ctr_before = (clicks_before / impressions_before) * 100
            ctr_after = (clicks_after / impressions_after) * 100
            ctr_change = ((ctr_after - ctr_before) / ctr_before) * 100

    if ctr_change is not None:
        has_data = True
        if ctr_change > 3:
            score += 1.0 * 0.20  # +0.20
        elif ctr_change < -3:
            score -= 1.0 * 0.20  # -0.20

    # 4. Clicks change (10% weight) - TRAFFIC DRIVER
    clicks_change = change_data.get("clicks_change_pct")
    if clicks_change is not None:
        has_data = True
        if clicks_change > 5:
            score += 1.0 * 0.10  # +0.10
        elif clicks_change < -5:
            score -= 1.0 * 0.10  # -0.10

    if not has_data:
        return "neutral"

    if score > 0:
        return "positive"
    elif score < 0:
        return "negative"
    else:
        return "neutral"


# Test Cases
test_cases = [
    {
        "name": "Example 1: Conv +8%, CPA -4%, CTR +2%, Clicks +3%",
        "data": {
            "conversions_change_pct": 8,
            "cost_per_conversion_change_pct": -4,
            "ctr_change_pct": 2,
            "clicks_change_pct": 3,
        },
        "expected": "positive",
    },
    {
        "name": "Example 2: Conv +2%, CPA +10%, CTR -4%, Clicks -8%",
        "data": {
            "conversions_change_pct": 2,
            "cost_per_conversion_change_pct": 10,
            "ctr_change_pct": -4,
            "clicks_change_pct": -8,
        },
        "expected": "negative",
    },
    {
        "name": "Example 3: Conv +10%, CPA +2%, CTR +2%, Clicks +3%",
        "data": {
            "conversions_change_pct": 10,
            "cost_per_conversion_change_pct": 2,
            "ctr_change_pct": 2,
            "clicks_change_pct": 3,
        },
        "expected": "positive",
    },
    {
        "name": "Example 4: Conv -12%, CPA -20%, CTR +15%, Clicks +25%",
        "data": {
            "conversions_change_pct": -12,
            "cost_per_conversion_change_pct": -20,
            "ctr_change_pct": 15,
            "clicks_change_pct": 25,
        },
        "expected": "positive",
    },
    {
        "name": "Example 5: Conv +7%, CPA -10%, CTR +5%, Clicks +8%",
        "data": {
            "conversions_change_pct": 7,
            "cost_per_conversion_change_pct": -10,
            "ctr_change_pct": 5,
            "clicks_change_pct": 8,
        },
        "expected": "positive",
    },
    {
        "name": "Example 6: Conv -8%, CPA +15%, CTR -5%, Clicks -10%",
        "data": {
            "conversions_change_pct": -8,
            "cost_per_conversion_change_pct": 15,
            "ctr_change_pct": -5,
            "clicks_change_pct": -10,
        },
        "expected": "negative",
    },
    {
        "name": "Example 7: Conv +3%, CPA +2%, CTR +1%, Clicks +2%",
        "data": {
            "conversions_change_pct": 3,
            "cost_per_conversion_change_pct": 2,
            "ctr_change_pct": 1,
            "clicks_change_pct": 2,
        },
        "expected": "neutral",
    },
    {
        "name": "Example 8: Conv +6%, CPA -3%, CTR +2.5%, Clicks +4%",
        "data": {
            "conversions_change_pct": 6,
            "cost_per_conversion_change_pct": -3,
            "ctr_change_pct": 2.5,
            "clicks_change_pct": 4,
        },
        "expected": "positive",
    },
    {
        "name": "Example 9: Calculate CPA from raw metrics",
        "data": {
            "conversions_before": 10,
            "conversions_after": 12,  # +20%
            "cost_before": 100,
            "cost_after": 110,  # +10%
            "ctr_change_pct": 2,
            "clicks_change_pct": 5,
        },
        "expected": "positive",
    },
    {
        "name": "Example 10: No data (should return neutral)",
        "data": {},
        "expected": "neutral",
    },
]


def run_tests():
    """Run all test cases and report results."""
    print("=" * 80)
    print("TESTING NEW UNIVERSAL WEIGHTED SCORING LOGIC")
    print("=" * 80)
    print()

    passed = 0
    failed = 0

    for test in test_cases:
        result = calculate_outcome_score_test(test["data"])
        is_pass = result == test["expected"]

        status = "✅ PASS" if is_pass else "❌ FAIL"
        if is_pass:
            passed += 1
        else:
            failed += 1

        print(f"{status}: {test['name']}")
        print(f"   Data: {test['data']}")
        print(f"   Expected: {test['expected']}, Got: {result}")
        print()

    print("=" * 80)
    print(f"RESULTS: {passed} passed, {failed} failed out of {len(test_cases)} tests")
    print("=" * 80)

    return failed == 0


if __name__ == "__main__":
    success = run_tests()
    exit(0 if success else 1)
