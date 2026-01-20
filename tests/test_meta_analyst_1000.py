"""
Comprehensive 1000-Question Test Suite for Meta Ads AI Analyst

Tests:
1. ACCURACY - Does the AI return correct numbers from the database?
2. DATA ISOLATION - Does asking about Account A ever mention Account B?

Run with: python tests/test_meta_analyst_1000.py
"""

import os
import sys
import asyncio
import json
import re
import random
from datetime import datetime
from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass

# Add project root to path
sys.path.insert(0, '/Users/benjamincastro/Documents/GitHub/ClarionLabs.ai')

from dotenv import load_dotenv
load_dotenv('.env')

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from urllib.parse import quote_plus


# =============================================================================
# ACCOUNT DATA (from database)
# =============================================================================

ACCOUNTS = [
    {
        "name": "Flagler Health",
        "account_id": "2015927855912915",
        "spend": 39193.97,
        "impressions": 1725212,
        "clicks": 41083,
        "ctr": 4.42,
        "cpc": 1.86,
        "cpm": 71.36,
        "campaigns": 2,
        "adsets": 7,
        "ads": 53,
        "short_name": "Flagler"
    },
    {
        "name": "Golden Road Recovery",
        "account_id": "1467483301334573",
        "spend": 38907.31,
        "impressions": 830191,
        "clicks": 21522,
        "ctr": 4.84,
        "cpc": 2.21,
        "cpm": 80.58,
        "campaigns": 5,
        "adsets": 11,
        "ads": 47,
        "short_name": "Golden Road"
    },
    {
        "name": "LA Wellness Haven",
        "account_id": "823482156921775",
        "spend": 18027.60,
        "impressions": 822430,
        "clicks": 13972,
        "ctr": 4.32,
        "cpc": 2.61,
        "cpm": 74.49,
        "campaigns": 2,
        "adsets": 4,
        "ads": 24,
        "short_name": "LA Wellness"
    },
    {
        "name": "Quest Behavioral Health",
        "account_id": "595271280243691",
        "spend": 15905.65,
        "impressions": 439646,
        "clicks": 12153,
        "ctr": 6.54,
        "cpc": 1.51,
        "cpm": 58.07,
        "campaigns": 2,
        "adsets": 2,
        "ads": 13,
        "short_name": "Quest"
    },
    {
        "name": "New Beginnings",
        "account_id": "1331164431785692",
        "spend": 6948.73,
        "impressions": 327127,
        "clicks": 6746,
        "ctr": 5.25,
        "cpc": 1.95,
        "cpm": 73.27,
        "campaigns": 1,
        "adsets": 2,
        "ads": 14,
        "short_name": "New Beginnings"
    },
    {
        "name": "Stone River",
        "account_id": "1353055653031891",
        "spend": 6448.47,
        "impressions": 179935,
        "clicks": 4235,
        "ctr": 3.68,
        "cpc": 2.09,
        "cpm": 55.13,
        "campaigns": 1,
        "adsets": 2,
        "ads": 15,
        "short_name": "Stone River"
    },
    {
        "name": "Crossroads",
        "account_id": "1541014343887377",
        "spend": 6014.35,
        "impressions": 239673,
        "clicks": 7954,
        "ctr": 6.10,
        "cpc": 1.28,
        "cpm": 49.19,
        "campaigns": 1,
        "adsets": 2,
        "ads": 15,
        "short_name": "Crossroads"
    },
    {
        "name": "Cliffside Ad",
        "account_id": "837172225683276",
        "spend": 5972.83,
        "impressions": 132738,
        "clicks": 3154,
        "ctr": 4.41,
        "cpc": 2.18,
        "cpm": 73.37,
        "campaigns": 1,
        "adsets": 4,
        "ads": 30,
        "short_name": "Cliffside"
    },
    {
        "name": "Forward Recovery (CP)",
        "account_id": "1364220978822205",
        "spend": 5932.32,
        "impressions": 65282,
        "clicks": 1962,
        "ctr": 4.92,
        "cpc": 3.49,
        "cpm": 128.66,
        "campaigns": 1,
        "adsets": 4,
        "ads": 31,
        "short_name": "Forward Recovery"
    },
    {
        "name": "Spark to Recovery Ads Account",
        "account_id": "1284034163491080",
        "spend": 3400.55,
        "impressions": 64762,
        "clicks": 1706,
        "ctr": 9.47,
        "cpc": 1.88,
        "cpm": 69.38,
        "campaigns": 1,
        "adsets": 2,
        "ads": 14,
        "short_name": "Spark"
    }
]


# =============================================================================
# QUESTION TEMPLATES
# =============================================================================

# Question categories with templates
QUESTION_TEMPLATES = {
    "performance_overview": [
        "How is {name} performing on Facebook ads?",
        "What's the overall performance of {name}'s Meta campaigns?",
        "Give me an overview of {name}'s Facebook advertising performance.",
        "How are {name}'s Meta ads doing?",
        "Summarize {name}'s Facebook ad performance.",
        "What's the status of {name}'s Meta advertising?",
        "How well is {name} performing on Instagram and Facebook?",
        "Tell me about {name}'s Meta Ads performance.",
        "What does {name}'s Facebook ad data look like?",
        "Give me a performance summary for {name}.",
    ],
    "spend_metrics": [
        "How much has {name} spent on Facebook ads?",
        "What is {name}'s total Meta ad spend?",
        "How much money has {name} invested in Facebook advertising?",
        "What's the ad budget utilization for {name}?",
        "Tell me about {name}'s Facebook advertising spend.",
        "How much has {name} spent on Meta campaigns?",
        "What's {name}'s total investment in Facebook ads?",
        "Give me {name}'s Meta ad spending details.",
        "How much is {name} spending on social media ads?",
        "What's the total ad expenditure for {name}?",
    ],
    "impressions_reach": [
        "How many impressions has {name} generated?",
        "What's {name}'s total reach on Facebook?",
        "How many people have seen {name}'s ads?",
        "What's the impression count for {name}'s Meta campaigns?",
        "Tell me about {name}'s ad visibility metrics.",
        "How many times have {name}'s ads been shown?",
        "What's {name}'s total ad exposure?",
        "How many eyeballs has {name} reached?",
        "What's the reach and impressions for {name}?",
        "Give me {name}'s impression data.",
    ],
    "clicks_engagement": [
        "How many clicks has {name} gotten on their Facebook ads?",
        "What's {name}'s click performance?",
        "How many people clicked on {name}'s ads?",
        "What's the click count for {name}'s Meta campaigns?",
        "Tell me about {name}'s ad engagement.",
        "How many link clicks has {name} received?",
        "What's {name}'s click volume?",
        "How engaged are users with {name}'s ads?",
        "Give me {name}'s click metrics.",
        "How many ad clicks does {name} have?",
    ],
    "ctr_analysis": [
        "What's {name}'s click-through rate?",
        "What is the CTR for {name}'s Facebook ads?",
        "How good is {name}'s CTR on Meta?",
        "Tell me about {name}'s click-through rate performance.",
        "What's {name}'s CTR compared to their historical average?",
        "Is {name}'s CTR good?",
        "How is {name}'s CTR performing?",
        "What click-through rate is {name} achieving?",
        "Give me the CTR for {name}.",
        "What's the click-through rate for {name}'s campaigns?",
    ],
    "cpc_analysis": [
        "What's {name}'s cost per click?",
        "How much is {name} paying per click?",
        "What is the CPC for {name}'s Facebook ads?",
        "What's {name}'s average CPC?",
        "How efficient is {name}'s cost per click?",
        "Tell me about {name}'s CPC.",
        "What's the cost per click for {name}?",
        "How much does each click cost {name}?",
        "Give me {name}'s CPC metrics.",
        "What's {name} paying for clicks?",
    ],
    "cpm_analysis": [
        "What's {name}'s CPM on Facebook?",
        "How much is {name} paying per thousand impressions?",
        "What is the CPM for {name}'s Meta ads?",
        "What's {name}'s cost per mille?",
        "Tell me about {name}'s CPM efficiency.",
        "How efficient is {name}'s CPM?",
        "What's the cost per thousand impressions for {name}?",
        "Give me {name}'s CPM data.",
        "How much does reach cost for {name}?",
        "What CPM is {name} achieving?",
    ],
    "recommendations": [
        "How can {name} improve their Facebook ad performance?",
        "What recommendations do you have for {name}'s Meta campaigns?",
        "Give me suggestions to improve {name}'s Facebook ads.",
        "What should {name} do to get better results?",
        "How can {name} optimize their Meta advertising?",
        "What changes would improve {name}'s ad performance?",
        "Give me optimization tips for {name}.",
        "What's your advice for improving {name}'s campaigns?",
        "How should {name} improve their targeting?",
        "What would you recommend {name} change?",
    ],
    "creative_analysis": [
        "How are {name}'s ad creatives performing?",
        "What creative is working best for {name}?",
        "Analyze {name}'s ad creative performance.",
        "Which ads are performing best for {name}?",
        "Tell me about {name}'s top performing creatives.",
        "What ad images work best for {name}?",
        "Give me creative insights for {name}.",
        "How effective are {name}'s ad visuals?",
        "What creative recommendations do you have for {name}?",
        "Which creative formats work for {name}?",
    ],
    "campaign_breakdown": [
        "Break down {name}'s campaign performance.",
        "How are each of {name}'s campaigns doing?",
        "Give me a campaign-level breakdown for {name}.",
        "Which campaigns are performing best for {name}?",
        "Tell me about {name}'s individual campaigns.",
        "How do {name}'s campaigns compare to each other?",
        "What's the performance by campaign for {name}?",
        "Analyze {name}'s campaigns individually.",
        "Which of {name}'s campaigns should be scaled?",
        "Give me campaign insights for {name}.",
    ],
    "adset_analysis": [
        "How are {name}'s ad sets performing?",
        "Which ad sets work best for {name}?",
        "Give me ad set performance for {name}.",
        "Analyze {name}'s ad set targeting.",
        "What's the best performing ad set for {name}?",
        "How should {name} optimize their ad sets?",
        "Tell me about {name}'s ad set performance.",
        "Which targeting is working for {name}?",
        "Break down {name}'s ad set metrics.",
        "Give me ad set recommendations for {name}.",
    ],
    "efficiency_metrics": [
        "How efficient is {name}'s Facebook advertising?",
        "Is {name} getting good ROI from Meta ads?",
        "How cost-effective are {name}'s campaigns?",
        "What's the efficiency of {name}'s ad spend?",
        "Is {name} spending their ad budget wisely?",
        "How can {name} get more for their money?",
        "What's {name}'s advertising efficiency?",
        "Are {name}'s ads cost-effective?",
        "How well is {name} using their budget?",
        "Give me efficiency metrics for {name}.",
    ],
    "trend_analysis": [
        "How has {name}'s performance trended over time?",
        "Is {name}'s Facebook ad performance improving?",
        "What trends do you see in {name}'s data?",
        "How has {name}'s CTR changed over time?",
        "Is {name}'s spend trending up or down?",
        "What's the performance trajectory for {name}?",
        "Give me trend analysis for {name}.",
        "How is {name}'s performance evolving?",
        "What historical patterns exist for {name}?",
        "Show me {name}'s performance trends.",
    ],
    "budget_recommendations": [
        "Should {name} increase their Facebook ad budget?",
        "How should {name} allocate their ad budget?",
        "What budget changes would help {name}?",
        "Is {name} spending enough on Meta ads?",
        "How can {name} better allocate their spend?",
        "Give me budget recommendations for {name}.",
        "Should {name} spend more or less?",
        "What's the optimal budget for {name}?",
        "How should {name} distribute their budget?",
        "What budget strategy do you recommend for {name}?",
    ],
    "targeting_analysis": [
        "How is {name}'s audience targeting performing?",
        "Who is {name}'s best audience?",
        "What targeting improvements would help {name}?",
        "Analyze {name}'s audience performance.",
        "Which demographics work best for {name}?",
        "How should {name} adjust their targeting?",
        "Give me targeting insights for {name}.",
        "What audience segments work for {name}?",
        "Who should {name} be targeting?",
        "How can {name} improve their targeting?",
    ],
    "issues_problems": [
        "What issues exist with {name}'s Facebook ads?",
        "What problems should {name} address?",
        "What's wrong with {name}'s Meta campaigns?",
        "What's hurting {name}'s ad performance?",
        "What issues do you see for {name}?",
        "What needs fixing in {name}'s campaigns?",
        "What's the biggest problem for {name}?",
        "Where is {name} losing money?",
        "What inefficiencies exist for {name}?",
        "What should {name} fix first?",
    ],
    "comparison_internal": [
        "Compare {name}'s campaigns against each other.",
        "Which ads perform best vs worst for {name}?",
        "Compare {name}'s ad sets.",
        "What's {name}'s best vs worst performing campaign?",
        "How do {name}'s different ads compare?",
        "Compare performance across {name}'s ad groups.",
        "Which creative works better for {name}?",
        "Compare {name}'s targeting approaches.",
        "What's working vs not working for {name}?",
        "Compare {name}'s results across campaigns.",
    ],
    "quick_stats": [
        "Give me quick stats for {name}.",
        "What are {name}'s key metrics?",
        "Summarize {name}'s numbers.",
        "Give me the highlights for {name}.",
        "What are the main stats for {name}?",
        "Quick overview of {name}'s metrics.",
        "Key performance indicators for {name}?",
        "Top-line numbers for {name}?",
        "Give me {name}'s main KPIs.",
        "Summary stats for {name}?",
    ],
    "detailed_analysis": [
        "Give me a detailed analysis of {name}'s Facebook ads.",
        "Deep dive into {name}'s Meta performance.",
        "Comprehensive review of {name}'s campaigns.",
        "Full analysis of {name}'s advertising.",
        "In-depth look at {name}'s Facebook data.",
        "Thorough breakdown of {name}'s performance.",
        "Complete analysis of {name}'s Meta ads.",
        "Detailed breakdown for {name}.",
        "Full report on {name}'s advertising.",
        "Comprehensive overview of {name}.",
    ],
    "action_items": [
        "What actions should {name} take right now?",
        "What's the priority fix for {name}?",
        "What should {name} do first?",
        "Give me action items for {name}.",
        "What immediate changes should {name} make?",
        "What's the most impactful change for {name}?",
        "Priority recommendations for {name}?",
        "What should {name} focus on?",
        "Next steps for {name}?",
        "Immediate actions for {name}?",
    ],
}


# =============================================================================
# TEST GENERATION
# =============================================================================

@dataclass
class TestQuestion:
    """A single test question with validation criteria."""
    question: str
    account_name: str
    account_id: str
    forbidden_accounts: List[str]
    expected_metrics: Dict[str, Tuple[float, float]]  # metric -> (min, max)
    category: str
    question_id: int


def get_forbidden_accounts(account_name: str) -> List[str]:
    """Get list of all account names except the target."""
    all_names = []
    for acc in ACCOUNTS:
        if acc['name'] != account_name:
            all_names.append(acc['name'])
            all_names.append(acc['short_name'])
    # Remove duplicates while preserving order
    seen = set()
    result = []
    for name in all_names:
        if name.lower() not in seen:
            seen.add(name.lower())
            result.append(name)
    return result


def get_expected_metrics(account: dict, category: str) -> Dict[str, Tuple[float, float]]:
    """Get expected metric ranges for validation based on category."""
    # Allow 20% tolerance for range validation
    tolerance = 0.20

    metrics = {}

    if category in ["performance_overview", "quick_stats", "detailed_analysis"]:
        # Should mention spend
        metrics["spend_range"] = (
            account['spend'] * (1 - tolerance),
            account['spend'] * (1 + tolerance)
        )

    if category in ["spend_metrics", "efficiency_metrics", "budget_recommendations"]:
        metrics["spend_range"] = (
            account['spend'] * (1 - tolerance),
            account['spend'] * (1 + tolerance)
        )

    if category in ["impressions_reach", "performance_overview"]:
        metrics["impressions_range"] = (
            account['impressions'] * (1 - tolerance),
            account['impressions'] * (1 + tolerance)
        )

    if category in ["clicks_engagement", "performance_overview"]:
        metrics["clicks_range"] = (
            account['clicks'] * (1 - tolerance),
            account['clicks'] * (1 + tolerance)
        )

    if category in ["ctr_analysis"]:
        metrics["ctr_range"] = (
            account['ctr'] * (1 - tolerance),
            account['ctr'] * (1 + tolerance)
        )

    if category in ["cpc_analysis", "efficiency_metrics"]:
        metrics["cpc_range"] = (
            account['cpc'] * (1 - tolerance),
            account['cpc'] * (1 + tolerance)
        )

    if category in ["cpm_analysis", "efficiency_metrics"]:
        metrics["cpm_range"] = (
            account['cpm'] * (1 - tolerance),
            account['cpm'] * (1 + tolerance)
        )

    return metrics


def generate_test_questions(count: int = 1000) -> List[TestQuestion]:
    """Generate test questions covering all accounts and categories."""
    questions = []
    question_id = 1

    categories = list(QUESTION_TEMPLATES.keys())

    # Calculate questions per account per category
    questions_per_account = count // len(ACCOUNTS)
    questions_per_category = questions_per_account // len(categories)

    for account in ACCOUNTS:
        for category, templates in QUESTION_TEMPLATES.items():
            # Use multiple templates per category
            for i in range(questions_per_category):
                template = templates[i % len(templates)]

                # Use different name variants
                name_variants = [account['name'], account['short_name']]
                name = name_variants[i % len(name_variants)]

                question_text = template.format(name=name)

                test = TestQuestion(
                    question=question_text,
                    account_name=account['name'],
                    account_id=account['account_id'],
                    forbidden_accounts=get_forbidden_accounts(account['name']),
                    expected_metrics=get_expected_metrics(account, category),
                    category=category,
                    question_id=question_id
                )
                questions.append(test)
                question_id += 1

                if question_id > count:
                    return questions

    # Fill remaining with random questions
    while len(questions) < count:
        account = random.choice(ACCOUNTS)
        category = random.choice(categories)
        template = random.choice(QUESTION_TEMPLATES[category])
        name = random.choice([account['name'], account['short_name']])

        question_text = template.format(name=name)

        test = TestQuestion(
            question=question_text,
            account_name=account['name'],
            account_id=account['account_id'],
            forbidden_accounts=get_forbidden_accounts(account['name']),
            expected_metrics=get_expected_metrics(account, category),
            category=category,
            question_id=question_id
        )
        questions.append(test)
        question_id += 1

    return questions


# =============================================================================
# VALIDATION FUNCTIONS
# =============================================================================

def check_data_isolation(response_text: str, forbidden_accounts: List[str]) -> dict:
    """
    Check if response mentions forbidden accounts.
    Uses word boundary matching to avoid false positives.
    """
    response_lower = response_text.lower()
    violations = []

    for account in forbidden_accounts:
        account_lower = account.lower()
        # Use word boundary regex to match whole words only
        pattern = r'\b' + re.escape(account_lower) + r'\b'
        if re.search(pattern, response_lower):
            violations.append(account)

    return {
        "passed": len(violations) == 0,
        "violations": violations
    }


def check_accuracy(response_text: str, expected_metrics: Dict[str, Tuple[float, float]]) -> dict:
    """
    Check if response contains numbers within expected ranges.
    """
    if not expected_metrics:
        return {"passed": True, "results": {}}

    # Remove commas and dollar signs from numbers
    clean_text = response_text.replace(',', '').replace('$', '')

    # Find all numbers in the response
    numbers = re.findall(r'(\d+\.?\d*)', clean_text)
    numbers = [float(n) for n in numbers if n]

    results = {}
    all_passed = True

    for metric, (min_val, max_val) in expected_metrics.items():
        # Check if any number in response falls within expected range
        found_in_range = any(min_val <= n <= max_val for n in numbers)
        results[metric] = {
            "expected_range": (min_val, max_val),
            "found_in_range": found_in_range
        }
        if not found_in_range:
            all_passed = False

    return {"passed": all_passed, "results": results}


# =============================================================================
# DATABASE CONNECTION
# =============================================================================

def get_db_session():
    """Create database session."""
    password = quote_plus(os.getenv('POSTGRES_PASSWORD', ''))
    host = os.getenv('POSTGRES_SERVER')
    port = os.getenv('POSTGRES_PORT', '5432')
    db = os.getenv('POSTGRES_DB')
    user = os.getenv('POSTGRES_USER')

    url = f'postgresql://{user}:{password}@{host}:{port}/{db}'
    engine = create_engine(url)
    Session = sessionmaker(bind=engine)
    return Session()


# =============================================================================
# TEST RUNNER
# =============================================================================

async def run_single_test(test: TestQuestion, db_session, verbose: bool = False) -> dict:
    """Run a single test question against the AI analyst."""
    from app.llm.insights_generator import InsightsGenerator

    generator = InsightsGenerator(db_session)

    try:
        result = await generator.generate_meta_insight(
            user_message=test.question,
            account_ids=[test.account_id],
            days=365,
            include_creatives=False,
            compare_with_google=False,
            conversation_history=None
        )

        response_text = result.get('response', '')

        # Check data isolation
        isolation_result = check_data_isolation(response_text, test.forbidden_accounts)

        # Check accuracy
        accuracy_result = check_accuracy(response_text, test.expected_metrics)

        passed = isolation_result['passed']
        # Note: We're focusing on isolation - accuracy is secondary

        if verbose:
            status = "✅" if passed else "❌"
            print(f"{status} Q{test.question_id}: {test.question[:60]}...")
            if not passed:
                print(f"   Violations: {isolation_result['violations']}")

        return {
            "question_id": test.question_id,
            "question": test.question,
            "account_name": test.account_name,
            "category": test.category,
            "response": response_text[:500],  # Truncate for storage
            "isolation_passed": isolation_result['passed'],
            "isolation_violations": isolation_result['violations'],
            "accuracy_passed": accuracy_result['passed'],
            "accuracy_results": accuracy_result['results'],
            "passed": passed
        }

    except Exception as e:
        if verbose:
            print(f"❌ Q{test.question_id}: ERROR - {str(e)[:100]}")
        return {
            "question_id": test.question_id,
            "question": test.question,
            "account_name": test.account_name,
            "category": test.category,
            "error": str(e),
            "passed": False
        }


async def run_tests(
    questions: List[TestQuestion],
    batch_size: int = 5,
    verbose: bool = True,
    max_tests: Optional[int] = None
) -> List[dict]:
    """Run all test questions."""
    db_session = get_db_session()
    results = []

    tests_to_run = questions[:max_tests] if max_tests else questions
    total = len(tests_to_run)

    print(f"\n{'='*70}")
    print(f"RUNNING {total} TESTS")
    print(f"{'='*70}\n")

    # Run in batches to avoid overwhelming the API
    for i in range(0, total, batch_size):
        batch = tests_to_run[i:i+batch_size]
        batch_results = []

        for test in batch:
            result = await run_single_test(test, db_session, verbose=verbose)
            batch_results.append(result)

        results.extend(batch_results)

        # Progress update
        completed = len(results)
        passed = sum(1 for r in results if r.get('passed', False))
        isolation_passed = sum(1 for r in results if r.get('isolation_passed', False))

        print(f"\n--- Progress: {completed}/{total} tests completed ---")
        print(f"    Isolation Pass Rate: {isolation_passed}/{completed} ({isolation_passed/completed*100:.1f}%)")
        print()

    db_session.close()
    return results


def print_summary(results: List[dict]):
    """Print test summary."""
    total = len(results)
    passed = sum(1 for r in results if r.get('passed', False))
    isolation_passed = sum(1 for r in results if r.get('isolation_passed', False))
    accuracy_passed = sum(1 for r in results if r.get('accuracy_passed', False))
    errors = sum(1 for r in results if 'error' in r)

    print(f"\n{'='*70}")
    print(f"TEST SUMMARY")
    print(f"{'='*70}")
    print(f"Total Tests:       {total}")
    print(f"Overall Passed:    {passed} ({passed/total*100:.1f}%)")
    print(f"Isolation Passed:  {isolation_passed} ({isolation_passed/total*100:.1f}%)")
    print(f"Accuracy Passed:   {accuracy_passed} ({accuracy_passed/total*100:.1f}%)")
    print(f"Errors:            {errors} ({errors/total*100:.1f}%)")

    # Breakdown by category
    categories = {}
    for r in results:
        cat = r.get('category', 'unknown')
        if cat not in categories:
            categories[cat] = {'total': 0, 'passed': 0, 'isolation_passed': 0}
        categories[cat]['total'] += 1
        if r.get('passed', False):
            categories[cat]['passed'] += 1
        if r.get('isolation_passed', False):
            categories[cat]['isolation_passed'] += 1

    print(f"\n{'='*70}")
    print(f"BREAKDOWN BY CATEGORY")
    print(f"{'='*70}")
    for cat, data in sorted(categories.items()):
        rate = data['isolation_passed'] / data['total'] * 100 if data['total'] > 0 else 0
        print(f"{cat}: {data['isolation_passed']}/{data['total']} isolation passed ({rate:.1f}%)")

    # Breakdown by account
    accounts = {}
    for r in results:
        acc = r.get('account_name', 'unknown')
        if acc not in accounts:
            accounts[acc] = {'total': 0, 'passed': 0, 'isolation_passed': 0}
        accounts[acc]['total'] += 1
        if r.get('passed', False):
            accounts[acc]['passed'] += 1
        if r.get('isolation_passed', False):
            accounts[acc]['isolation_passed'] += 1

    print(f"\n{'='*70}")
    print(f"BREAKDOWN BY ACCOUNT")
    print(f"{'='*70}")
    for acc, data in sorted(accounts.items()):
        rate = data['isolation_passed'] / data['total'] * 100 if data['total'] > 0 else 0
        print(f"{acc}: {data['isolation_passed']}/{data['total']} isolation passed ({rate:.1f}%)")

    # List failures
    failures = [r for r in results if not r.get('isolation_passed', False)]
    if failures:
        print(f"\n{'='*70}")
        print(f"ISOLATION FAILURES ({len(failures)} total)")
        print(f"{'='*70}")
        for f in failures[:20]:  # Show first 20 failures
            print(f"Q{f['question_id']}: {f['question'][:60]}...")
            print(f"   Account: {f['account_name']}")
            if f.get('isolation_violations'):
                print(f"   Violations: {f['isolation_violations']}")
            if f.get('error'):
                print(f"   Error: {f['error'][:100]}")
            print()
        if len(failures) > 20:
            print(f"... and {len(failures) - 20} more failures")


def save_results(results: List[dict], filename: str = None):
    """Save test results to JSON file."""
    if not filename:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"tests/results/meta_analyst_1000_results_{timestamp}.json"

    # Ensure directory exists
    os.makedirs(os.path.dirname(filename), exist_ok=True)

    with open(filename, 'w') as f:
        json.dump({
            'timestamp': datetime.now().isoformat(),
            'total_tests': len(results),
            'passed': sum(1 for r in results if r.get('passed', False)),
            'isolation_passed': sum(1 for r in results if r.get('isolation_passed', False)),
            'results': results
        }, f, indent=2, default=str)

    print(f"\nResults saved to: {filename}")


# =============================================================================
# MAIN
# =============================================================================

async def main():
    """Run the 1000-question test suite."""
    print("="*70)
    print("META ADS AI ANALYST - 1000 QUESTION TEST SUITE")
    print(f"Started: {datetime.now().isoformat()}")
    print("="*70)

    # Generate test questions
    print("\nGenerating 1000 test questions...")
    questions = generate_test_questions(1000)
    print(f"Generated {len(questions)} questions across {len(ACCOUNTS)} accounts")

    # Show sample questions
    print("\nSample questions:")
    for i in range(5):
        q = questions[i]
        print(f"  {q.question_id}. [{q.category}] {q.question}")

    # Run tests
    results = await run_tests(
        questions,
        batch_size=5,
        verbose=True,
        max_tests=None  # Set to a number for quick testing
    )

    # Print summary
    print_summary(results)

    # Save results
    save_results(results)

    print(f"\n{'='*70}")
    print(f"Completed: {datetime.now().isoformat()}")
    print(f"{'='*70}")

    return results


if __name__ == "__main__":
    asyncio.run(main())
