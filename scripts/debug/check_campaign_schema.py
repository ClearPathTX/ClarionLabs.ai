"""
Check the actual schema of campaign_performance table
"""
from sqlalchemy import create_engine, inspect

DATABASE_URL = "postgresql://postgres:$Shrugged552!@clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com:5432/clarion_postgres"

engine = create_engine(DATABASE_URL)
inspector = inspect(engine)

print("\n" + "="*100)
print("CAMPAIGN_PERFORMANCE TABLE - ACTUAL COLUMNS")
print("="*100 + "\n")

columns = inspector.get_columns('campaign_performance')

for i, col in enumerate(columns, 1):
    print(f"{i:2d}. {col['name']:35s} - {col['type']}")

print(f"\nTotal: {len(columns)} columns\n")
