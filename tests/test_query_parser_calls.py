"""
Test Query Parser - Call Metrics Detection
Verify that the query parser correctly detects call-related queries
"""

import sys
sys.path.insert(0, '/Users/bencastro/Documents/ClearPath/clearpath-ml-analytics')

from app.llm.query_parser import QueryParser


def test_call_queries():
    """Test that call-related queries are correctly parsed"""
    print("=" * 80)
    print("Testing Query Parser - Call Metrics Detection")
    print("=" * 80)

    parser = QueryParser()

    test_queries = [
        "What state has the longest call times?",
        "Which state has the shortest call duration?",
        "Show me call metrics by state",
        "Compare call times across different states",
        "What are the average call durations?",
        "Which city has the most calls?",
        "Show me phone call statistics",
    ]

    print("\nTesting various call-related queries:\n")
    print(f"{'Query':<50} {'Metrics Detected':<30} {'✓/✗'}")
    print("-" * 80)

    for query in test_queries:
        result = parser.parse(query)
        metrics = result['metrics']
        has_calls = 'calls' in metrics

        status = "✅" if has_calls else "❌"
        print(f"{query:<50} {str(metrics):<30} {status}")

    print("\n" + "=" * 80)
    print("Testing Complete")
    print("=" * 80)

    # Detailed output for first query
    print("\n\nDetailed parse of: 'What state has the longest call times?'")
    print("-" * 80)
    result = parser.parse("What state has the longest call times?")
    for key, value in result.items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    test_call_queries()
