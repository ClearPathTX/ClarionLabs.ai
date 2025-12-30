"""
Test Facility Matcher
Test how facility matcher handles "Wellness Haven" query
"""

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.core.config import settings
from app.llm.facility_matcher import FacilityMatcher

# Create database connection
engine = create_engine(settings.DATABASE_URI)
SessionLocal = sessionmaker(bind=engine)
db = SessionLocal()

print("=" * 80)
print("FACILITY MATCHER TEST")
print("=" * 80)

# Test facility matcher
matcher = FacilityMatcher(db)

test_queries = [
    "Wellness Haven",
    "Wellnesshaven",
    "wellness haven",
    "Wellness",
    "Haven",
]

for query in test_queries:
    print(f"\nTesting: '{query}'")
    print("-" * 80)

    try:
        results = matcher.match_facilities([query])

        if results:
            print(f"✅ Found {len(results)} match(es):")
            for i, match in enumerate(results, 1):
                print(f"\n  Match #{i}:")
                print(f"    Campaign ID: {match.get('campaign_id')}")
                print(f"    Campaign Name: {match.get('campaign_name')}")
                print(f"    Confidence: {match.get('confidence', 0):.2f}")
                print(f"    Match Type: {match.get('match_type', 'N/A')}")
        else:
            print("❌ No matches found")

    except Exception as e:
        print(f"❌ Error: {str(e)}")

print("\n" + "=" * 80)
print("CONCLUSION")
print("=" * 80)
print("Expected: ONLY 1 campaign match for 'Wellness Haven'")
print("Campaign: 'Wellness Haven | Leads-Search - CPTS' (ID: 22396777377)")
print()
print("If more than 1 match is found, the facility matcher is over-matching!")
print("=" * 80)

db.close()
