import os
from sqlalchemy import create_engine, text
from datetime import datetime, timedelta

# Database connection
db_url = os.getenv('MARKETING_DATABASE_URL')
engine = create_engine(db_url)

# Campaign ID from screenshot
campaign_id = 23027192055

# Last 7 days (matching the screenshot)
end_date = datetime.now()
start_date = end_date - timedelta(days=7)

with engine.connect() as conn:
    # Query campaign performance
    query = text('''
        SELECT
            SUM(impressions) as total_impressions,
            SUM(clicks) as total_clicks,
            SUM(conversions) as total_conversions,
            SUM(cost) as total_cost,
            AVG(quality_score) as avg_quality_score
        FROM campaign_performance
        WHERE campaign_id = :campaign_id
        AND date >= :start_date
        AND date <= :end_date
    ''')

    result = conn.execute(query, {
        'campaign_id': campaign_id,
        'start_date': start_date.date(),
        'end_date': end_date.date()
    }).fetchone()

    print('Campaign Performance (Last 7 Days):')
    print(f'Impressions: {result[0]}')
    print(f'Clicks: {result[1]}')
    print(f'Conversions: {result[2]}')
    print(f'Cost: ${result[3]:.2f}')
    print(f'Avg Quality Score: {result[4]:.2f}' if result[4] else 'N/A')

    # Calculate CTR and CPC
    if result[0] and result[1]:
        ctr = (result[1] / result[0]) * 100
        print(f'CTR: {ctr:.2f}%')

    if result[1] and result[3]:
        cpc = result[3] / result[1]
        print(f'Avg CPC: ${cpc:.2f}')

    # Query lead funnel
    print('\nLead Funnel:')
    funnel_query = text('''
        SELECT
            COUNT(CASE WHEN lead_id IS NOT NULL THEN 1 END) as leads,
            COUNT(CASE WHEN vob_status = 'verified' THEN 1 END) as vob_verified,
            COUNT(CASE WHEN admission_status = 'admitted' THEN 1 END) as admissions
        FROM lead_level_data
        WHERE campaign_id = :campaign_id
        AND date >= :start_date
        AND date <= :end_date
    ''')

    funnel_result = conn.execute(funnel_query, {
        'campaign_id': campaign_id,
        'start_date': start_date.date(),
        'end_date': end_date.date()
    }).fetchone()

    print(f'Leads: {funnel_result[0]}')
    print(f'VOB Verified: {funnel_result[1]}')
    print(f'Admissions: {funnel_result[2]}')
