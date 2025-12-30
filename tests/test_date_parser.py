"""
Test Date Range Parser
Verify that date parsing works correctly for various formats
"""

from app.llm.query_parser import QueryParser

print("=" * 80)
print("DATE RANGE PARSER TEST")
print("=" * 80)

parser = QueryParser()

test_queries = [
    ("Wellness Haven oct 14-21 2025", "2025-10-14", "2025-10-21", 7),
    ("Wellness Haven october 14-21", "2025-10-14", "2025-10-21", 7),
    ("Show me last week", None, None, 7),
    ("Performance for last 30 days", None, None, 30),
    ("oct 17-24", "2025-10-17", "2025-10-24", 7),
]

all_passed = True

for query, expected_start, expected_end, expected_days in test_queries:
    print(f"\nTesting: '{query}'")
    print("-" * 80)

    try:
        result = parser.parse(query)
        date_info = result.get('date_range', {})

        start_date = date_info.get('start_date')
        end_date = date_info.get('end_date')
        days = date_info.get('days')

        print(f"  Parsed Date Range:")
        print(f"    Start: {start_date}")
        print(f"    End: {end_date}")
        print(f"    Days: {days}")
        print(f"    Description: {date_info.get('description', 'N/A')}")

        # Verify days
        if days != expected_days:
            print(f"  ❌ FAILED: Expected {expected_days} days, got {days}")
            all_passed = False
        else:
            print(f"  ✅ Days correct: {days}")

        # Verify dates if specified
        if expected_start and expected_end:
            start_str = start_date.isoformat() if start_date else None
            end_str = end_date.isoformat() if end_date else None

            if start_str != expected_start:
                print(f"  ❌ FAILED: Expected start {expected_start}, got {start_str}")
                all_passed = False
            elif end_str != expected_end:
                print(f"  ❌ FAILED: Expected end {expected_end}, got {end_str}")
                all_passed = False
            else:
                print(f"  ✅ Dates correct!")

    except Exception as e:
        print(f"  ❌ ERROR: {str(e)}")
        all_passed = False

print("\n" + "=" * 80)
print("CONCLUSION")
print("=" * 80)
if all_passed:
    print("✅ ALL TESTS PASSED - Date parser working correctly!")
else:
    print("❌ SOME TESTS FAILED - Date parser has issues!")
print("=" * 80)
