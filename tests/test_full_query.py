"""
Test Full AI Query Pipeline
Test the complete query flow: parse → match → fetch → analyze
"""

import asyncio
from datetime import date
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.core.config import settings
from app.llm.insights_generator import InsightsGenerator

# Create database connection
engine = create_engine(settings.DATABASE_URI)
SessionLocal = sessionmaker(bind=engine)
db = SessionLocal()

print("=" * 80)
print("FULL AI QUERY PIPELINE TEST")
print("Testing: 'Wellness Haven oct 14-21 2025'")
print("=" * 80)

async def test_query():
    generator = InsightsGenerator(db)

    try:
        # This will use all our new logging
        result = await generator.generate_smart_insight(
            user_message="Wellness Haven oct 14-21 2025",
            conversation_history=None
        )

        print("\n" + "=" * 80)
        print("RESULT SUMMARY")
        print("=" * 80)
        print(f"Response Length: {len(result.get('response', ''))} characters")

        data_summary = result.get('data_summary', {})
        print(f"\nData Summary:")
        print(f"  Date Range: {data_summary.get('date_range', 'N/A')}")
        print(f"  Campaigns Analyzed: {data_summary.get('campaigns_analyzed', 'N/A')}")

        if 'metrics' in data_summary:
            metrics = data_summary['metrics']
            print(f"\nMetrics:")
            print(f"  Impressions: {metrics.get('total_impressions', 'N/A'):,}")
            print(f"  Clicks: {metrics.get('total_clicks', 'N/A'):,}")
            print(f"  Conversions: {metrics.get('total_conversions', 'N/A')}")
            print(f"  Cost: ${metrics.get('total_cost', 'N/A'):,.2f}")
            print(f"  ROAS: {metrics.get('overall_roas', 'N/A')}x")

        print("\n" + "=" * 80)
        print("EXPECTED VALUES (from verify_wellness_haven.py)")
        print("=" * 80)
        print("  Impressions: 2,517")
        print("  Clicks: 162")
        print("  Conversions: 9")
        print("  Cost: $7,951.84")
        print("  ROAS: 1.43x")
        print("  Campaigns: 1")

        print("\n" + "=" * 80)
        print("VERDICT")
        print("=" * 80)

        if 'metrics' in data_summary:
            metrics = data_summary['metrics']
            impressions = metrics.get('total_impressions', 0)
            clicks = metrics.get('total_clicks', 0)
            cost = metrics.get('total_cost', 0)

            if 2000 < impressions < 3000:
                print("✅ Impressions look correct!")
            else:
                print(f"❌ Impressions wrong: {impressions:,} (expected ~2,517)")

            if 150 < clicks < 180:
                print("✅ Clicks look correct!")
            else:
                print(f"❌ Clicks wrong: {clicks:,} (expected ~162)")

            if 7000 < cost < 9000:
                print("✅ Cost looks correct!")
            else:
                print(f"❌ Cost wrong: ${cost:,.2f} (expected ~$7,951)")
        else:
            print("❌ No metrics in response!")

    except Exception as e:
        print(f"\n❌ ERROR: {str(e)}")
        import traceback
        traceback.print_exc()

# Run the async function
asyncio.run(test_query())

db.close()
print("\n" + "=" * 80)
