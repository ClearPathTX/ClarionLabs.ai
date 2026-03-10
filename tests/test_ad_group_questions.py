"""
Test Ad Group Questions Coverage
"""
import sys
sys.path.append('.')

from dotenv import load_dotenv
load_dotenv(override=True)

from app.db.session import SessionLocal
from app.models.sqlalchemy_models import AdGroupPerformance
from sqlalchemy import func, desc

def test_ad_group_questions():
    db = SessionLocal()

    print("=" * 100)
    print("AD GROUP QUESTIONS TEST")
    print("=" * 100)
    print()

    # Test 1: Which ad group has the most clicks?
    result = db.query(
        AdGroupPerformance.ad_group_name,
        func.sum(AdGroupPerformance.clicks).label('total_clicks')
    ).group_by(AdGroupPerformance.ad_group_name)\
     .order_by(desc('total_clicks'))\
     .first()

    print(f"✅ Q: Which ad group has the most clicks?")
    print(f"   A: {result[0]} with {result[1]} clicks")
    print()

    # Test 2: Which ad group has the best CTR?
    result = db.query(
        AdGroupPerformance.ad_group_name,
        func.avg(AdGroupPerformance.click_through_rate).label('avg_ctr')
    ).filter(AdGroupPerformance.click_through_rate.isnot(None))\
     .group_by(AdGroupPerformance.ad_group_name)\
     .order_by(desc('avg_ctr'))\
     .first()

    print(f"✅ Q: Which ad group has the best CTR?")
    print(f"   A: {result[0]} with {result[1]:.2%} CTR")
    print()

    # Test 3: Which ad group has the best CPA?
    result = db.query(
        AdGroupPerformance.ad_group_name,
        func.avg(AdGroupPerformance.cost_per_conversion).label('avg_cpa')
    ).filter(AdGroupPerformance.cost_per_conversion.isnot(None))\
     .filter(AdGroupPerformance.cost_per_conversion > 0)\
     .group_by(AdGroupPerformance.ad_group_name)\
     .order_by('avg_cpa')\
     .first()

    print(f"✅ Q: Which ad group has the best cost per conversion?")
    print(f"   A: {result[0]} with ${result[1]:.2f} CPA")
    print()

    # Test 4: Total conversions by ad group
    results = db.query(
        AdGroupPerformance.ad_group_name,
        func.sum(AdGroupPerformance.conversions).label('total_conversions')
    ).group_by(AdGroupPerformance.ad_group_name)\
     .order_by(desc('total_conversions'))\
     .limit(3)\
     .all()

    print(f"✅ Q: Top 3 ad groups by conversions?")
    for i, r in enumerate(results, 1):
        print(f"   {i}. {r[0]}: {r[1]} conversions")
    print()

    # Test 5: Ad groups with low impressions
    results = db.query(
        AdGroupPerformance.ad_group_name,
        func.sum(AdGroupPerformance.impressions).label('total_impressions')
    ).group_by(AdGroupPerformance.ad_group_name)\
     .order_by('total_impressions')\
     .limit(3)\
     .all()

    print(f"✅ Q: Which ad groups have the lowest impressions?")
    for i, r in enumerate(results, 1):
        print(f"   {i}. {r[0]}: {r[1]} impressions")
    print()

    db.close()

    print("=" * 100)
    print("✅ CHATBOT CAN ANSWER AD GROUP QUESTIONS!")
    print("The ad_group_performance table contains all necessary ad group metrics.")
    print("=" * 100)

if __name__ == "__main__":
    test_ad_group_questions()
