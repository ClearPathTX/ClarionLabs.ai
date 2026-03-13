"""
Query Parser Accuracy Test Harness

Measures actual accuracy of SmartQueryParser against a curated test dataset.
Provides:
- Precision/Recall/F1 for each field (facility, date, intent, metrics)
- Overall accuracy score
- Confidence calibration recommendations
- Detailed failure analysis

Usage:
    python -m app.llm.query_accuracy_test

    # Or with live Claude parsing (requires API key):
    python -m app.llm.query_accuracy_test --live
"""

import asyncio
import json
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Optional, Any, Tuple
from datetime import datetime
from loguru import logger

from app.llm.smart_query_parser import SmartQueryParser, ParsedQuery, DateRange
from app.llm.facility_registry import FacilityRegistry, Platform


# =============================================================================
# TEST DATASET
# =============================================================================
# Each test case has:
# - query: The user's natural language query
# - expected: The correct parse (what we expect the parser to return)
# - difficulty: easy/medium/hard (for analysis)
# - category: Type of test (facility, date, intent, typo, ambiguous, etc.)

TEST_CASES = [
    # ==========================================================================
    # EASY: Clear facility names, standard date ranges
    # ==========================================================================
    {
        "query": "How is Forward Recovery doing?",
        "expected": {
            "facilities": ["Forward Recovery"],
            "date_range_type": "relative",
            "date_range_value": "last_30_days",
            "intent": "performance",
            "metrics": [],
        },
        "difficulty": "easy",
        "category": "facility_basic",
    },
    {
        "query": "Show me Flagler performance last week",
        "expected": {
            "facilities": ["Flagler"],
            "date_range_type": "relative",
            "date_range_value": "last_7_days",
            "intent": "performance",
            "metrics": [],
        },
        "difficulty": "easy",
        "category": "facility_date",
    },
    {
        "query": "Golden Road Recovery conversions this month",
        "expected": {
            "facilities": ["Golden Road Recovery"],
            "date_range_type": "relative",
            "date_range_value": "this_month",
            "intent": "performance",
            "metrics": ["conversions"],
        },
        "difficulty": "easy",
        "category": "facility_metric",
    },
    {
        "query": "What's the CPA for Wellness Haven?",
        "expected": {
            "facilities": ["Wellness Haven"],
            "date_range_type": "relative",
            "date_range_value": "last_30_days",
            "intent": "performance",
            "metrics": ["cpa"],
        },
        "difficulty": "easy",
        "category": "metric_specific",
    },

    # ==========================================================================
    # MEDIUM: Typos, abbreviations, informal language
    # ==========================================================================
    {
        "query": "flaggler performnce lst wek",
        "expected": {
            "facilities": ["Flagler"],
            "date_range_type": "relative",
            "date_range_value": "last_7_days",
            "intent": "performance",
            "metrics": [],
        },
        "difficulty": "medium",
        "category": "typo_tolerance",
    },
    {
        "query": "fwd recovery stats",
        "expected": {
            "facilities": ["Forward Recovery"],
            "date_range_type": "relative",
            "date_range_value": "last_30_days",
            "intent": "performance",
            "metrics": [],
        },
        "difficulty": "medium",
        "category": "abbreviation",
    },
    {
        "query": "how's FR doing this week?",
        "expected": {
            "facilities": ["Forward Recovery"],
            "date_range_type": "relative",
            "date_range_value": "this_week",
            "intent": "performance",
            "metrics": [],
        },
        "difficulty": "medium",
        "category": "abbreviation",
    },
    {
        "query": "spark leads yesterday",
        "expected": {
            "facilities": ["Spark to Recovery"],
            "date_range_type": "relative",
            "date_range_value": "yesterday",
            "intent": "performance",
            "metrics": ["leads"],
        },
        "difficulty": "medium",
        "category": "abbreviation_date",
    },

    # ==========================================================================
    # MEDIUM: Comparisons
    # ==========================================================================
    {
        "query": "Compare Forward Recovery vs Flagler",
        "expected": {
            "facilities": ["Forward Recovery", "Flagler"],
            "date_range_type": "relative",
            "date_range_value": "last_30_days",
            "intent": "comparison",
            "metrics": [],
        },
        "difficulty": "medium",
        "category": "comparison",
    },
    {
        "query": "Which facility has the best CPA?",
        "expected": {
            "facilities": [],  # All facilities implied
            "date_range_type": "relative",
            "date_range_value": "last_30_days",
            "intent": "comparison",
            "metrics": ["cpa"],
        },
        "difficulty": "medium",
        "category": "comparison_all",
    },

    # ==========================================================================
    # MEDIUM: Specific date ranges
    # ==========================================================================
    {
        "query": "Forward Recovery performance from January 1 to January 15",
        "expected": {
            "facilities": ["Forward Recovery"],
            "date_range_type": "absolute",
            "intent": "performance",
            "metrics": [],
        },
        "difficulty": "medium",
        "category": "absolute_date",
    },
    {
        "query": "Flagler last 90 days",
        "expected": {
            "facilities": ["Flagler"],
            "date_range_type": "relative",
            "date_range_value": "last_90_days",
            "intent": "performance",
            "metrics": [],
        },
        "difficulty": "medium",
        "category": "custom_days",
    },

    # ==========================================================================
    # HARD: Complex queries, multiple intents
    # ==========================================================================
    {
        "query": "Why is Forward Recovery's CPA so high this week compared to last week?",
        "expected": {
            "facilities": ["Forward Recovery"],
            "date_range_type": "relative",
            "intent": "troubleshooting",
            "metrics": ["cpa"],
        },
        "difficulty": "hard",
        "category": "troubleshooting",
    },
    {
        "query": "What keywords should I add for Golden Road?",
        "expected": {
            "facilities": ["Golden Road Recovery"],
            "date_range_type": "relative",
            "date_range_value": "last_30_days",
            "intent": "recommendation",
            "metrics": [],
        },
        "difficulty": "hard",
        "category": "recommendation",
    },
    {
        "query": "Show me the worst performing campaigns across all facilities",
        "expected": {
            "facilities": [],  # All
            "date_range_type": "relative",
            "date_range_value": "last_30_days",
            "intent": "troubleshooting",
            "metrics": [],
        },
        "difficulty": "hard",
        "category": "aggregate",
    },

    # ==========================================================================
    # HARD: Ambiguous (should trigger clarification)
    # ==========================================================================
    {
        "query": "Show me performance",
        "expected": {
            "facilities": [],
            "should_clarify": True,
            "intent": "performance",
        },
        "difficulty": "hard",
        "category": "ambiguous_facility",
    },
    {
        "query": "How are things going?",
        "expected": {
            "facilities": [],
            "should_clarify": True,
            "intent": "performance",
        },
        "difficulty": "hard",
        "category": "ambiguous_vague",
    },
    {
        "query": "What's the data?",
        "expected": {
            "facilities": [],
            "should_clarify": True,
        },
        "difficulty": "hard",
        "category": "ambiguous_vague",
    },

    # ==========================================================================
    # EDGE CASES
    # ==========================================================================
    {
        "query": "Forward Recovery and Flagler and Golden Road last week",
        "expected": {
            "facilities": ["Forward Recovery", "Flagler", "Golden Road Recovery"],
            "date_range_type": "relative",
            "date_range_value": "last_7_days",
            "intent": "performance",
        },
        "difficulty": "hard",
        "category": "multi_facility",
    },
    {
        "query": "spend, impressions, and clicks for wellness haven",
        "expected": {
            "facilities": ["Wellness Haven"],
            "intent": "performance",
            "metrics": ["spend", "impressions", "clicks"],
        },
        "difficulty": "medium",
        "category": "multi_metric",
    },
]


# =============================================================================
# ACCURACY METRICS
# =============================================================================

@dataclass
class FieldAccuracy:
    """Accuracy metrics for a single field."""
    field_name: str
    correct: int = 0
    total: int = 0
    false_positives: int = 0
    false_negatives: int = 0

    @property
    def precision(self) -> float:
        if self.correct + self.false_positives == 0:
            return 0.0
        return self.correct / (self.correct + self.false_positives)

    @property
    def recall(self) -> float:
        if self.correct + self.false_negatives == 0:
            return 0.0
        return self.correct / (self.correct + self.false_negatives)

    @property
    def f1(self) -> float:
        if self.precision + self.recall == 0:
            return 0.0
        return 2 * (self.precision * self.recall) / (self.precision + self.recall)

    @property
    def accuracy(self) -> float:
        if self.total == 0:
            return 0.0
        return self.correct / self.total


@dataclass
class AccuracyReport:
    """Complete accuracy report."""
    total_tests: int = 0
    passed: int = 0
    failed: int = 0

    # Field-level accuracy
    facility_accuracy: FieldAccuracy = field(default_factory=lambda: FieldAccuracy("facility"))
    date_accuracy: FieldAccuracy = field(default_factory=lambda: FieldAccuracy("date_range"))
    intent_accuracy: FieldAccuracy = field(default_factory=lambda: FieldAccuracy("intent"))
    metric_accuracy: FieldAccuracy = field(default_factory=lambda: FieldAccuracy("metrics"))
    clarification_accuracy: FieldAccuracy = field(default_factory=lambda: FieldAccuracy("clarification"))

    # By difficulty
    easy_passed: int = 0
    easy_total: int = 0
    medium_passed: int = 0
    medium_total: int = 0
    hard_passed: int = 0
    hard_total: int = 0

    # Confidence calibration data
    confidence_buckets: Dict[str, List[bool]] = field(default_factory=lambda: {
        "0.0-0.2": [], "0.2-0.4": [], "0.4-0.6": [], "0.6-0.8": [], "0.8-1.0": []
    })

    # Failed test details
    failures: List[Dict] = field(default_factory=list)

    @property
    def overall_accuracy(self) -> float:
        if self.total_tests == 0:
            return 0.0
        return self.passed / self.total_tests

    def add_to_confidence_bucket(self, confidence: float, was_correct: bool):
        """Track confidence vs actual correctness for calibration."""
        if confidence < 0.2:
            self.confidence_buckets["0.0-0.2"].append(was_correct)
        elif confidence < 0.4:
            self.confidence_buckets["0.2-0.4"].append(was_correct)
        elif confidence < 0.6:
            self.confidence_buckets["0.4-0.6"].append(was_correct)
        elif confidence < 0.8:
            self.confidence_buckets["0.6-0.8"].append(was_correct)
        else:
            self.confidence_buckets["0.8-1.0"].append(was_correct)

    def get_calibration_analysis(self) -> Dict[str, Dict]:
        """Analyze confidence calibration."""
        analysis = {}
        for bucket, results in self.confidence_buckets.items():
            if results:
                actual_accuracy = sum(results) / len(results)
                bucket_midpoint = (float(bucket.split("-")[0]) + float(bucket.split("-")[1])) / 2
                analysis[bucket] = {
                    "count": len(results),
                    "actual_accuracy": round(actual_accuracy, 3),
                    "expected_accuracy": bucket_midpoint,
                    "calibration_error": round(abs(actual_accuracy - bucket_midpoint), 3),
                    "is_overconfident": actual_accuracy < bucket_midpoint,
                }
        return analysis


# =============================================================================
# VALIDATION FUNCTIONS
# =============================================================================

def normalize_facility_name(name: str) -> str:
    """Normalize facility name for comparison."""
    return name.lower().strip().replace("-", " ").replace("_", " ")


def compare_facilities(parsed: List[str], expected: List[str]) -> Tuple[bool, int, int]:
    """
    Compare parsed facilities to expected.

    Returns: (is_correct, false_positives, false_negatives)
    """
    parsed_normalized = {normalize_facility_name(f) for f in parsed}
    expected_normalized = {normalize_facility_name(f) for f in expected}

    # Check for matches (allowing for variations)
    matched = set()
    for p in parsed_normalized:
        for e in expected_normalized:
            # Check if one contains the other or high similarity
            if p in e or e in p or p == e:
                matched.add(e)
                break

    false_positives = len(parsed_normalized) - len(matched)
    false_negatives = len(expected_normalized) - len(matched)
    is_correct = false_positives == 0 and false_negatives == 0

    return is_correct, false_positives, false_negatives


def compare_date_range(parsed: DateRange, expected_type: str, expected_value: Optional[str] = None) -> bool:
    """Compare parsed date range to expected."""
    if parsed.type != expected_type:
        return False

    if expected_value and parsed.value:
        # Normalize date range values
        parsed_value = parsed.value.lower().replace("-", "_")
        expected_normalized = expected_value.lower().replace("-", "_")
        return parsed_value == expected_normalized

    return True


def compare_metrics(parsed: List[str], expected: List[str]) -> Tuple[bool, int, int]:
    """Compare parsed metrics to expected."""
    parsed_normalized = {m.lower().strip() for m in parsed}
    expected_normalized = {m.lower().strip() for m in expected}

    # Allow for metric aliases (e.g., "cost" == "spend")
    metric_aliases = {
        "cost": "spend",
        "spend": "cost",
        "cpl": "cost_per_lead",
        "cost_per_lead": "cpl",
        "cpa": "cost_per_acquisition",
        "cost_per_acquisition": "cpa",
        "leads": "conversions",
        "conversions": "leads",
    }

    matched = 0
    for p in parsed_normalized:
        p_alias = metric_aliases.get(p, p)
        if p in expected_normalized or p_alias in expected_normalized:
            matched += 1

    for e in expected_normalized:
        e_alias = metric_aliases.get(e, e)
        if e in parsed_normalized or e_alias in parsed_normalized:
            pass  # Already counted

    false_positives = len(parsed_normalized) - matched
    false_negatives = len(expected_normalized) - matched
    is_correct = false_positives == 0 and false_negatives == 0

    return is_correct, false_positives, false_negatives


def evaluate_test_case(
    parsed: ParsedQuery,
    expected: Dict,
    report: AccuracyReport
) -> bool:
    """
    Evaluate a single test case and update the report.

    Returns True if the test passed (all fields correct).
    """
    all_correct = True

    # 1. Evaluate facilities
    expected_facilities = expected.get("facilities", [])
    facility_correct, fp, fn = compare_facilities(parsed.facilities, expected_facilities)
    report.facility_accuracy.total += 1
    if facility_correct:
        report.facility_accuracy.correct += 1
    else:
        all_correct = False
    report.facility_accuracy.false_positives += fp
    report.facility_accuracy.false_negatives += fn

    # 2. Evaluate date range
    expected_date_type = expected.get("date_range_type", "relative")
    expected_date_value = expected.get("date_range_value")
    date_correct = compare_date_range(parsed.date_range, expected_date_type, expected_date_value)
    report.date_accuracy.total += 1
    if date_correct:
        report.date_accuracy.correct += 1
    else:
        all_correct = False

    # 3. Evaluate intent
    expected_intent = expected.get("intent", "performance")
    intent_correct = parsed.intent.lower() == expected_intent.lower()
    report.intent_accuracy.total += 1
    if intent_correct:
        report.intent_accuracy.correct += 1
    else:
        all_correct = False

    # 4. Evaluate metrics
    expected_metrics = expected.get("metrics", [])
    if expected_metrics:  # Only evaluate if metrics were expected
        metrics_correct, fp, fn = compare_metrics(parsed.metrics, expected_metrics)
        report.metric_accuracy.total += 1
        if metrics_correct:
            report.metric_accuracy.correct += 1
        else:
            all_correct = False
        report.metric_accuracy.false_positives += fp
        report.metric_accuracy.false_negatives += fn

    # 5. Evaluate clarification (if expected)
    if expected.get("should_clarify"):
        report.clarification_accuracy.total += 1
        if parsed.needs_clarification():
            report.clarification_accuracy.correct += 1
        else:
            all_correct = False

    return all_correct


# =============================================================================
# MOCK PARSER FOR OFFLINE TESTING
# =============================================================================

class MockSmartQueryParser:
    """
    Mock parser that simulates Claude responses for offline testing.

    Uses heuristics to parse queries without calling Claude API.
    This allows testing the validation harness without API costs.
    """

    def __init__(self, platform: str = "google"):
        self.platform = platform
        self.registry = FacilityRegistry.get_instance()

    async def parse(self, query: str, available_accounts: List[Dict], conversation_context: Optional[Dict] = None) -> ParsedQuery:
        """Mock parse using simple heuristics."""
        query_lower = query.lower()

        # Extract facilities
        facilities = []
        account_ids = []
        for facility in self.registry.get_all_facilities():
            name_lower = facility.canonical_name.lower()
            if name_lower in query_lower:
                facilities.append(facility.canonical_name)
                if self.platform == "google":
                    account_ids.extend(facility.google_customer_ids)
                else:
                    account_ids.extend(facility.meta_account_ids)
            else:
                # Check variations
                for variation in facility.variations:
                    if variation.lower() in query_lower:
                        facilities.append(facility.canonical_name)
                        if self.platform == "google":
                            account_ids.extend(facility.google_customer_ids)
                        else:
                            account_ids.extend(facility.meta_account_ids)
                        break

        # Extract date range
        date_range = self._extract_date_range(query_lower)

        # Extract intent
        intent = self._extract_intent(query_lower)

        # Extract metrics
        metrics = self._extract_metrics(query_lower)

        # Determine confidence and clarification
        confidence = 0.8
        ambiguity = None
        suggested_clarification = None

        if not facilities and "all" not in query_lower and "every" not in query_lower:
            confidence = 0.5
            ambiguity = "facility"
            suggested_clarification = "Which facility would you like to analyze?"

        return ParsedQuery(
            raw_query=query,
            facilities=facilities,
            account_ids=account_ids,
            metrics=metrics,
            date_range=date_range,
            intent=intent,
            confidence=confidence,
            ambiguity=ambiguity,
            suggested_clarification=suggested_clarification,
            parse_method="mock",
        )

    def _extract_date_range(self, query: str) -> DateRange:
        """Extract date range from query."""
        if "yesterday" in query:
            return DateRange(type="relative", value="yesterday")
        elif "today" in query:
            return DateRange(type="relative", value="today")
        elif "this week" in query:
            return DateRange(type="relative", value="this_week")
        elif "last week" in query or "lst wek" in query:
            return DateRange(type="relative", value="last_7_days")
        elif "this month" in query:
            return DateRange(type="relative", value="this_month")
        elif "last month" in query:
            return DateRange(type="relative", value="last_month")
        elif "last 90" in query or "90 days" in query:
            return DateRange(type="relative", value="last_90_days")
        elif "january" in query or "february" in query:
            return DateRange(type="absolute", value=None)
        else:
            return DateRange(type="relative", value="last_30_days")

    def _extract_intent(self, query: str) -> str:
        """Extract intent from query."""
        if "compare" in query or "vs" in query or "versus" in query:
            return "comparison"
        elif "why" in query or "problem" in query or "issue" in query or "worst" in query:
            return "troubleshooting"
        elif "should" in query or "recommend" in query or "suggest" in query:
            return "recommendation"
        else:
            return "performance"

    def _extract_metrics(self, query: str) -> List[str]:
        """Extract metrics from query."""
        metrics = []
        metric_keywords = {
            "cpa": ["cpa", "cost per acquisition", "cost per conversion"],
            "cpl": ["cpl", "cost per lead"],
            "spend": ["spend", "cost", "budget"],
            "conversions": ["conversions", "conversion"],
            "leads": ["leads", "lead"],
            "clicks": ["clicks", "click"],
            "impressions": ["impressions", "impression"],
            "ctr": ["ctr", "click through rate"],
        }

        for metric, keywords in metric_keywords.items():
            for keyword in keywords:
                if keyword in query:
                    metrics.append(metric)
                    break

        return metrics


# =============================================================================
# MAIN VALIDATION RUNNER
# =============================================================================

async def run_validation(use_live_parser: bool = False, platform: str = "google") -> AccuracyReport:
    """
    Run the validation suite.

    Args:
        use_live_parser: If True, use actual Claude API. If False, use mock parser.
        platform: "google" or "meta"

    Returns:
        AccuracyReport with detailed results
    """
    report = AccuracyReport()

    # Initialize parser
    if use_live_parser:
        parser = SmartQueryParser(platform=platform)
        logger.info("Using LIVE Claude parser (API calls will be made)")
    else:
        parser = MockSmartQueryParser(platform=platform)
        logger.info("Using MOCK parser (no API calls)")

    # Get available accounts
    registry = FacilityRegistry.get_instance()
    if platform == "google":
        available_accounts = registry.get_available_accounts_for_parser(Platform.GOOGLE)
    else:
        available_accounts = registry.get_available_accounts_for_parser(Platform.META)

    logger.info(f"Running {len(TEST_CASES)} test cases...")

    for i, test_case in enumerate(TEST_CASES):
        query = test_case["query"]
        expected = test_case["expected"]
        difficulty = test_case["difficulty"]
        category = test_case["category"]

        report.total_tests += 1

        # Track by difficulty
        if difficulty == "easy":
            report.easy_total += 1
        elif difficulty == "medium":
            report.medium_total += 1
        else:
            report.hard_total += 1

        try:
            # Parse the query
            parsed = await parser.parse(query, available_accounts)

            # Evaluate
            test_passed = evaluate_test_case(parsed, expected, report)

            # Track confidence calibration
            report.add_to_confidence_bucket(parsed.confidence, test_passed)

            if test_passed:
                report.passed += 1
                if difficulty == "easy":
                    report.easy_passed += 1
                elif difficulty == "medium":
                    report.medium_passed += 1
                else:
                    report.hard_passed += 1
            else:
                report.failed += 1
                report.failures.append({
                    "query": query,
                    "category": category,
                    "difficulty": difficulty,
                    "expected": expected,
                    "parsed": {
                        "facilities": parsed.facilities,
                        "date_range": asdict(parsed.date_range),
                        "intent": parsed.intent,
                        "metrics": parsed.metrics,
                        "confidence": parsed.confidence,
                        "needs_clarification": parsed.needs_clarification(),
                    }
                })

            status = "✓" if test_passed else "✗"
            logger.debug(f"[{i+1}/{len(TEST_CASES)}] {status} {query[:50]}...")

        except Exception as e:
            report.failed += 1
            report.failures.append({
                "query": query,
                "category": category,
                "difficulty": difficulty,
                "error": str(e),
            })
            logger.error(f"Error parsing query '{query}': {e}")

    return report


def print_report(report: AccuracyReport):
    """Print a formatted accuracy report."""
    print("\n" + "=" * 70)
    print("QUERY PARSER ACCURACY REPORT")
    print("=" * 70)

    print(f"\n📊 OVERALL RESULTS")
    print(f"   Total tests:     {report.total_tests}")
    print(f"   Passed:          {report.passed} ({report.overall_accuracy:.1%})")
    print(f"   Failed:          {report.failed}")

    print(f"\n📈 BY DIFFICULTY")
    if report.easy_total > 0:
        print(f"   Easy:   {report.easy_passed}/{report.easy_total} ({report.easy_passed/report.easy_total:.1%})")
    if report.medium_total > 0:
        print(f"   Medium: {report.medium_passed}/{report.medium_total} ({report.medium_passed/report.medium_total:.1%})")
    if report.hard_total > 0:
        print(f"   Hard:   {report.hard_passed}/{report.hard_total} ({report.hard_passed/report.hard_total:.1%})")

    print(f"\n🎯 FIELD-LEVEL ACCURACY")
    fields = [
        ("Facility", report.facility_accuracy),
        ("Date Range", report.date_accuracy),
        ("Intent", report.intent_accuracy),
        ("Metrics", report.metric_accuracy),
        ("Clarification", report.clarification_accuracy),
    ]

    for name, acc in fields:
        if acc.total > 0:
            print(f"\n   {name}:")
            print(f"      Accuracy:  {acc.accuracy:.1%} ({acc.correct}/{acc.total})")
            if hasattr(acc, 'precision') and (acc.false_positives > 0 or acc.false_negatives > 0):
                print(f"      Precision: {acc.precision:.1%}")
                print(f"      Recall:    {acc.recall:.1%}")
                print(f"      F1 Score:  {acc.f1:.1%}")

    print(f"\n📐 CONFIDENCE CALIBRATION")
    calibration = report.get_calibration_analysis()
    if calibration:
        print("   Bucket      | Count | Actual | Expected | Error | Status")
        print("   " + "-" * 55)
        for bucket, data in calibration.items():
            status = "⚠️ Over" if data["is_overconfident"] else "✓ Good"
            print(f"   {bucket:10} | {data['count']:5} | {data['actual_accuracy']:5.1%}  | {data['expected_accuracy']:5.1%}    | {data['calibration_error']:.2f}  | {status}")

    if report.failures:
        print(f"\n❌ FAILURES ({len(report.failures)})")
        for failure in report.failures[:5]:  # Show first 5
            print(f"\n   Query: \"{failure['query']}\"")
            print(f"   Category: {failure['category']} ({failure['difficulty']})")
            if "error" in failure:
                print(f"   Error: {failure['error']}")
            else:
                print(f"   Expected: {failure['expected'].get('facilities', [])}")
                print(f"   Got:      {failure['parsed']['facilities']}")

        if len(report.failures) > 5:
            print(f"\n   ... and {len(report.failures) - 5} more failures")

    print("\n" + "=" * 70)


# =============================================================================
# CLI ENTRY POINT
# =============================================================================

def main():
    """Main entry point."""
    import argparse

    parser = argparse.ArgumentParser(description="Test query parser accuracy")
    parser.add_argument("--live", action="store_true", help="Use live Claude API")
    parser.add_argument("--platform", default="google", choices=["google", "meta"])
    parser.add_argument("--verbose", "-v", action="store_true", help="Verbose output")
    args = parser.parse_args()

    if args.verbose:
        logger.remove()
        logger.add(lambda msg: print(msg), level="DEBUG")
    else:
        logger.remove()
        logger.add(lambda msg: print(msg), level="INFO")

    # Run validation
    report = asyncio.run(run_validation(use_live_parser=args.live, platform=args.platform))

    # Print report
    print_report(report)

    # Return exit code based on accuracy
    if report.overall_accuracy >= 0.9:
        return 0
    elif report.overall_accuracy >= 0.8:
        return 1
    else:
        return 2


if __name__ == "__main__":
    exit(main())
