#!/usr/bin/env python3
import sys
sys.path.insert(0, '.')
from sqlalchemy import create_engine, text
import os
from dotenv import load_dotenv
load_dotenv()

db_url = f"postgresql://{os.getenv('POSTGRES_USER')}:{os.getenv('POSTGRES_PASSWORD')}@{os.getenv('POSTGRES_SERVER')}:{os.getenv('POSTGRES_PORT')}/{os.getenv('POSTGRES_DB')}"
engine = create_engine(db_url)

columns = [
    ('contact_name', 'VARCHAR(255)'),
    ('contact_phone', 'VARCHAR(50)'),
    ('contact_email', 'VARCHAR(255)'),
    ('contact_address', 'TEXT'),
    ('contact_city', 'VARCHAR(100)'),
    ('contact_state', 'VARCHAR(50)'),
    ('contact_zip', 'VARCHAR(20)'),
]

with engine.connect() as conn:
    for col_name, col_type in columns:
        try:
            conn.execute(text(f'ALTER TABLE power_dialer_leads ADD COLUMN IF NOT EXISTS {col_name} {col_type}'))
            conn.commit()
            print(f'Added: {col_name}')
        except Exception as e:
            print(f'Error with {col_name}: {e}')
    print('Done!')
