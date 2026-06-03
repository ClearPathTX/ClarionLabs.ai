from datetime import datetime, timedelta, date
from typing import List, Optional, Dict, Any
import time
import csv
from io import StringIO
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from loguru import logger
from pydantic import BaseModel
from sqlalchemy import String, Text, inspect, text, Integer, Float, Boolean, Date, DateTime
from sqlalchemy.orm import Session

from app.core.security import get_api_key, get_current_user
from app.db.session import get_db
from app.models.sqlalchemy_models import (
    CRMEnhancement,
    CallLevelData,
    KeywordPerformance,
    CampaignPerformance,
    SearchTermPerformance,
    AdGroupPerformance,
    AdsPerformance,
    ConversionAction,
    GoogleAdsChangeEvent
)
from app.core.tenant import TenantContext, get_tenant_context, org_query, apply_org_filter

router = APIRouter(prefix="/database", tags=["Database Explorer"])

# Cache for row counts with 5-minute TTL
# worker-safe: dev tool; per-worker fragmentation = a few extra COUNT(*)
# queries, not user-impacting. Low-frequency endpoint.
_row_count_cache: Dict[str, tuple[int, float]] = {}


def apply_date_filter(
    query,
    table_name: str,
    model,
    date_range: str = "all",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None
):
    """
    Apply date range filter to a query based on table metadata.

    Args:
        query: SQLAlchemy query object
        table_name: Name of the table
        model: SQLAlchemy model class
        date_range: Date range filter (all, today, 7days, 30days, 90days)
        start_date: Custom start date (YYYY-MM-DD format, overrides date_range)
        end_date: Custom end date (YYYY-MM-DD format, overrides date_range)

    Returns:
        Query object with date filter applied
    """
    # Get date column from metadata
    metadata = TABLE_METADATA.get(table_name, {})
    date_column_name = metadata.get("date_column")

    if not date_column_name:
        logger.warning(f"No date column configured for {table_name}")
        return query

    # Get the date column from model
    if not hasattr(model, date_column_name):
        logger.warning(f"Date column {date_column_name} not found in model for {table_name}")
        return query

    date_column = getattr(model, date_column_name)
    from sqlalchemy.types import Date as DateType
    is_date_column = isinstance(date_column.type, DateType)

    # Custom date range takes precedence
    if start_date or end_date:
        try:
            if start_date:
                start_dt = datetime.fromisoformat(start_date)
                if is_date_column:
                    query = query.filter(date_column >= start_dt.date())
                else:
                    query = query.filter(date_column >= start_dt)

            if end_date:
                end_dt = datetime.fromisoformat(end_date)
                if is_date_column:
                    query = query.filter(date_column <= end_dt.date())
                else:
                    # Set to end of day for datetime columns
                    end_dt = end_dt.replace(hour=23, minute=59, second=59)
                    query = query.filter(date_column <= end_dt)

            return query

        except ValueError as e:
            logger.error(f"Invalid date format: {e}")
            raise HTTPException(
                status_code=400,
                detail=f"Invalid date format. Use YYYY-MM-DD format. Error: {str(e)}"
            )

    # Use preset date range
    if date_range == "all":
        return query

    end_dt = datetime.now()

    # Calculate start date based on range
    if date_range == "today":
        start_dt = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    elif date_range == "7days":
        start_dt = end_dt - timedelta(days=7)
    elif date_range == "30days":
        start_dt = end_dt - timedelta(days=30)
    elif date_range == "90days":
        start_dt = end_dt - timedelta(days=90)
    else:
        logger.warning(f"Unknown date range: {date_range}")
        return query

    # Apply filter based on date type
    if is_date_column:
        # For Date columns, convert to date objects
        query = query.filter(
            date_column >= start_dt.date(),
            date_column <= end_dt.date()
        )
    else:
        # For DateTime columns, use datetime objects
        query = query.filter(
            date_column >= start_dt,
            date_column <= end_dt
        )

    return query


def parse_column_filters(request: Request, model) -> List:
    """
    Parse dynamic column filters from query parameters.

    Supports operators:
    - eq: Equal (=)
    - ne: Not equal (!=)
    - gt: Greater than (>)
    - gte: Greater than or equal (>=)
    - lt: Less than (<)
    - lte: Less than or equal (<=)
    - like: Case-insensitive pattern matching
    - in: Value in list (comma-separated)

    Example usage:
    - ?quality_score__gte=7
    - ?match_type__in=EXACT,PHRASE
    - ?city__like=Los Angeles
    - ?vob_verified__eq=true

    Args:
        request: FastAPI request object
        model: SQLAlchemy model class

    Returns:
        List of SQLAlchemy filter expressions
    """
    filters = []
    inspector = inspect(model)
    valid_columns = {col.name: col for col in inspector.columns}

    # Reserved parameter names that should not be treated as column filters
    reserved_params = {
        'search', 'date_range', 'sort_by', 'sort_order', 'limit', 'offset',
        'start_date', 'end_date'
    }

    for key, value in request.query_params.items():
        # Skip reserved parameters
        if key in reserved_params:
            continue

        # Check if parameter has operator suffix
        if '__' in key:
            column_name, operator = key.rsplit('__', 1)

            # Validate column exists
            if column_name not in valid_columns:
                logger.warning(f"Invalid filter column: {column_name}")
                continue

            column = getattr(model, column_name)
            column_type = valid_columns[column_name].type

            try:
                # Apply operator
                if operator == 'eq':
                    # Handle boolean conversion
                    if isinstance(column_type, Boolean):
                        value = value.lower() in ('true', '1', 'yes')
                    filters.append(column == value)

                elif operator == 'ne':
                    if isinstance(column_type, Boolean):
                        value = value.lower() in ('true', '1', 'yes')
                    filters.append(column != value)

                elif operator == 'gt':
                    # Convert to appropriate numeric type
                    if isinstance(column_type, (Integer, Float)):
                        value = float(value)
                    filters.append(column > value)

                elif operator == 'gte':
                    if isinstance(column_type, (Integer, Float)):
                        value = float(value)
                    filters.append(column >= value)

                elif operator == 'lt':
                    if isinstance(column_type, (Integer, Float)):
                        value = float(value)
                    filters.append(column < value)

                elif operator == 'lte':
                    if isinstance(column_type, (Integer, Float)):
                        value = float(value)
                    filters.append(column <= value)

                elif operator == 'like':
                    filters.append(column.ilike(f"%{value}%"))

                elif operator == 'in':
                    # Split comma-separated values
                    values = [v.strip() for v in value.split(',')]
                    filters.append(column.in_(values))

                else:
                    logger.warning(f"Unknown operator: {operator}")

            except (ValueError, TypeError) as e:
                logger.warning(f"Error parsing filter {key}={value}: {e}")
                continue

    return filters


def get_table_row_count(table_name: str, model, db: Session, use_cache: bool = True) -> int:
    """
    Get row count for a table with optional caching.
    Cache TTL is 5 minutes (300 seconds).

    Args:
        table_name: Name of the table
        model: SQLAlchemy model class
        db: Database session
        use_cache: Whether to use cached count (default: True)

    Returns:
        Row count for the table
    """
    cache_ttl = 300  # 5 minutes in seconds
    current_time = time.time()

    # Check if we have a valid cached count
    if use_cache and table_name in _row_count_cache:
        cached_count, cached_time = _row_count_cache[table_name]

        # Return cached value if still valid
        if current_time - cached_time < cache_ttl:
            logger.debug(f"Using cached row count for {table_name}: {cached_count}")
            return cached_count

    # Get fresh count from database
    try:
        # Validate table_name is in allowed list (defense in depth)
        if table_name not in TABLE_MODELS:
            logger.warning(f"get_table_row_count called with invalid table: {table_name}")
            count = db.query(model).count()
            _row_count_cache[table_name] = (count, current_time)
            return count or 0

        # Use PostgreSQL's fast approximate count for large tables
        # Using parameterized query to prevent SQL injection
        result = db.execute(
            text("SELECT reltuples::bigint FROM pg_class WHERE relname = :table_name"),
            {"table_name": table_name}
        )
        count = result.scalar()

        # Fall back to exact count if approximate not available
        if count is None or count < 0:
            count = db.query(model).count()
            logger.debug(f"Using exact count for {table_name}: {count}")
        else:
            logger.debug(f"Using approximate count for {table_name}: {count}")

        # Update cache
        _row_count_cache[table_name] = (int(count), current_time)

        return int(count) or 0

    except Exception as e:
        logger.warning(f"Error getting approximate count for {table_name}, falling back to exact: {e}")
        # Fallback to exact count
        count = db.query(model).count()
        _row_count_cache[table_name] = (count, current_time)
        return count or 0


class TableInfo(BaseModel):
    """Table information model"""
    name: str
    display_name: str
    row_count: int
    description: str


class TableDataResponse(BaseModel):
    """Response model for table data"""
    table_name: str
    total_rows: int
    filtered_rows: int
    data: List[Dict[str, Any]]
    columns: List[str]


class ColumnSchema(BaseModel):
    """Schema information for a table column"""
    name: str
    type: str
    nullable: bool
    primary_key: bool
    default: Optional[Any] = None
    description: Optional[str] = None


# PII/PHI columns excluded from database explorer API responses (HIPAA)
PII_EXCLUDED_COLUMNS = {
    "call_level_data": {"caller_phone", "transcript", "city", "zip_code", "caller_phone_hash"},
    "crm_enhancement": {
        "name", "phone", "contact_name", "contact_phone", "contact_email",
        "contact_address", "contact_city", "contact_zip",
        "contact_phone_hash", "contact_email_hash", "contact_name_hash",
    },
    "google_ads_change_events": {"user_email"},
}

# Map table names to SQLAlchemy models
TABLE_MODELS = {
    "keyword_performance": KeywordPerformance,
    "call_level_data": CallLevelData,
    "crm_enhancement": CRMEnhancement,
    "campaign_performance": CampaignPerformance,
    "search_term_performance": SearchTermPerformance,
    "ad_group_performance": AdGroupPerformance,
    "ads_performance": AdsPerformance,
    "conversion_actions": ConversionAction,
    "google_ads_change_events": GoogleAdsChangeEvent,
}

# Display names and descriptions
TABLE_METADATA = {
    "keyword_performance": {
        "display_name": "Keyword Performance",
        "description": "Keyword-level performance and quality metrics",
        "date_column": "date",
        "date_type": "date"
    },
    "call_level_data": {
        "display_name": "Call Tracking",
        "description": "Call tracking data with transcripts, outcomes, and demographics",
        "date_column": "call_datetime",
        "date_type": "datetime"
    },
    "crm_enhancement": {
        "display_name": "CRM & Leads",
        "description": "Lead data with VOB verification and admission status",
        "date_column": "lead_created_at",
        "date_type": "datetime"
    },
    "campaign_performance": {
        "display_name": "Campaign Performance",
        "description": "Comprehensive campaign-level metrics with budget and bidding details",
        "date_column": "date",
        "date_type": "datetime"
    },
    "search_term_performance": {
        "display_name": "Search Terms",
        "description": "Actual user search queries and their performance metrics",
        "date_column": "date",
        "date_type": "datetime"
    },
    "ad_group_performance": {
        "display_name": "Ad Group Performance",
        "description": "Detailed ad group metrics with targeting and ROAS data",
        "date_column": "date",
        "date_type": "datetime"
    },
    "ads_performance": {
        "display_name": "Individual Ads",
        "description": "Individual ad performance with headlines and descriptions",
        "date_column": "date",
        "date_type": "datetime"
    },
    "conversion_actions": {
        "display_name": "Conversion Actions",
        "description": "Conversion action tracking by type and category",
        "date_column": "date",
        "date_type": "datetime"
    },
    "google_ads_change_events": {
        "display_name": "Change History",
        "description": "Google Ads account changes (budget, keywords, bids, etc.)",
        "date_column": "change_date_time",
        "date_type": "datetime"
    },
}


@router.get("/tables", response_model=List[TableInfo])
async def list_tables(
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Get list of all available tables with row counts (cached for 5 minutes)
    """
    logger.info(f"User user_id={current_user.id} fetching table list with row counts")

    try:
        tables = []

        for table_name, model in TABLE_MODELS.items():
            # Get row count (with caching)
            count = get_table_row_count(table_name, model, db, use_cache=True)

            metadata = TABLE_METADATA.get(table_name, {})

            tables.append(TableInfo(
                name=table_name,
                display_name=metadata.get("display_name", table_name),
                row_count=count,
                description=metadata.get("description", "")
            ))

        logger.success(f"Retrieved {len(tables)} tables")
        return tables

    except Exception as e:
        logger.error(f"Error fetching tables: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")


@router.get("/tables/{table_name}", response_model=TableDataResponse)
async def get_table_data(
    request: Request,
    table_name: str,
    search: Optional[str] = Query(None, description="Search query for filtering"),
    date_range: Optional[str] = Query("all", description="Date range filter: all, today, 7days, 30days, 90days"),
    start_date: Optional[str] = Query(None, description="Custom start date (YYYY-MM-DD format)"),
    end_date: Optional[str] = Query(None, description="Custom end date (YYYY-MM-DD format)"),
    sort_by: Optional[str] = Query(None, description="Column to sort by"),
    sort_order: Optional[str] = Query("desc", description="Sort order: asc or desc"),
    limit: int = Query(100, description="Maximum number of rows to return", le=1000),
    offset: int = Query(0, description="Number of rows to skip", ge=0),
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Get data from a specific table with optional filtering and sorting.

    Supports column-specific filters with operators:
    - column__eq=value (equal)
    - column__ne=value (not equal)
    - column__gt=value (greater than)
    - column__gte=value (greater than or equal)
    - column__lt=value (less than)
    - column__lte=value (less than or equal)
    - column__like=value (pattern matching)
    - column__in=val1,val2,val3 (in list)

    Examples:
    - ?quality_score__gte=7
    - ?match_type__in=EXACT,PHRASE
    - ?vob_verified__eq=true
    """
    logger.info(f"Fetching data from table: {table_name}")

    # Validate table name
    if table_name not in TABLE_MODELS:
        raise HTTPException(status_code=404, detail=f"Table '{table_name}' not found")

    try:
        model = TABLE_MODELS[table_name]

        # Build base query
        query = db.query(model)

        # Apply date range filter using helper function
        query = apply_date_filter(query, table_name, model, date_range, start_date, end_date)

        # Get total count before filtering
        total_count = query.count()

        # Apply search filter if provided
        if search:
            # Get all text/string columns
            inspector = inspect(model)
            search_filters = []

            for column in inspector.columns:
                if isinstance(column.type, (String, Text)):
                    search_filters.append(
                        getattr(model, column.name).ilike(f"%{search}%")
                    )

            if search_filters:
                from sqlalchemy import or_
                query = query.filter(or_(*search_filters))

        # Apply column-specific filters
        column_filters = parse_column_filters(request, model)
        if column_filters:
            for filter_expr in column_filters:
                query = query.filter(filter_expr)

        # Get filtered count
        filtered_count = query.count()

        # Apply sorting
        if sort_by:
            # Validate sort column exists
            inspector = inspect(model)
            valid_columns = [col.name for col in inspector.columns]

            if sort_by not in valid_columns:
                raise HTTPException(
                    status_code=400,
                    detail=f"Invalid sort column: {sort_by}. Valid columns: {', '.join(valid_columns)}"
                )

            # Get the column to sort by
            sort_column = getattr(model, sort_by)

            # Apply sort order with NULLS LAST
            if sort_order.lower() == "asc":
                query = query.order_by(sort_column.asc().nullslast())
            else:
                query = query.order_by(sort_column.desc().nullslast())
        else:
            # Default sorting by primary key descending
            if hasattr(model, 'id'):
                query = query.order_by(model.id.desc())
            elif hasattr(model, 'call_id'):
                query = query.order_by(model.call_id.desc())

        # Apply pagination
        results = query.offset(offset).limit(limit).all()

        # Get column names from the model (always, even if no results)
        # Exclude PII/PHI columns from API responses (HIPAA compliance)
        inspector = inspect(model)
        excluded = PII_EXCLUDED_COLUMNS.get(table_name, set())
        columns = [col.name for col in inspector.columns if col.name not in excluded]

        # Convert to dictionaries
        data = []

        if results:
            for row in results:
                row_dict = {}
                for column in columns:
                    value = getattr(row, column, None)

                    # Convert datetime to string
                    if isinstance(value, (datetime, date)):
                        value = value.isoformat()
                    # Convert Decimal/Float to float
                    elif isinstance(value, (float, int)) and not isinstance(value, bool):
                        value = float(value) if isinstance(value, float) else int(value)
                    # Convert None to empty string for display
                    elif value is None:
                        value = ""

                    row_dict[column] = value

                data.append(row_dict)

        logger.success(f"Retrieved {len(data)} rows from {table_name}")

        return TableDataResponse(
            table_name=table_name,
            total_rows=total_count,
            filtered_rows=filtered_count,
            data=data,
            columns=columns
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching table data: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")


@router.get("/tables/{table_name}/row/{row_id}")
async def get_row_details(
    table_name: str,
    row_id: int,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Get detailed information for a specific row
    """
    logger.info(f"Fetching row {row_id} from table: {table_name}")

    # Validate table name
    if table_name not in TABLE_MODELS:
        raise HTTPException(status_code=404, detail=f"Table '{table_name}' not found")

    try:
        model = TABLE_MODELS[table_name]

        # Handle CallLevelData which uses call_id instead of id
        if hasattr(model, 'id'):
            row = db.query(model).filter(model.id == row_id).first()
        elif hasattr(model, 'call_id'):
            row = db.query(model).filter(model.call_id == row_id).first()
        else:
            raise HTTPException(status_code=400, detail="Table has no identifiable primary key")

        if not row:
            raise HTTPException(status_code=404, detail=f"Row {row_id} not found")

        # Convert to dictionary (exclude PII/PHI columns)
        inspector = inspect(model)
        excluded = PII_EXCLUDED_COLUMNS.get(table_name, set())
        row_dict = {}

        for column in inspector.columns:
            if column.name in excluded:
                continue
            value = getattr(row, column.name, None)

            # Convert datetime to string
            if isinstance(value, (datetime, date)):
                value = value.isoformat()
            # Convert Decimal/Float to float
            elif isinstance(value, (float, int)) and not isinstance(value, bool):
                value = float(value) if isinstance(value, float) else int(value)

            row_dict[column.name] = value

        logger.success(f"Retrieved row {row_id} from {table_name}")
        return row_dict

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error fetching row details: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")


@router.get("/tables/{table_name}/schema", response_model=List[ColumnSchema])
async def get_table_schema(
    table_name: str,
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Get schema information for a table including column names, types, and constraints.

    Returns metadata for each column:
    - name: Column name
    - type: SQL data type
    - nullable: Whether NULL values are allowed
    - primary_key: Whether this is a primary key column
    - default: Default value (if any)
    - description: Column description/comment (if available)
    """
    logger.info(f"Fetching schema for table: {table_name}")

    # Validate table name
    if table_name not in TABLE_MODELS:
        raise HTTPException(status_code=404, detail=f"Table '{table_name}' not found")

    try:
        model = TABLE_MODELS[table_name]
        inspector = inspect(model)

        schema = []
        for column in inspector.columns:
            schema.append(ColumnSchema(
                name=column.name,
                type=str(column.type),
                nullable=column.nullable,
                primary_key=column.primary_key,
                default=str(column.default) if column.default is not None else None,
                description=column.comment or None
            ))

        logger.success(f"Retrieved schema for {table_name}: {len(schema)} columns")
        return schema

    except Exception as e:
        logger.error(f"Error fetching schema for {table_name}: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Schema error: {str(e)}")


@router.get("/tables/{table_name}/export")
async def export_table_data(
    request: Request,
    table_name: str,
    search: Optional[str] = Query(None, description="Search query for filtering"),
    date_range: Optional[str] = Query("all", description="Date range filter: all, today, 7days, 30days, 90days"),
    start_date: Optional[str] = Query(None, description="Custom start date (YYYY-MM-DD format)"),
    end_date: Optional[str] = Query(None, description="Custom end date (YYYY-MM-DD format)"),
    sort_by: Optional[str] = Query(None, description="Column to sort by"),
    sort_order: Optional[str] = Query("desc", description="Sort order: asc or desc"),
    current_user: dict = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """
    Export table data as CSV file with optional filtering and sorting.
    Streams data in batches to handle large datasets efficiently.

    Supports column-specific filters (same as get_table_data endpoint).
    """
    logger.info(f"Exporting data from table: {table_name}")

    # Validate table name
    if table_name not in TABLE_MODELS:
        raise HTTPException(status_code=404, detail=f"Table '{table_name}' not found")

    try:
        model = TABLE_MODELS[table_name]

        # Build base query (same logic as get_table_data)
        query = db.query(model)

        # Apply date range filter using helper function
        query = apply_date_filter(query, table_name, model, date_range, start_date, end_date)

        # Apply search filter
        if search:
            inspector = inspect(model)
            search_filters = []

            for column in inspector.columns:
                if isinstance(column.type, (String, Text)):
                    search_filters.append(
                        getattr(model, column.name).ilike(f"%{search}%")
                    )

            if search_filters:
                from sqlalchemy import or_
                query = query.filter(or_(*search_filters))

        # Apply column-specific filters
        column_filters = parse_column_filters(request, model)
        if column_filters:
            for filter_expr in column_filters:
                query = query.filter(filter_expr)

        # Apply sorting
        if sort_by:
            inspector = inspect(model)
            valid_columns = [col.name for col in inspector.columns]

            if sort_by not in valid_columns:
                raise HTTPException(
                    status_code=400,
                    detail=f"Invalid sort column: {sort_by}"
                )

            sort_column = getattr(model, sort_by)

            if sort_order.lower() == "asc":
                query = query.order_by(sort_column.asc().nullslast())
            else:
                query = query.order_by(sort_column.desc().nullslast())
        else:
            # Default sorting
            if hasattr(model, 'id'):
                query = query.order_by(model.id.desc())
            elif hasattr(model, 'call_id'):
                query = query.order_by(model.call_id.desc())

        # Get column names (exclude PII/PHI columns)
        inspector = inspect(model)
        excluded = PII_EXCLUDED_COLUMNS.get(table_name, set())
        columns = [col.name for col in inspector.columns if col.name not in excluded]

        # Stream CSV response
        def generate_csv():
            output = StringIO()
            writer = csv.DictWriter(output, fieldnames=columns)

            # Write header
            writer.writeheader()
            yield output.getvalue()
            output.truncate(0)
            output.seek(0)

            # Stream rows in batches
            batch_size = 1000
            offset = 0

            while True:
                rows = query.offset(offset).limit(batch_size).all()
                if not rows:
                    break

                for row in rows:
                    row_dict = {}
                    for column in columns:
                        value = getattr(row, column, None)

                        # Convert datetime to ISO string
                        if isinstance(value, (datetime, date)):
                            value = value.isoformat()
                        # Keep numbers as-is for CSV
                        elif value is None:
                            value = ""

                        row_dict[column] = value

                    writer.writerow(row_dict)
                    yield output.getvalue()
                    output.truncate(0)
                    output.seek(0)

                offset += batch_size

        # Generate filename with timestamp
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f"{table_name}_{timestamp}.csv"

        logger.success(f"Starting CSV export for {table_name}")

        return StreamingResponse(
            generate_csv(),
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename={filename}"}
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error exporting table data: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Export error: {str(e)}")


@router.get("/health")
async def health_check(db: Session = Depends(get_db)):
    """
    Check database connection health
    """
    try:
        db.execute(text("SELECT 1"))
        return {"status": "healthy", "database": "connected"}
    except Exception as e:
        logger.error(f"Database health check failed: {str(e)}")
        raise HTTPException(status_code=503, detail="Database connection failed")
