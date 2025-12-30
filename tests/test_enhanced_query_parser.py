"""
Test Enhanced Query Parser

Tests all new features:
- Entity extraction (states, ZIP codes, keywords, outcomes)
- Aggregation detection (median, max, min, total, average)
- Dimension detection (group by state, keyword, landing page)
- Comparison operators (>, <, =)

Run: python3 Test/test_enhanced_query_parser.py
"""

import sys
import os

# Add app to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.llm.query_parser import QueryParser
from pprint import pprint

def test_query(parser, question):
    """Test a single query and print results"""
    print(f"\n{'='*80}")
    print(f"Question: {question}")
    print(f"{'='*80}")
    result = parser.parse(question)
    print(f"\nParsed Result:")
    pprint(result, width=100)
    return result

def main():
    """Test enhanced query parser with all 70+ question types"""
    parser = QueryParser()

    print("\n" + "="*80)
    print("🧪 ENHANCED QUERY PARSER TEST SUITE")
    print("="*80)

    # Test Call Duration Queries
    print("\n\n📞 CALL DURATION-FOCUSED QUERIES")
    print("="*80)

    test_query(parser, "Which state had the longest average call duration of all time?")
    test_query(parser, "What was the single longest call duration ever recorded?")
    test_query(parser, "What campaign had the highest average call duration?")
    test_query(parser, "Which keyword produced the longest calls?")
    test_query(parser, "Which city had the shortest calls on average?")
    test_query(parser, "What is the median call duration per state?")
    test_query(parser, "How many calls lasted more than 10 minutes?")
    test_query(parser, "What's the total call duration by state?")

    # Test Geography Queries
    print("\n\n📍 GEOGRAPHY QUERIES")
    print("="*80)

    test_query(parser, "Which state had the most calls?")
    test_query(parser, "Show me all calls from Florida")
    test_query(parser, "Which states had average call durations above 5 minutes?")
    test_query(parser, "What's the average duration per ZIP code?")
    test_query(parser, "Show me calls from ZIP code 33435")

    # Test Campaign Queries
    print("\n\n📣 CAMPAIGN QUERIES")
    print("="*80)

    test_query(parser, "Which campaign generated the most calls overall?")
    test_query(parser, "Which campaign had the longest average duration?")
    test_query(parser, "Show me campaign 12345 performance")
    test_query(parser, "What's the average call duration per campaign?")

    # Test Keyword Queries
    print("\n\n🔑 KEYWORD QUERIES")
    print("="*80)

    test_query(parser, "What keyword appears most frequently?")
    test_query(parser, "Which keyword produced the highest average call duration?")
    test_query(parser, "Show me performance for keyword 'rehab center'")
    test_query(parser, "What's the total number of calls per keyword?")

    # Test Landing Page Queries
    print("\n\n🌐 LANDING PAGE QUERIES")
    print("="*80)

    test_query(parser, "Which landing page generated the most calls?")
    test_query(parser, "Which landing page had the longest average duration?")
    test_query(parser, "What's the average call duration per landing page?")

    # Test Call Outcome Queries
    print("\n\n🎯 CALL OUTCOME QUERIES")
    print("="*80)

    test_query(parser, "What's the breakdown of call outcomes by state?")
    test_query(parser, "Show me total calls by outcome type")
    test_query(parser, "How many completed calls were there?")

    # Test Complex/Combined Queries
    print("\n\n⚡ COMPLEX/COMBINED QUERIES")
    print("="*80)

    test_query(parser, "Which campaign in Florida had the longest calls?")
    test_query(parser, "What keyword generated the most completed calls in Texas?")
    test_query(parser, "Which campaign had the most calls from ZIP 33435?")
    test_query(parser, "Show me calls longer than 10 minutes from California")
    test_query(parser, "What's the top 10 keywords by call duration?")

    # Test Aggregation Detection
    print("\n\n📊 AGGREGATION TYPE DETECTION")
    print("="*80)

    queries_by_aggregation = {
        'average': "What's the average call duration?",
        'total': "What's the total call duration by state?",
        'median': "What is the median call duration per state?",
        'max': "What was the longest call ever?",
        'min': "Which city had the shortest calls?",
        'count': "How many calls were there?",
    }

    for agg_type, query in queries_by_aggregation.items():
        result = test_query(parser, query)
        detected_agg = result['aggregation']
        status = "✅" if detected_agg == agg_type else "❌"
        print(f"\n{status} Expected: {agg_type}, Got: {detected_agg}")

    # Test Dimension Detection
    print("\n\n📐 DIMENSION DETECTION")
    print("="*80)

    dimension_queries = {
        'state': "Show me calls by state",
        'campaign': "Show me calls per campaign",
        'keyword': "Show me calls by keyword",
        'landing_page': "Show me calls by landing page",
        'outcome': "Show me calls by outcome",
        'city': "Show me calls per city",
    }

    for expected_dim, query in dimension_queries.items():
        result = test_query(parser, query)
        detected_dims = result['dimensions']
        status = "✅" if expected_dim in detected_dims else "❌"
        print(f"\n{status} Expected: {expected_dim}, Got: {detected_dims}")

    # Test Comparison Operators
    print("\n\n⚖️ COMPARISON OPERATOR DETECTION")
    print("="*80)

    comparison_queries = [
        ("Show me calls longer than 10 minutes", "greater", 600),
        ("Show me calls above 5 minutes", "greater", 300),
        ("Show me calls shorter than 2 minutes", "less", 120),
        ("Show me the top 10 campaigns", "top_n", 10),
    ]

    for query, expected_op, expected_val in comparison_queries:
        result = test_query(parser, query)
        comparisons = result['comparisons']
        if comparisons:
            detected_op = comparisons[0]['operator']
            detected_val = comparisons[0]['value_seconds'] if 'value_seconds' in comparisons[0] else comparisons[0]['value']
            status = "✅" if detected_op == expected_op and detected_val == expected_val else "❌"
            print(f"\n{status} Expected: {expected_op} {expected_val}, Got: {detected_op} {detected_val}")
        else:
            print(f"\n❌ Expected: {expected_op}, Got: No comparisons detected")

    # Test Entity Extraction
    print("\n\n🏷️ ENTITY EXTRACTION")
    print("="*80)

    entity_queries = [
        ("Show me calls from Florida", {'states': ['FL']}),
        ("Show me calls from CA", {'states': ['CA']}),
        ("Show me calls from ZIP code 33435", {'zip_codes': ['33435']}),
        ("Show me campaign 12345", {'campaign_ids': [12345]}),
        ("Show me keyword 'rehab center'", {'keywords': ['rehab center']}),
        ("Show me completed calls", {'outcomes': ['completed']}),
    ]

    for query, expected_entities in entity_queries:
        result = test_query(parser, query)
        entities = result['entities']

        all_match = True
        for entity_type, expected_values in expected_entities.items():
            if entity_type in entities and entities[entity_type] == expected_values:
                print(f"\n✅ {entity_type}: {expected_values}")
            else:
                print(f"\n❌ {entity_type} - Expected: {expected_values}, Got: {entities.get(entity_type, [])}")
                all_match = False

    print("\n\n" + "="*80)
    print("✅ ENHANCED QUERY PARSER TEST COMPLETE")
    print("="*80 + "\n")

if __name__ == "__main__":
    main()
