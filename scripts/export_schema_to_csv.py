#!/usr/bin/env python3
"""
Export AWS Warehouse Database Schema to CSV
Connects to google_ads_warehouse and extracts all tables and columns
"""

import os
import sys
import csv
from pathlib import Path

# Add parent directory to path to import app modules
sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import create_engine, inspect, MetaData
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

def get_database_uri():
    """Construct database URI from environment variables"""
    server = os.getenv("POSTGRES_SERVER")
    user = os.getenv("POSTGRES_USER")
    password = os.getenv("POSTGRES_PASSWORD")
    db = os.getenv("POSTGRES_DB")
    port = os.getenv("POSTGRES_PORT", "5432")

    return f"postgresql://{user}:{password}@{server}:{port}/{db}"

def export_schema_to_csv(output_file="database_schema.csv"):
    """
    Extract all tables and columns from the database and save to CSV

    Args:
        output_file: Name of the CSV file to create
    """
    print("Connecting to AWS Google Ads Warehouse...")

    # Create database connection
    database_uri = get_database_uri()
    engine = create_engine(database_uri, pool_pre_ping=True)

    # Create inspector to examine database schema
    inspector = inspect(engine)

    # Get all table names
    table_names = inspector.get_table_names()
    print(f"Found {len(table_names)} tables in database")

    # Prepare CSV data
    csv_data = []
    csv_data.append(["Table Name", "Column Name", "Data Type", "Nullable", "Primary Key", "Default Value"])

    # Iterate through each table
    for table_name in sorted(table_names):
        print(f"Processing table: {table_name}")

        # Get columns for this table
        columns = inspector.get_columns(table_name)

        # Get primary key info
        pk_constraint = inspector.get_pk_constraint(table_name)
        primary_keys = pk_constraint.get('constrained_columns', []) if pk_constraint else []

        # Add each column to CSV data
        for column in columns:
            column_name = column['name']
            data_type = str(column['type'])
            nullable = "YES" if column['nullable'] else "NO"
            is_primary_key = "YES" if column_name in primary_keys else "NO"
            default_value = column.get('default', '')

            csv_data.append([
                table_name,
                column_name,
                data_type,
                nullable,
                is_primary_key,
                default_value
            ])

    # Write to CSV file
    output_path = Path(__file__).parent.parent / output_file

    print(f"\nWriting schema to CSV: {output_path}")
    with open(output_path, 'w', newline='') as csvfile:
        writer = csv.writer(csvfile)
        writer.writerows(csv_data)

    print(f"\n✓ Successfully exported database schema!")
    print(f"  - Tables: {len(table_names)}")
    print(f"  - Total columns: {len(csv_data) - 1}")
    print(f"  - Output file: {output_path}")

    # Close connection
    engine.dispose()

    return output_path

def main():
    """Main entry point"""
    try:
        output_file = export_schema_to_csv()
        print(f"\nYou can now open the CSV file:")
        print(f"  open {output_file}")

    except Exception as e:
        print(f"\n✗ Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()
