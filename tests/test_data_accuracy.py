"""
Test script to verify data accuracy between database and LLM responses
"""
import asyncio
from datetime import date
from sqlalchemy import text
from app.db.session import SessionLocal
from app.llm.data_fetcher import EnhancedDataFetcher
from app.llm.facility_matcher import FacilityMatcher

async def test_wellness_haven_data():
    """Test Wellness Haven data accuracy"""
    db = SessionLocal()

    try:
        print("=" * 100)
        print("DATA ACCURACY TEST: Wellness Haven Oct 17-24, 2025")
        print("=" * 100)

        # 1. Get ACTUAL database totals
        print("\n1️⃣  DIRECT DATABASE QUERY (Ground Truth):")
        print("-" * 100)

        result = db.execute(text('''
            SELECT
                campaign_id,
                campaign_name,
                SUM(clicks) as total_clicks,
                SUM(impressions) as total_impressions,
                SUM(conversions) as total_conversions,
                SUM(cost_micros) / 1000000.0 as total_cost,
                SUM(conversion_value) as total_conv_value
            FROM ad_group_performance
            WHERE campaign_name LIKE '%Wellness%Haven%'
            AND date >= '2025-10-17' AND date <= '2025-10-24'
            GROUP BY campaign_id, campaign_name
        '''))

        db_totals = {
            'clicks': 0,
            'impressions': 0,
            'conversions': 0,
            'cost': 0,
            'conv_value': 0
        }

        for row in result:
            print(f"Campaign ID: {row[0]}")
            print(f"Campaign Name: {row[1]}")
            print(f"  Clicks: {row[2]}")
            print(f"  Impressions: {row[3]}")
            print(f"  Conversions: {row[4]}")
            print(f"  Cost: ${row[5]:.2f}")
            print(f"  Conversion Value: ${row[6]:.2f}")

            db_totals['clicks'] += row[2] or 0
            db_totals['impressions'] += row[3] or 0
            db_totals['conversions'] += row[4] or 0
            db_totals['cost'] += row[5] or 0
            db_totals['conv_value'] += row[6] or 0

        print("\n" + "=" * 100)
        print("DATABASE TOTALS (GROUND TRUTH):")
        print(f"  Total Clicks: {db_totals['clicks']}")
        print(f"  Total Impressions: {db_totals['impressions']}")
        print(f"  Total Conversions: {db_totals['conversions']}")
        print(f"  Total Cost: ${db_totals['cost']:.2f}")
        print(f"  Total Conversion Value: ${db_totals['conv_value']:.2f}")
        if db_totals['clicks'] > 0:
            print(f"  Actual CPC: ${db_totals['cost'] / db_totals['clicks']:.2f}")
        if db_totals['cost'] > 0:
            print(f"  Actual ROAS: {db_totals['conv_value'] / db_totals['cost']:.2f}x")

        # 2. Test FacilityMatcher
        print("\n\n2️⃣  FACILITY MATCHER TEST:")
        print("-" * 100)

        matcher = FacilityMatcher(db)
        matched = matcher.match_facilities(["Wellnesshaven"])

        print(f"Matched {len(matched)} campaign(s):")
        campaign_ids = []
        for match in matched:
            print(f"  - Campaign ID: {match['campaign_id']}")
            print(f"    Name: {match['campaign_name']}")
            print(f"    Confidence: {match['confidence']:.0%}")
            campaign_ids.append(match['campaign_id'])

        # 3. Test DataFetcher
        print("\n\n3️⃣  DATA FETCHER TEST:")
        print("-" * 100)

        fetcher = EnhancedDataFetcher(db)

        start_date = date(2025, 10, 17)
        end_date = date(2025, 10, 24)

        data = await fetcher.fetch_comprehensive_data(
            campaign_ids=campaign_ids,
            start_date=start_date,
            end_date=end_date,
            metrics_focus=['performance', 'conversions', 'cost', 'roas']
        )

        if 'ad_group_performance' in data and data['ad_group_performance']:
            fetcher_totals = {
                'clicks': sum(c['clicks'] for c in data['ad_group_performance']),
                'impressions': sum(c['impressions'] for c in data['ad_group_performance']),
                'conversions': sum(c['conversions'] for c in data['ad_group_performance']),
                'cost': sum(c['cost'] for c in data['ad_group_performance']),
                'conv_value': sum(c['conversion_value'] for c in data['ad_group_performance'])
            }

            print(f"DataFetcher returned {len(data['ad_group_performance'])} campaign(s)")
            print("\nFETCHER TOTALS:")
            print(f"  Total Clicks: {fetcher_totals['clicks']}")
            print(f"  Total Impressions: {fetcher_totals['impressions']}")
            print(f"  Total Conversions: {fetcher_totals['conversions']}")
            print(f"  Total Cost: ${fetcher_totals['cost']:.2f}")
            print(f"  Total Conversion Value: ${fetcher_totals['conv_value']:.2f}")

        # 4. Compare Results
        print("\n\n4️⃣  COMPARISON:")
        print("-" * 100)

        if 'ad_group_performance' in data and data['ad_group_performance']:
            discrepancies = []

            if fetcher_totals['clicks'] != db_totals['clicks']:
                diff = fetcher_totals['clicks'] - db_totals['clicks']
                discrepancies.append(f"  ❌ Clicks: Fetcher={fetcher_totals['clicks']}, DB={db_totals['clicks']} (diff: {diff:+d})")
            else:
                print(f"  ✅ Clicks match: {db_totals['clicks']}")

            if fetcher_totals['impressions'] != db_totals['impressions']:
                diff = fetcher_totals['impressions'] - db_totals['impressions']
                discrepancies.append(f"  ❌ Impressions: Fetcher={fetcher_totals['impressions']}, DB={db_totals['impressions']} (diff: {diff:+d})")
            else:
                print(f"  ✅ Impressions match: {db_totals['impressions']}")

            cost_diff = abs(fetcher_totals['cost'] - db_totals['cost'])
            if cost_diff > 0.01:  # Allow 1 cent rounding error
                discrepancies.append(f"  ❌ Cost: Fetcher=${fetcher_totals['cost']:.2f}, DB=${db_totals['cost']:.2f} (diff: ${cost_diff:.2f})")
            else:
                print(f"  ✅ Cost matches: ${db_totals['cost']:.2f}")

            if discrepancies:
                print("\n❌ DISCREPANCIES FOUND:")
                for disc in discrepancies:
                    print(disc)
            else:
                print("\n✅ ALL METRICS MATCH!")

        print("\n" + "=" * 100)
        print("TEST COMPLETE")
        print("=" * 100)

    finally:
        db.close()

if __name__ == "__main__":
    asyncio.run(test_wellness_haven_data())
