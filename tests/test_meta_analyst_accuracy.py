"""
Test Meta Ads AI Analyst for:
1. Accuracy - Does it return correct numbers from the database?
2. Data Isolation - When asking about Forward Recovery, does it mention other accounts?
"""

import os
import sys
import asyncio
import json
from datetime import datetime

# Add project root to path
sys.path.insert(0, '/Users/benjamincastro/Documents/GitHub/ClarionLabs.ai')

from dotenv import load_dotenv
load_dotenv()

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from urllib.parse import quote_plus

# Test configuration
TEST_QUESTIONS = [
    {
        "question": "How is Forward Recovery performing on Facebook ads?",
        "expected_account": "Forward Recovery",
        "expected_account_id": "1364220978822205",  # Forward Recovery (CP)
        "forbidden_accounts": ["Golden Road", "Cliffside", "Flagler", "Maple Moon", "Quest", "Stone River", "Crossroads", "Spark", "LA Wellness", "New Beginnings"],
        "expected_metrics": {
            "spend_range": (5000, 7000),  # $5,932.32
            "impressions_range": (60000, 70000),  # 65,282
            "clicks_range": (1800, 2200),  # 1,962
        }
    },
    {
        "question": "What are the CPL and CTR for Golden Road Recovery's Meta campaigns?",
        "expected_account": "Golden Road Recovery",
        "expected_account_id": "1467483301334573",
        "forbidden_accounts": ["Forward Recovery", "Cliffside", "Flagler", "Maple Moon", "Quest", "Stone River", "Crossroads", "Spark", "LA Wellness", "New Beginnings"],
        "expected_metrics": {
            "spend_range": (35000, 42000),  # $38,907.31
            "impressions_range": (800000, 900000),  # 830,191
            "clicks_range": (20000, 23000),  # 21,522
        }
    },
    {
        "question": "Give me recommendations to improve Forward Recovery's Facebook ad performance.",
        "expected_account": "Forward Recovery",
        "expected_account_id": "1364220978822205",
        "forbidden_accounts": ["Golden Road", "Cliffside", "Flagler", "Maple Moon", "Quest", "Stone River", "Crossroads", "Spark", "LA Wellness", "New Beginnings"],
        "check_recommendations": True  # Recommendations should be specific to Forward Recovery
    }
]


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


def check_data_isolation(response_text: str, forbidden_accounts: list) -> dict:
    """
    Check if response mentions forbidden accounts.
    Uses word boundary matching to avoid false positives like "Request" containing "quest".
    Returns dict with violations.
    """
    import re
    response_lower = response_text.lower()
    violations = []

    for account in forbidden_accounts:
        account_lower = account.lower()
        # Use word boundary regex to match whole words only
        # This prevents "Request" from matching "Quest"
        pattern = r'\b' + re.escape(account_lower) + r'\b'
        if re.search(pattern, response_lower):
            violations.append(account)

    return {
        "passed": len(violations) == 0,
        "violations": violations
    }


def check_accuracy(response_text: str, expected_metrics: dict) -> dict:
    """
    Check if response contains numbers within expected ranges.
    This is a basic check - looking for numbers in the response.
    """
    import re

    results = {}
    response_text = response_text.replace(',', '')  # Remove commas from numbers

    # Find all numbers in the response
    numbers = re.findall(r'\$?(\d+\.?\d*)', response_text)
    numbers = [float(n) for n in numbers if n]

    for metric, (min_val, max_val) in expected_metrics.items():
        # Check if any number in response falls within expected range
        found_in_range = any(min_val <= n <= max_val for n in numbers)
        results[metric] = {
            "expected_range": (min_val, max_val),
            "found_in_range": found_in_range
        }

    return results


async def run_test(question_config: dict, db_session) -> dict:
    """Run a single test question against the AI analyst."""
    from app.llm.insights_generator import InsightsGenerator

    generator = InsightsGenerator(db_session)

    print(f"\n{'='*60}")
    print(f"QUESTION: {question_config['question']}")
    print(f"Expected Account: {question_config['expected_account']}")
    print(f"{'='*60}")

    try:
        # Call the Meta insight generator
        result = await generator.generate_meta_insight(
            user_message=question_config['question'],
            account_ids=[question_config['expected_account_id']] if question_config.get('expected_account_id') else None,
            days=365,  # Use full data range
            include_creatives=False,
            compare_with_google=False,
            conversation_history=None
        )

        response_text = result.get('response', '')
        data_summary = result.get('data_summary', {})

        print(f"\n--- AI RESPONSE (first 1000 chars) ---")
        print(response_text[:1000])
        print("..." if len(response_text) > 1000 else "")

        print(f"\n--- DATA SUMMARY ---")
        print(json.dumps(data_summary, indent=2, default=str))

        # Check data isolation
        isolation_result = check_data_isolation(
            response_text,
            question_config.get('forbidden_accounts', [])
        )

        print(f"\n--- DATA ISOLATION CHECK ---")
        if isolation_result['passed']:
            print("✅ PASSED - No forbidden accounts mentioned")
        else:
            print(f"❌ FAILED - Found mentions of: {isolation_result['violations']}")

        # Check accuracy if expected metrics provided
        accuracy_result = None
        if question_config.get('expected_metrics'):
            accuracy_result = check_accuracy(response_text, question_config['expected_metrics'])
            print(f"\n--- ACCURACY CHECK ---")
            for metric, result_data in accuracy_result.items():
                if result_data['found_in_range']:
                    print(f"✅ {metric}: Found value in expected range {result_data['expected_range']}")
                else:
                    print(f"❌ {metric}: No value found in expected range {result_data['expected_range']}")

        return {
            "question": question_config['question'],
            "response": response_text,
            "data_summary": data_summary,
            "isolation_check": isolation_result,
            "accuracy_check": accuracy_result,
            "passed": isolation_result['passed']
        }

    except Exception as e:
        print(f"\n❌ ERROR: {str(e)}")
        import traceback
        traceback.print_exc()
        return {
            "question": question_config['question'],
            "error": str(e),
            "passed": False
        }


async def main():
    """Run all tests."""
    print("="*60)
    print("META ADS AI ANALYST ACCURACY & DATA ISOLATION TEST")
    print(f"Started: {datetime.now().isoformat()}")
    print("="*60)

    db_session = get_db_session()

    results = []
    for test_config in TEST_QUESTIONS:
        result = await run_test(test_config, db_session)
        results.append(result)

    # Summary
    print("\n" + "="*60)
    print("TEST SUMMARY")
    print("="*60)

    passed = sum(1 for r in results if r.get('passed', False))
    total = len(results)

    for i, result in enumerate(results, 1):
        status = "✅ PASS" if result.get('passed', False) else "❌ FAIL"
        print(f"{i}. {status} - {result['question'][:50]}...")
        if result.get('isolation_check', {}).get('violations'):
            print(f"   Isolation violations: {result['isolation_check']['violations']}")

    print(f"\nOverall: {passed}/{total} tests passed")

    db_session.close()

    return results


if __name__ == "__main__":
    asyncio.run(main())
