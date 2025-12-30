"""
Generate corrected Campaign Performance model based on actual database schema
"""
from sqlalchemy import create_engine, inspect

DATABASE_URL = "postgresql://postgres:$Shrugged552!@clarion-postgres.cnqa0yi2ao9u.us-east-2.rds.amazonaws.com:5432/clarion_postgres"

engine = create_engine(DATABASE_URL)
inspector = inspect(engine)

print("# Copy this into sqlalchemy_models.py to replace the CampaignPerformance class\n")
print("class CampaignPerformance(Base):")
print("    __tablename__ = 'campaign_performance'\n")

columns = inspector.get_columns('campaign_performance')

type_map = {
    'INTEGER': 'Integer',
    'BIGINT': 'BigInteger',
    'VARCHAR': 'String',
    'DOUBLE PRECISION': 'Double',
    'TIMESTAMP': 'DateTime',
    'TIMESTAMP WITHOUT TIME ZONE': 'DateTime',
    'DATE': 'Date',
    'BOOLEAN': 'Boolean',
}

for col in columns:
    col_name = col['name']
    col_type = str(col['type'])

    # Map SQL types to SQLAlchemy types
    sa_type = type_map.get(col_type, 'String')

    # Special handling
    if col_name == 'id':
        print(f"    {col_name} = Column({sa_type}, primary_key=True, index=True)")
    elif col_name in ['customer_id', 'campaign_id', 'campaign_status', 'date']:
        print(f"    {col_name} = Column({sa_type}, index=True)")
    elif col_name in ['created_at', 'updated_at']:
        print(f"    {col_name} = Column({sa_type}, default=datetime.utcnow)")
    else:
        print(f"    {col_name} = Column({sa_type})")

print("\n    __table_args__ = (")
print("        Index('ix_campaign_perf_customer_date', 'customer_id', 'date'),")
print("        Index('ix_campaign_perf_campaign_date', 'campaign_id', 'date'),")
print("        Index('ix_campaign_perf_type_date', 'campaign_type', 'date'),")
print("    )")
