#!/usr/bin/env python3
"""
ClearPath ML Analytics - Interactive Database Explorer
Explore both marketing and application databases with ease
"""
import os
import sys
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any
import pandas as pd
from sqlalchemy import create_engine, inspect, text, MetaData, Table
from sqlalchemy.orm import sessionmaker
from tabulate import tabulate

# Add the parent directory to the path so we can import app modules
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../..')))

from app.core.config import settings


class DatabaseExplorer:
    """Interactive database explorer for both marketing and app databases"""

    def __init__(self):
        # Marketing Database (clarion_postgres)
        self.marketing_engine = create_engine(settings.DATABASE_URI, pool_pre_ping=True)
        self.marketing_inspector = inspect(self.marketing_engine)

        # Application Database (clearpath_app_db)
        self.app_engine = create_engine(settings.APP_DATABASE_URI, pool_pre_ping=True)
        self.app_inspector = inspect(self.app_engine)

        # Current active database
        self.current_db = 'marketing'
        self.current_engine = self.marketing_engine
        self.current_inspector = self.marketing_inspector

    def switch_database(self, db_name: str):
        """Switch between 'marketing' and 'app' databases"""
        if db_name.lower() in ['marketing', 'mkt', 'm', '1']:
            self.current_db = 'marketing'
            self.current_engine = self.marketing_engine
            self.current_inspector = self.marketing_inspector
            print(f"\n✓ Switched to MARKETING database (clarion_postgres)")
        elif db_name.lower() in ['app', 'application', 'a', '2']:
            self.current_db = 'app'
            self.current_engine = self.app_engine
            self.current_inspector = self.app_inspector
            print(f"\n✓ Switched to APPLICATION database (clearpath_app_db)")
        else:
            print(f"\n✗ Unknown database: {db_name}")
            print("  Use: 'marketing' or 'app'")

    def list_databases(self):
        """Show available databases"""
        print("\n" + "="*100)
        print("AVAILABLE DATABASES")
        print("="*100)

        databases = [
            {
                'Name': 'marketing',
                'Database': 'clarion_postgres',
                'Description': 'Google Ads, Keywords, Calls, CRM',
                'Active': '✓' if self.current_db == 'marketing' else ''
            },
            {
                'Name': 'app',
                'Database': 'clearpath_app_db',
                'Description': 'Users, Conversations, Alerts',
                'Active': '✓' if self.current_db == 'app' else ''
            }
        ]

        print(tabulate(databases, headers='keys', tablefmt='grid'))
        print(f"\nCurrently using: {self.current_db.upper()} database")
        print("Switch with: .switch_database('marketing') or .switch_database('app')")

    def list_tables(self, search: Optional[str] = None):
        """List all tables in current database"""
        tables = self.current_inspector.get_table_names()

        if search:
            tables = [t for t in tables if search.lower() in t.lower()]

        print(f"\n" + "="*100)
        print(f"TABLES IN {self.current_db.upper()} DATABASE")
        if search:
            print(f"Filter: '{search}'")
        print("="*100 + "\n")

        table_info = []
        for table in sorted(tables):
            row_count = self._get_row_count(table)
            table_info.append({
                'Table': table,
                'Rows': f"{row_count:,}" if row_count is not None else 'N/A'
            })

        print(tabulate(table_info, headers='keys', tablefmt='grid'))
        print(f"\nTotal: {len(tables)} tables")

    def describe_table(self, table_name: str):
        """Show detailed schema for a table"""
        try:
            columns = self.current_inspector.get_columns(table_name)
            indexes = self.current_inspector.get_indexes(table_name)
            pk = self.current_inspector.get_pk_constraint(table_name)
            fks = self.current_inspector.get_foreign_keys(table_name)

            print(f"\n" + "="*100)
            print(f"TABLE: {table_name} ({self.current_db.upper()} database)")
            print("="*100 + "\n")

            # Columns
            print("COLUMNS:")
            print("-" * 100)
            col_info = []
            for col in columns:
                nullable = "NULL" if col.get('nullable', True) else "NOT NULL"
                default = col.get('default', '')
                col_info.append({
                    'Column': col['name'],
                    'Type': str(col['type']),
                    'Nullable': nullable,
                    'Default': default or ''
                })
            print(tabulate(col_info, headers='keys', tablefmt='grid'))

            # Primary Key
            if pk and pk.get('constrained_columns'):
                print(f"\nPRIMARY KEY: {', '.join(pk['constrained_columns'])}")

            # Foreign Keys
            if fks:
                print("\nFOREIGN KEYS:")
                for fk in fks:
                    print(f"  • {', '.join(fk['constrained_columns'])} → {fk['referred_table']}.{', '.join(fk['referred_columns'])}")

            # Indexes
            if indexes:
                print("\nINDEXES:")
                for idx in indexes:
                    unique = "UNIQUE" if idx.get('unique') else ""
                    print(f"  • {idx['name']} ({', '.join(idx['column_names'])}) {unique}")

            # Row count and sample
            row_count = self._get_row_count(table_name)
            print(f"\nTOTAL ROWS: {row_count:,}" if row_count is not None else "\nTOTAL ROWS: N/A")

        except Exception as e:
            print(f"\n✗ Error describing table '{table_name}': {e}")

    def preview_table(self, table_name: str, limit: int = 10, where: Optional[str] = None):
        """Show sample data from a table"""
        try:
            query = f"SELECT * FROM {table_name}"
            if where:
                query += f" WHERE {where}"
            query += f" LIMIT {limit}"

            df = pd.read_sql(query, self.current_engine)

            print(f"\n" + "="*100)
            print(f"PREVIEW: {table_name} ({len(df)} rows)")
            if where:
                print(f"WHERE: {where}")
            print("="*100 + "\n")

            if df.empty:
                print("No data found.")
            else:
                # Format the output nicely
                pd.set_option('display.max_columns', None)
                pd.set_option('display.width', None)
                pd.set_option('display.max_colwidth', 50)
                print(df.to_string(index=False))

        except Exception as e:
            print(f"\n✗ Error previewing table '{table_name}': {e}")

    def query(self, sql: str, params: Optional[Dict[str, Any]] = None, return_df: bool = False):
        """Execute a custom SQL query"""
        try:
            if return_df:
                df = pd.read_sql(text(sql), self.current_engine, params=params)
                return df
            else:
                df = pd.read_sql(text(sql), self.current_engine, params=params)
                print("\n" + "="*100)
                print(f"QUERY RESULTS ({len(df)} rows)")
                print("="*100 + "\n")

                if df.empty:
                    print("No results found.")
                else:
                    pd.set_option('display.max_columns', None)
                    pd.set_option('display.width', None)
                    pd.set_option('display.max_colwidth', 50)
                    print(df.to_string(index=False))

        except Exception as e:
            print(f"\n✗ Error executing query: {e}")
            if not return_df:
                print(f"\nSQL: {sql}")

    def table_stats(self, table_name: str):
        """Get statistics about a table"""
        try:
            columns = self.current_inspector.get_columns(table_name)

            print(f"\n" + "="*100)
            print(f"STATISTICS: {table_name}")
            print("="*100 + "\n")

            # Get date column if exists
            date_cols = [c['name'] for c in columns if 'date' in c['name'].lower()]

            if date_cols:
                date_col = date_cols[0]
                stats_query = f"""
                SELECT
                    COUNT(*) as total_rows,
                    MIN({date_col}) as earliest_date,
                    MAX({date_col}) as latest_date,
                    COUNT(DISTINCT {date_col}) as unique_dates
                FROM {table_name}
                """
                df = pd.read_sql(stats_query, self.current_engine)
                print(df.to_string(index=False))
            else:
                row_count = self._get_row_count(table_name)
                print(f"Total Rows: {row_count:,}")

            # Check for numeric columns
            numeric_cols = []
            for col in columns:
                col_type = str(col['type']).lower()
                if any(t in col_type for t in ['int', 'float', 'double', 'numeric', 'decimal']):
                    if 'id' not in col['name'].lower():  # Skip ID columns
                        numeric_cols.append(col['name'])

            if numeric_cols and len(numeric_cols) <= 5:
                print("\nNUMERIC COLUMN STATISTICS:")
                for col in numeric_cols[:5]:  # Limit to 5 columns
                    try:
                        stats_query = f"""
                        SELECT
                            '{col}' as column_name,
                            COUNT({col}) as count,
                            MIN({col}) as min,
                            MAX({col}) as max,
                            AVG({col}) as avg
                        FROM {table_name}
                        WHERE {col} IS NOT NULL
                        """
                        df = pd.read_sql(stats_query, self.current_engine)
                        print(f"\n{df.to_string(index=False)}")
                    except:
                        pass

        except Exception as e:
            print(f"\n✗ Error getting stats for '{table_name}': {e}")

    def search_data(self, table_name: str, search_term: str, limit: int = 20):
        """Search for a term across all text columns in a table"""
        try:
            columns = self.current_inspector.get_columns(table_name)
            text_cols = []

            for col in columns:
                col_type = str(col['type']).lower()
                if any(t in col_type for t in ['varchar', 'text', 'char', 'string']):
                    text_cols.append(col['name'])

            if not text_cols:
                print(f"\n✗ No text columns found in table '{table_name}'")
                return

            # Build WHERE clause
            where_conditions = [f"{col} ILIKE :search" for col in text_cols]
            where_clause = " OR ".join(where_conditions)

            query = f"""
            SELECT * FROM {table_name}
            WHERE {where_clause}
            LIMIT {limit}
            """

            df = pd.read_sql(text(query), self.current_engine, params={'search': f'%{search_term}%'})

            print(f"\n" + "="*100)
            print(f"SEARCH RESULTS: '{search_term}' in {table_name} ({len(df)} matches)")
            print("="*100 + "\n")

            if df.empty:
                print("No matches found.")
            else:
                pd.set_option('display.max_columns', None)
                pd.set_option('display.width', None)
                pd.set_option('display.max_colwidth', 50)
                print(df.to_string(index=False))

        except Exception as e:
            print(f"\n✗ Error searching table '{table_name}': {e}")

    def recent_data(self, table_name: str, days: int = 7, limit: int = 20):
        """Get recent data from a table (looks for date columns)"""
        try:
            columns = self.current_inspector.get_columns(table_name)
            date_cols = [c['name'] for c in columns if 'date' in c['name'].lower()]

            if not date_cols:
                print(f"\n✗ No date columns found in table '{table_name}'")
                return

            date_col = date_cols[0]  # Use first date column
            cutoff_date = datetime.now() - timedelta(days=days)

            query = f"""
            SELECT * FROM {table_name}
            WHERE {date_col} >= :cutoff_date
            ORDER BY {date_col} DESC
            LIMIT {limit}
            """

            df = pd.read_sql(text(query), self.current_engine, params={'cutoff_date': cutoff_date})

            print(f"\n" + "="*100)
            print(f"RECENT DATA: {table_name} (last {days} days, {len(df)} rows)")
            print("="*100 + "\n")

            if df.empty:
                print("No recent data found.")
            else:
                pd.set_option('display.max_columns', None)
                pd.set_option('display.width', None)
                pd.set_option('display.max_colwidth', 50)
                print(df.to_string(index=False))

        except Exception as e:
            print(f"\n✗ Error getting recent data from '{table_name}': {e}")

    def _get_row_count(self, table_name: str) -> Optional[int]:
        """Get row count for a table"""
        try:
            result = self.current_engine.execute(text(f"SELECT COUNT(*) FROM {table_name}"))
            return result.scalar()
        except:
            return None

    def help(self):
        """Show help information"""
        print("\n" + "="*100)
        print("DATABASE EXPLORER - HELP")
        print("="*100 + "\n")

        commands = [
            {
                'Command': 'list_databases()',
                'Description': 'Show available databases'
            },
            {
                'Command': 'switch_database("marketing")',
                'Description': 'Switch to marketing database'
            },
            {
                'Command': 'switch_database("app")',
                'Description': 'Switch to application database'
            },
            {
                'Command': 'list_tables()',
                'Description': 'List all tables in current database'
            },
            {
                'Command': 'list_tables("campaign")',
                'Description': 'Search for tables containing "campaign"'
            },
            {
                'Command': 'describe_table("table_name")',
                'Description': 'Show detailed schema for a table'
            },
            {
                'Command': 'preview_table("table_name", limit=10)',
                'Description': 'Show sample data from table'
            },
            {
                'Command': 'preview_table("table", where="id > 100")',
                'Description': 'Show filtered sample data'
            },
            {
                'Command': 'table_stats("table_name")',
                'Description': 'Get statistics about a table'
            },
            {
                'Command': 'search_data("table", "keyword")',
                'Description': 'Search for keyword in all text columns'
            },
            {
                'Command': 'recent_data("table", days=7)',
                'Description': 'Get recent data from last N days'
            },
            {
                'Command': 'query("SELECT * FROM ...")',
                'Description': 'Execute custom SQL query'
            }
        ]

        print(tabulate(commands, headers='keys', tablefmt='grid'))
        print("\nExample workflow:")
        print("  1. explorer.list_databases()              # See available databases")
        print("  2. explorer.list_tables()                 # See all tables")
        print("  3. explorer.describe_table('campaigns')   # See table schema")
        print("  4. explorer.preview_table('campaigns')    # See sample data")
        print("  5. explorer.recent_data('campaigns')      # Get recent data")
        print()


def main():
    """Interactive CLI mode"""
    print("\n" + "="*100)
    print("🔍 CLEARPATH ML ANALYTICS - DATABASE EXPLORER")
    print("="*100)

    explorer = DatabaseExplorer()
    explorer.list_databases()

    print("\n📖 Quick Start:")
    print("  • explorer.list_tables()              # List all tables")
    print("  • explorer.describe_table('name')     # View table schema")
    print("  • explorer.preview_table('name')      # See sample data")
    print("  • explorer.help()                     # See all commands")
    print("\n💡 The explorer object is ready to use!")
    print("="*100 + "\n")

    # Start interactive session
    import code
    code.interact(local={'explorer': explorer}, banner='')


if __name__ == "__main__":
    main()
