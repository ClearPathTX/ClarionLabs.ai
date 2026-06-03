"""
Data Validator and Query Verification Utility

This module ensures accurate data retrieval and reporting by:
1. Validating database queries before execution
2. Cross-checking results against multiple sources
3. Providing data quality metrics
4. Logging all queries for audit trail
"""

from datetime import datetime, date
from typing import Dict, List, Any, Optional, Tuple
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session
from loguru import logger
import hashlib
import json


class DataValidator:
    """Validates and verifies data accuracy"""

    # SECURITY: Whitelist of allowed tables for validation queries
    # This prevents SQL injection via table name parameter
    ALLOWED_TABLES = {
        'call_level_data', 'campaign_performance',
        'keyword_performance', 'search_term_performance', 'ad_group_performance',
        'ads_performance', 'conversion_action', 'crm_enhancement',
        'google_ads_change_events'
    }

    def __init__(self, db: Session):
        self.db = db
        self.query_log = []

    def _validate_identifier(self, identifier: str, identifier_type: str = "identifier") -> str:
        """
        SECURITY: Validate SQL identifier to prevent injection.
        Only allows alphanumeric characters and underscores.
        """
        import re
        if not identifier or not re.match(r'^[a-zA-Z_][a-zA-Z0-9_]*$', identifier):
            raise ValueError(f"Invalid {identifier_type}: '{identifier}'. Only alphanumeric and underscores allowed.")
        return identifier

    def _validate_table_name(self, table_name: str) -> str:
        """
        SECURITY: Validate table name against whitelist and verify it exists.
        """
        # Check against whitelist
        if table_name.lower() not in self.ALLOWED_TABLES:
            raise ValueError(
                f"Table '{table_name}' is not in the allowed list. "
                f"Allowed tables: {', '.join(sorted(self.ALLOWED_TABLES))}"
            )

        # Also validate format
        self._validate_identifier(table_name, "table name")

        # Verify table exists
        inspector = inspect(self.db.bind)
        if table_name not in inspector.get_table_names():
            raise ValueError(f"Table '{table_name}' does not exist")

        return table_name

    def _validate_column_name(self, column_name: str, table_name: str) -> str:
        """
        SECURITY: Validate column name exists in the specified table.
        """
        self._validate_identifier(column_name, "column name")

        inspector = inspect(self.db.bind)
        columns = [col['name'] for col in inspector.get_columns(table_name)]

        if column_name not in columns:
            raise ValueError(
                f"Column '{column_name}' does not exist in table '{table_name}'. "
                f"Available columns: {', '.join(columns[:10])}..."
            )

        return column_name

    def validate_date_range(
        self,
        start_date: str,
        end_date: str
    ) -> Tuple[bool, Optional[str]]:
        """
        Validate date range parameters

        Returns:
            (is_valid, error_message)
        """
        try:
            start = datetime.fromisoformat(start_date)
            end = datetime.fromisoformat(end_date)

            if start > end:
                return False, "Start date must be before end date"

            if end > datetime.now():
                return False, f"End date {end_date} is in the future"

            if (end - start).days > 365:
                logger.warning(f"Large date range requested: {(end - start).days} days")

            return True, None

        except ValueError as e:
            return False, f"Invalid date format: {str(e)}"

    def get_table_metadata(self, table_name: str) -> Dict[str, Any]:
        """
        Get comprehensive metadata for a table

        Returns:
            Dictionary with table schema, row count, date ranges
        """
        # SECURITY: Validate identifier format first
        self._validate_identifier(table_name, "table name")

        inspector = inspect(self.db.bind)

        if table_name not in inspector.get_table_names():
            raise ValueError(f"Table '{table_name}' does not exist")

        # Get columns
        columns = inspector.get_columns(table_name)

        # Get primary keys
        pk_constraint = inspector.get_pk_constraint(table_name)
        primary_keys = pk_constraint.get('constrained_columns', [])

        # Get row count
        result = self.db.execute(text("SELECT COUNT(*) FROM " + table_name))
        row_count = result.scalar()

        # Find date columns
        date_columns = []
        for col in columns:
            col_type = str(col['type']).lower()
            if 'date' in col_type or 'time' in col_type:
                date_columns.append(col['name'])

        # Get date ranges for each date column
        date_ranges = {}
        for date_col in date_columns:
            try:
                result = self.db.execute(text(
                    "SELECT MIN(" + date_col + "), MAX(" + date_col + ") FROM " + table_name
                ))
                min_date, max_date = result.fetchone()
                date_ranges[date_col] = {
                    'min': str(min_date) if min_date else None,
                    'max': str(max_date) if max_date else None
                }
            except Exception as e:
                logger.warning(f"Could not get date range for {date_col}: {e}")

        return {
            'table_name': table_name,
            'row_count': row_count,
            'columns': [
                {
                    'name': col['name'],
                    'type': str(col['type']),
                    'nullable': col['nullable'],
                    'primary_key': col['name'] in primary_keys
                }
                for col in columns
            ],
            'primary_keys': primary_keys,
            'date_columns': date_columns,
            'date_ranges': date_ranges
        }

    def verify_aggregation(
        self,
        table_name: str,
        metric: str,
        expected_value: float,
        filters: Optional[Dict[str, Any]] = None,
        tolerance: float = 0.01
    ) -> Tuple[bool, float, str]:
        """
        Verify an aggregation result

        Args:
            table_name: Name of table to query
            metric: Column to aggregate (e.g., 'clicks', 'conversions')
            expected_value: Expected result
            filters: Optional filters to apply
            tolerance: Acceptable difference percentage (default 1%)

        Returns:
            (matches, actual_value, message)
        """
        # SECURITY: Validate table name against whitelist
        table_name = self._validate_table_name(table_name)

        # SECURITY: Validate metric column exists in table
        metric = self._validate_column_name(metric, table_name)

        # Build query with validated identifiers
        # Note: table_name and metric are now validated, safe to use in query
        query = "SELECT SUM(" + metric + ") FROM " + table_name
        params = {}

        if filters:
            where_clauses = []
            for i, (col, val) in enumerate(filters.items()):
                # SECURITY: Validate filter column names
                col = self._validate_column_name(col, table_name)
                param_name = f"filter_{i}"
                where_clauses.append(f"{col} = :{param_name}")
                params[param_name] = val

            if where_clauses:
                query += " WHERE " + " AND ".join(where_clauses)

        # Execute with parameterized values
        result = self.db.execute(text(query), params)
        actual_value = result.scalar() or 0

        # Compare
        diff_pct = abs(actual_value - expected_value) / max(expected_value, 1) * 100
        matches = diff_pct <= (tolerance * 100)

        message = f"Expected: {expected_value}, Actual: {actual_value}, Diff: {diff_pct:.2f}%"

        # Log verification
        self.query_log.append({
            'timestamp': datetime.now().isoformat(),
            'type': 'aggregation_verify',
            'table': table_name,
            'metric': metric,
            'expected': expected_value,
            'actual': actual_value,
            'matches': matches,
            'query': query
        })

        return matches, actual_value, message

    def cross_validate_metrics(
        self,
        date_range: Tuple[str, str],
        campaign_filter: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Cross-validate metrics across all tables for a date range

        Returns comprehensive report with:
        - Campaign performance metrics
        - Call tracking metrics
        - CRM/Lead metrics
        - Data quality checks
        """
        start_date, end_date = date_range

        report = {
            'date_range': {'start': start_date, 'end': end_date},
            'campaign_filter': campaign_filter,
            'timestamp': datetime.now().isoformat(),
            'metrics': {},
            'data_quality': {},
            'warnings': []
        }

        # 1. Ad Group Performance Data
        try:
            query = text("""
                SELECT
                    COUNT(DISTINCT campaign_name) as campaign_count,
                    SUM(clicks) as total_clicks,
                    SUM(impressions) as total_impressions,
                    AVG(click_through_rate) as avg_ctr,
                    SUM(conversions) as total_conversions,
                    SUM(conversion_value) as total_conversion_value,
                    AVG(roas) as avg_roas,
                    SUM(cost_micros) / 1000000.0 as estimated_cost
                FROM ad_group_performance
                WHERE date >= :start_date
                  AND date <= :end_date
                  AND (:campaign_filter IS NULL OR campaign_name LIKE :campaign_pattern)
            """)

            params = {
                'start_date': start_date,
                'end_date': end_date,
                'campaign_filter': campaign_filter,
                'campaign_pattern': f'%{campaign_filter}%' if campaign_filter else None
            }

            result = self.db.execute(query, params)
            row = result.fetchone()

            report['metrics']['google_ads'] = {
                'campaign_count': row[0] or 0,
                'total_clicks': row[1] or 0,
                'total_impressions': row[2] or 0,
                'avg_ctr': float(row[3] or 0),
                'total_conversions': row[4] or 0,
                'total_conversion_value': float(row[5] or 0),
                'avg_roas': float(row[6] or 0),
                'estimated_cost': float(row[7] or 0)
            }

        except Exception as e:
            report['warnings'].append(f"Google Ads data error: {str(e)}")
            logger.error(f"Error fetching Google Ads data: {e}")

        # 2. Call Tracking Data
        try:
            query = text("""
                SELECT
                    COUNT(*) as total_calls,
                    AVG(call_duration_seconds) as avg_duration,
                    COUNT(DISTINCT caller_phone) as unique_callers,
                    COUNT(DISTINCT city) as unique_cities,
                    COUNT(DISTINCT state) as unique_states
                FROM call_level_data
                WHERE call_datetime >= :start_date
                  AND call_datetime <= :end_date
            """)

            result = self.db.execute(query, {'start_date': start_date, 'end_date': end_date})
            row = result.fetchone()

            report['metrics']['call_tracking'] = {
                'total_calls': row[0] or 0,
                'avg_duration': float(row[1] or 0),
                'unique_callers': row[2] or 0,
                'unique_cities': row[3] or 0,
                'unique_states': row[4] or 0
            }

        except Exception as e:
            report['warnings'].append(f"Call tracking data error: {str(e)}")
            logger.error(f"Error fetching call data: {e}")

        # 3. CRM/Lead Data
        try:
            query = text("""
                SELECT
                    COUNT(*) as total_leads,
                    SUM(CASE WHEN vob_verified = true THEN 1 ELSE 0 END) as vob_verified,
                    SUM(CASE WHEN admitted = true THEN 1 ELSE 0 END) as admitted,
                    COUNT(DISTINCT campaign_name) as campaigns_with_leads
                FROM crm_enhancement
                WHERE lead_created_at >= :start_date
                  AND lead_created_at <= :end_date
                  AND (:campaign_filter IS NULL OR campaign_name LIKE :campaign_pattern)
            """)

            result = self.db.execute(query, {
                'start_date': start_date,
                'end_date': end_date,
                'campaign_filter': campaign_filter,
                'campaign_pattern': f'%{campaign_filter}%' if campaign_filter else None
            })
            row = result.fetchone()

            total_leads = row[0] or 0
            vob_verified = row[1] or 0
            admitted = row[2] or 0

            report['metrics']['crm'] = {
                'total_leads': total_leads,
                'vob_verified': vob_verified,
                'admitted': admitted,
                'campaigns_with_leads': row[3] or 0,
                'vob_rate': (vob_verified / total_leads * 100) if total_leads > 0 else 0,
                'admission_rate': (admitted / total_leads * 100) if total_leads > 0 else 0
            }

        except Exception as e:
            report['warnings'].append(f"CRM data error: {str(e)}")
            logger.error(f"Error fetching CRM data: {e}")

        # 4. Data Quality Checks
        try:
            # Check for data consistency
            google_conversions = report['metrics']['google_ads']['total_conversions']
            crm_enhancement = report['metrics']['crm']['total_leads']
            calls = report['metrics']['call_tracking']['total_calls']

            report['data_quality'] = {
                'conversions_vs_leads_match': abs(google_conversions - crm_enhancement) <= 5,
                'conversions_vs_leads_diff': abs(google_conversions - crm_enhancement),
                'has_call_data': calls > 0,
                'avg_call_duration_reasonable': report['metrics']['call_tracking']['avg_duration'] > 30,
            }

            # Add warnings for anomalies
            if abs(google_conversions - crm_enhancement) > 5:
                report['warnings'].append(
                    f"Conversion mismatch: Google Ads shows {google_conversions} "
                    f"conversions but CRM has {crm_enhancement} leads"
                )

            if report['metrics']['call_tracking']['avg_duration'] < 30:
                report['warnings'].append(
                    f"Low average call duration: "
                    f"{report['metrics']['call_tracking']['avg_duration']:.1f} seconds"
                )

        except Exception as e:
            report['warnings'].append(f"Data quality check error: {str(e)}")
            logger.error(f"Error in data quality checks: {e}")

        return report

    def generate_query_hash(self, query: str, params: Dict[str, Any]) -> str:
        """Generate hash for query deduplication and caching"""
        query_string = query + json.dumps(params, sort_keys=True, default=str)
        return hashlib.md5(query_string.encode()).hexdigest()

    def get_query_log(self) -> List[Dict[str, Any]]:
        """Return all logged queries for audit"""
        return self.query_log

    def export_validation_report(
        self,
        report: Dict[str, Any],
        format: str = 'json'
    ) -> str:
        """
        Export validation report

        Args:
            report: Validation report dictionary
            format: 'json' or 'markdown'

        Returns:
            Formatted report string
        """
        if format == 'json':
            return json.dumps(report, indent=2, default=str)

        elif format == 'markdown':
            md = []
            md.append("# Data Validation Report")
            md.append(f"\n**Generated:** {report['timestamp']}")
            md.append(f"\n**Date Range:** {report['date_range']['start']} to {report['date_range']['end']}")

            if report.get('campaign_filter'):
                md.append(f"\n**Campaign Filter:** {report['campaign_filter']}")

            md.append("\n## Metrics Summary")

            if 'google_ads' in report['metrics']:
                ga = report['metrics']['google_ads']
                md.append("\n### Google Ads Performance")
                md.append(f"- **Campaigns:** {ga['campaign_count']}")
                md.append(f"- **Impressions:** {ga['total_impressions']:,}")
                md.append(f"- **Clicks:** {ga['total_clicks']:,}")
                md.append(f"- **CTR:** {ga['avg_ctr']*100:.2f}%")
                md.append(f"- **Conversions:** {ga['total_conversions']}")
                md.append(f"- **Conversion Value:** ${ga['total_conversion_value']:,.2f}")
                md.append(f"- **Estimated Cost:** ${ga['estimated_cost']:,.2f}")
                md.append(f"- **ROAS:** {ga['avg_roas']:.2f}x")

            if 'call_tracking' in report['metrics']:
                ct = report['metrics']['call_tracking']
                md.append("\n### Call Tracking")
                md.append(f"- **Total Calls:** {ct['total_calls']}")
                md.append(f"- **Avg Duration:** {ct['avg_duration']:.1f} seconds")
                md.append(f"- **Unique Callers:** {ct['unique_callers']}")
                md.append(f"- **Cities:** {ct['unique_cities']}")
                md.append(f"- **States:** {ct['unique_states']}")

            if 'crm' in report['metrics']:
                crm = report['metrics']['crm']
                md.append("\n### CRM & Leads")
                md.append(f"- **Total Leads:** {crm['total_leads']}")
                md.append(f"- **VOB Verified:** {crm['vob_verified']} ({crm['vob_rate']:.1f}%)")
                md.append(f"- **Admitted:** {crm['admitted']} ({crm['admission_rate']:.1f}%)")
                md.append(f"- **Campaigns with Leads:** {crm['campaigns_with_leads']}")

            if report.get('data_quality'):
                md.append("\n## Data Quality Checks")
                dq = report['data_quality']
                md.append(f"- Conversions vs Leads Match: {'✅ Yes' if dq['conversions_vs_leads_match'] else '⚠️ No'}")
                md.append(f"- Difference: {dq['conversions_vs_leads_diff']} records")
                md.append(f"- Has Call Data: {'✅ Yes' if dq['has_call_data'] else '❌ No'}")
                md.append(f"- Call Duration Reasonable: {'✅ Yes' if dq['avg_call_duration_reasonable'] else '⚠️ No'}")

            if report.get('warnings'):
                md.append("\n## Warnings")
                for warning in report['warnings']:
                    md.append(f"- ⚠️ {warning}")

            return '\n'.join(md)

        else:
            raise ValueError(f"Unsupported format: {format}")


def validate_campaign_report(
    db: Session,
    campaign_name: str,
    start_date: str,
    end_date: str
) -> Dict[str, Any]:
    """
    Convenience function to validate a campaign report

    Args:
        db: Database session
        campaign_name: Name of campaign to validate
        start_date: Start date (YYYY-MM-DD)
        end_date: End date (YYYY-MM-DD)

    Returns:
        Comprehensive validation report
    """
    validator = DataValidator(db)

    # Validate date range
    is_valid, error = validator.validate_date_range(start_date, end_date)
    if not is_valid:
        raise ValueError(f"Invalid date range: {error}")

    # Get cross-validated metrics
    report = validator.cross_validate_metrics(
        date_range=(start_date, end_date),
        campaign_filter=campaign_name
    )

    # Log queries
    report['query_log'] = validator.get_query_log()

    return report
