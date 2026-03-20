"""
Data Validation API Routes

Provides endpoints for validating data accuracy and generating audit reports
"""

from datetime import datetime
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from pydantic import BaseModel

from app.core.security import get_api_key, get_api_key_audited
from app.db.session import get_db
from app.utils.data_validator import DataValidator, validate_campaign_report
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter
from loguru import logger


router = APIRouter(prefix="/validation", tags=["Data Validation"])


class ValidationRequest(BaseModel):
    """Request model for data validation"""
    start_date: str
    end_date: str
    campaign_filter: Optional[str] = None


class TableMetadataResponse(BaseModel):
    """Response model for table metadata"""
    table_name: str
    row_count: int
    columns: list
    primary_keys: list
    date_columns: list
    date_ranges: dict


@router.get("/tables/{table_name}/metadata", response_model=TableMetadataResponse)
async def get_table_metadata(
    table_name: str,
    api_key: str = Depends(get_api_key_audited),
    db: Session = Depends(get_db)
):
    """
    Get comprehensive metadata for a table including:
    - Column schema
    - Row count
    - Date ranges
    - Primary keys

    This helps understand the data available before querying.
    """
    try:
        validator = DataValidator(db)
        metadata = validator.get_table_metadata(table_name)
        return metadata

    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Error getting table metadata: {e}")
        raise HTTPException(status_code=500, detail=f"Error: {str(e)}")


@router.post("/validate-metrics")
async def validate_metrics(
    request: ValidationRequest,
    api_key: str = Depends(get_api_key_audited),
    db: Session = Depends(get_db)
):
    """
    Cross-validate metrics across all data sources

    This endpoint:
    1. Queries all relevant tables for the date range
    2. Cross-checks data consistency
    3. Identifies anomalies and discrepancies
    4. Provides data quality metrics

    Use this to verify the accuracy of any report or analysis.
    """
    try:
        validator = DataValidator(db)

        # Validate date range
        is_valid, error = validator.validate_date_range(
            request.start_date,
            request.end_date
        )

        if not is_valid:
            raise HTTPException(status_code=400, detail=error)

        # Get validation report
        report = validator.cross_validate_metrics(
            date_range=(request.start_date, request.end_date),
            campaign_filter=request.campaign_filter
        )

        return report

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error validating metrics: {e}")
        raise HTTPException(status_code=500, detail=f"Validation error: {str(e)}")


@router.get("/validate-campaign/{campaign_name}")
async def validate_campaign(
    campaign_name: str,
    start_date: str = Query(..., description="Start date (YYYY-MM-DD)"),
    end_date: str = Query(..., description="End date (YYYY-MM-DD)"),
    format: str = Query("json", description="Output format: json or markdown"),
    api_key: str = Depends(get_api_key_audited),
    db: Session = Depends(get_db)
):
    """
    Validate data for a specific campaign

    Returns comprehensive validation report with:
    - All metrics from Google Ads, Call Tracking, and CRM
    - Data quality checks
    - Warnings for anomalies
    - Query audit log

    Use this before making business decisions based on campaign data.
    """
    try:
        report = validate_campaign_report(
            db=db,
            campaign_name=campaign_name,
            start_date=start_date,
            end_date=end_date
        )

        if format == "markdown":
            validator = DataValidator(db)
            markdown_report = validator.export_validation_report(report, format="markdown")
            return {"report": markdown_report, "format": "markdown"}

        return report

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Error validating campaign: {e}")
        raise HTTPException(status_code=500, detail=f"Validation error: {str(e)}")


@router.post("/verify-aggregation")
async def verify_aggregation(
    table_name: str = Query(..., description="Table to query"),
    metric: str = Query(..., description="Metric to aggregate (e.g., clicks, conversions)"),
    expected_value: float = Query(..., description="Expected aggregation result"),
    tolerance: float = Query(0.01, description="Acceptable difference percentage (default 1%)"),
    api_key: str = Depends(get_api_key_audited),
    db: Session = Depends(get_db)
):
    """
    Verify an aggregation result matches expectations

    Use this to double-check specific metrics reported by AI or dashboards.

    Example:
    - Table: ad_group_performance
    - Metric: clicks
    - Expected Value: 422
    - Tolerance: 0.01 (1%)

    Returns whether the actual value matches the expected value within tolerance.
    """
    try:
        validator = DataValidator(db)

        matches, actual_value, message = validator.verify_aggregation(
            table_name=table_name,
            metric=metric,
            expected_value=expected_value,
            tolerance=tolerance
        )

        return {
            "matches": matches,
            "expected_value": expected_value,
            "actual_value": actual_value,
            "difference_pct": abs(actual_value - expected_value) / max(expected_value, 1) * 100,
            "message": message,
            "query_log": validator.get_query_log()
        }

    except Exception as e:
        logger.error(f"Error verifying aggregation: {e}")
        raise HTTPException(status_code=500, detail=f"Verification error: {str(e)}")


@router.get("/data-quality-report")
async def get_data_quality_report(
    start_date: Optional[str] = Query(None, description="Start date (YYYY-MM-DD)"),
    end_date: Optional[str] = Query(None, description="End date (YYYY-MM-DD)"),
    api_key: str = Depends(get_api_key_audited),
    db: Session = Depends(get_db)
):
    """
    Get overall data quality report

    Checks:
    - Missing data
    - Outliers
    - Data consistency across tables
    - Completeness of records

    If no date range provided, checks last 30 days.
    """
    try:
        # Default to last 30 days if not specified
        if not start_date or not end_date:
            from datetime import timedelta
            end = datetime.now()
            start = end - timedelta(days=30)
            start_date = start.strftime('%Y-%m-%d')
            end_date = end.strftime('%Y-%m-%d')

        validator = DataValidator(db)

        # Get validation report
        report = validator.cross_validate_metrics(
            date_range=(start_date, end_date),
            campaign_filter=None
        )

        # Add quality score
        quality_score = 100
        if report.get('warnings'):
            quality_score -= len(report['warnings']) * 10

        dq = report.get('data_quality', {})
        if not dq.get('conversions_vs_leads_match'):
            quality_score -= 20
        if not dq.get('avg_call_duration_reasonable'):
            quality_score -= 15

        quality_score = max(0, quality_score)

        report['quality_score'] = quality_score
        report['quality_grade'] = (
            'A' if quality_score >= 90 else
            'B' if quality_score >= 80 else
            'C' if quality_score >= 70 else
            'D' if quality_score >= 60 else
            'F'
        )

        return report

    except Exception as e:
        logger.error(f"Error generating data quality report: {e}")
        raise HTTPException(status_code=500, detail=f"Error: {str(e)}")
