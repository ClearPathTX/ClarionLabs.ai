# Database Explorer - Improvement Tasks

**Project:** ClearPath ML Analytics - Database Explorer
**Created:** 2025-10-29
**Status:** Planning Phase

---

## Overview

This document outlines all planned improvements for the Database Explorer feature, including both backend API enhancements and frontend UI improvements.

**Current State:**
- 4 active tables (keyword_performance, call_level_data, crm_enhancement, ad_group_performance)
- Basic CRUD operations with pagination, search, and date filtering
- React frontend with table listing, data display, and row details

**Goal:** Enhance functionality, performance, and user experience for better data exploration.

---

## Task Categories

- 🔴 **High Priority** - Critical for performance/UX
- 🟡 **Medium Priority** - Significant improvements
- 🟢 **Nice to Have** - Quality of life enhancements
- 🔧 **Code Quality** - Refactoring and maintenance

---

## 🔴 HIGH PRIORITY TASKS

### Task 1: Optimize Row Count Queries ⚡
**Priority:** 🔴 High
**Category:** Backend Performance
**Estimated Time:** 2-3 hours

**Problem:**
- Current implementation runs `COUNT(*)` on all tables on every `/database/tables` request
- Slow performance on large tables (keyword_performance has 27,339 rows)
- Blocks response until all counts complete

**Solution:**
1. Implement caching layer with Redis/in-memory cache
2. Use PostgreSQL approximate counts from `pg_class.reltuples`
3. Add TTL of 5-10 minutes for cached counts
4. Option: Background job to refresh counts periodically

**Files to Modify:**
- `app/routes/database_explorer.py` (lines 81-95)

**Implementation:**
```python
# Option 1: PostgreSQL approximate count (fastest)
result = db.execute(text(
    f"SELECT reltuples::bigint FROM pg_class WHERE relname = '{table_name}'"
))
count = result.scalar() or 0

# Option 2: Cache with TTL
@lru_cache(maxsize=10)
def get_table_count_cached(table_name: str, cache_key: int):
    return db.query(model).count()

# Cache key changes every 5 minutes
cache_key = int(time.time() // 300)
count = get_table_count_cached(table_name, cache_key)
```

**Acceptance Criteria:**
- [ ] Response time < 200ms for `/database/tables`
- [ ] Counts accurate within 5% for large tables
- [ ] Cache invalidation works correctly
- [ ] No breaking changes to API response

---

### Task 2: Add Column Sorting 📊
**Priority:** 🔴 High
**Category:** Backend + Frontend Feature
**Estimated Time:** 4-5 hours

**Problem:**
- Users cannot sort data by columns (clicks, cost, conversions, etc.)
- Always displays rows in ID descending order
- Hard to find top/bottom performers

**Solution:**

**Backend Changes:**
1. Add `sort_by` and `sort_order` query parameters
2. Validate sort column exists in table
3. Apply ORDER BY clause dynamically

**Frontend Changes:**
1. Add clickable column headers
2. Show sort indicator (↑/↓)
3. Toggle between ASC/DESC/NONE
4. Remember sort state per table

**Files to Modify:**
- Backend: `app/routes/database_explorer.py` (lines 102-238)
- Frontend: `Front_End_UI/clearpath-ui/src/pages/Database.tsx`
- Frontend: `Front_End_UI/clearpath-ui/src/services/databaseApi.ts`

**Backend Implementation:**
```python
@router.get("/tables/{table_name}", response_model=TableDataResponse)
async def get_table_data(
    table_name: str,
    sort_by: Optional[str] = Query(None, description="Column to sort by"),
    sort_order: Optional[str] = Query("desc", description="Sort order: asc or desc"),
    # ... existing parameters
):
    # Validate sort column
    if sort_by:
        inspector = inspect(model)
        valid_columns = [col.name for col in inspector.columns]
        if sort_by not in valid_columns:
            raise HTTPException(400, f"Invalid sort column: {sort_by}")

        # Apply sorting
        sort_column = getattr(model, sort_by)
        if sort_order.lower() == "asc":
            query = query.order_by(sort_column.asc())
        else:
            query = query.order_by(sort_column.desc())
```

**Frontend Implementation:**
```typescript
// Add to Database.tsx state
const [sortBy, setSortBy] = useState<string | null>(null)
const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('desc')

// Column header click handler
const handleColumnSort = (column: string) => {
  if (sortBy === column) {
    setSortOrder(sortOrder === 'asc' ? 'desc' : 'asc')
  } else {
    setSortBy(column)
    setSortOrder('desc')
  }
}

// Update API call
const params = {
  search, date_range, limit, offset,
  sort_by: sortBy || undefined,
  sort_order: sortOrder
}
```

**Acceptance Criteria:**
- [ ] Backend validates sort columns
- [ ] Frontend shows sort indicators on column headers
- [ ] Clicking column header toggles sort order
- [ ] Numeric columns sort numerically (not alphabetically)
- [ ] Null values handled correctly (always last)
- [ ] Sort state persists during pagination

---

### Task 3: Add Server-Side Export Endpoint 📥
**Priority:** 🔴 High
**Category:** Backend Feature
**Estimated Time:** 3-4 hours

**Problem:**
- Current CSV export is client-side only
- Limited to current pagination (max 1000 rows with limit)
- Cannot export full datasets (keyword_performance has 27K rows)
- Large exports freeze browser

**Solution:**
1. Add `/tables/{table_name}/export` endpoint
2. Generate CSV server-side using streaming response
3. Apply same filters (search, date_range) as table query
4. Return file with proper headers for download

**Files to Modify:**
- Backend: `app/routes/database_explorer.py` (new endpoint)

**Implementation:**
```python
from fastapi.responses import StreamingResponse
import csv
from io import StringIO

@router.get("/tables/{table_name}/export")
async def export_table_data(
    table_name: str,
    search: Optional[str] = None,
    date_range: Optional[str] = "all",
    api_key: str = Depends(get_api_key),
    db: Session = Depends(get_db)
):
    """Export table data as CSV file"""

    if table_name not in TABLE_MODELS:
        raise HTTPException(status_code=404, detail=f"Table '{table_name}' not found")

    model = TABLE_MODELS[table_name]

    # Build query with same filters as get_table_data
    query = db.query(model)
    # ... apply date_range and search filters ...

    # Stream CSV response
    def generate_csv():
        output = StringIO()
        inspector = inspect(model)
        columns = [col.name for col in inspector.columns]

        writer = csv.DictWriter(output, fieldnames=columns)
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
                row_dict = {col: getattr(row, col) for col in columns}
                writer.writerow(row_dict)
                yield output.getvalue()
                output.truncate(0)
                output.seek(0)

            offset += batch_size

    filename = f"{table_name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"

    return StreamingResponse(
        generate_csv(),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )
```

**Frontend Changes:**
```typescript
// Add to databaseApi.ts
export const exportTableData = async (
  tableName: string,
  search?: string,
  dateRange?: string
): Promise<void> => {
  const params = new URLSearchParams()
  if (search) params.append('search', search)
  if (dateRange) params.append('date_range', dateRange)

  const response = await fetch(
    `${API_URL}/database/tables/${tableName}/export?${params}`,
    {
      headers: { Authorization: `Bearer ${API_KEY}` }
    }
  )

  const blob = await response.blob()
  const url = window.URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `${tableName}_export.csv`
  a.click()
}
```

**Acceptance Criteria:**
- [ ] Export endpoint returns CSV file
- [ ] Handles large datasets (27K+ rows) without timeout
- [ ] Applies same filters as table query
- [ ] Filename includes table name and timestamp
- [ ] Memory efficient (streaming, not loading all into RAM)
- [ ] Frontend triggers download automatically

---

## 🟡 MEDIUM PRIORITY TASKS

### Task 4: Add Column-Specific Filtering 🔍
**Priority:** 🟡 Medium
**Category:** Backend + Frontend Feature
**Estimated Time:** 5-6 hours

**Problem:**
- Search only works across ALL text columns
- Cannot filter by specific column values
- Cannot do numeric comparisons (e.g., quality_score > 7)

**Solution:**
1. Add dynamic query parameter filtering
2. Support operators: `eq`, `ne`, `gt`, `gte`, `lt`, `lte`, `like`, `in`
3. Frontend: Add filter builder UI

**Example API Calls:**
```
GET /database/tables/keyword_performance?quality_score__gte=7
GET /database/tables/keyword_performance?match_type__in=EXACT,PHRASE
GET /database/tables/call_level_data?city__like=Los%20Angeles
GET /database/tables/crm_enhancement?vob_verified__eq=true
```

**Files to Modify:**
- Backend: `app/routes/database_explorer.py`
- Frontend: `Front_End_UI/clearpath-ui/src/pages/Database.tsx` (add filter builder)

**Implementation:**
```python
# Parse dynamic filters from query params
def parse_column_filters(request: Request, model) -> List:
    filters = []
    inspector = inspect(model)
    valid_columns = {col.name: col for col in inspector.columns}

    for key, value in request.query_params.items():
        if '__' in key:
            column_name, operator = key.rsplit('__', 1)

            if column_name not in valid_columns:
                continue

            column = getattr(model, column_name)

            if operator == 'eq':
                filters.append(column == value)
            elif operator == 'ne':
                filters.append(column != value)
            elif operator == 'gt':
                filters.append(column > value)
            elif operator == 'gte':
                filters.append(column >= value)
            elif operator == 'lt':
                filters.append(column < value)
            elif operator == 'lte':
                filters.append(column <= value)
            elif operator == 'like':
                filters.append(column.ilike(f"%{value}%"))
            elif operator == 'in':
                filters.append(column.in_(value.split(',')))

    return filters
```

**Acceptance Criteria:**
- [ ] Supports all operators: eq, ne, gt, gte, lt, lte, like, in
- [ ] Validates column names and types
- [ ] Works with numeric, text, date, and boolean columns
- [ ] Frontend has filter builder UI
- [ ] Can combine multiple filters
- [ ] Shows active filters with remove option

---

### Task 5: Add Table Schema Endpoint 📋
**Priority:** 🟡 Medium
**Category:** Backend Feature
**Estimated Time:** 2-3 hours

**Problem:**
- Frontend doesn't know column types
- Cannot render appropriate input types (number vs text)
- No column descriptions or constraints visible

**Solution:**
Add `/tables/{table_name}/schema` endpoint returning column metadata.

**Files to Modify:**
- Backend: `app/routes/database_explorer.py` (new endpoint)

**Implementation:**
```python
class ColumnSchema(BaseModel):
    name: str
    type: str
    nullable: bool
    primary_key: bool
    default: Optional[Any]
    description: Optional[str]

@router.get("/tables/{table_name}/schema", response_model=List[ColumnSchema])
async def get_table_schema(
    table_name: str,
    api_key: str = Depends(get_api_key),
    db: Session = Depends(get_db)
):
    """Get schema information for a table"""

    if table_name not in TABLE_MODELS:
        raise HTTPException(status_code=404, detail=f"Table '{table_name}' not found")

    model = TABLE_MODELS[table_name]
    inspector = inspect(model)

    schema = []
    for column in inspector.columns:
        schema.append(ColumnSchema(
            name=column.name,
            type=str(column.type),
            nullable=column.nullable,
            primary_key=column.primary_key,
            default=column.default,
            description=column.comment or None
        ))

    return schema
```

**Acceptance Criteria:**
- [ ] Returns column names, types, constraints
- [ ] Indicates primary keys
- [ ] Shows nullable columns
- [ ] Includes column descriptions if available
- [ ] Frontend uses schema to improve UX

---

### Task 6: Improve Date Handling 📅
**Priority:** 🟡 Medium
**Category:** Backend Refactoring
**Estimated Time:** 2 hours

**Problem:**
- Lines 128-166 manually check multiple date column names
- Brittle code that breaks if column names change
- Hard to add new tables with different date columns

**Solution:**
Create table metadata mapping for date columns.

**Files to Modify:**
- Backend: `app/routes/database_explorer.py` (lines 47-65 and 128-166)

**Implementation:**
```python
# Add to TABLE_METADATA
TABLE_METADATA = {
    "keyword_performance": {
        "display_name": "Keyword Performance",
        "description": "Keyword-level performance and quality metrics",
        "date_column": "date",  # Add this
        "date_type": "date"     # Add this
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
    "ad_group_performance": {
        "display_name": "Ad Group Data",
        "description": "Ad group level performance metrics",
        "date_column": "date",
        "date_type": "date"
    },
}

# Simplified date filtering
metadata = TABLE_METADATA.get(table_name, {})
date_column_name = metadata.get("date_column")

if date_column_name and date_range != "all":
    date_column = getattr(model, date_column_name)
    # ... apply filters
```

**Acceptance Criteria:**
- [ ] Date column configuration in TABLE_METADATA
- [ ] Removes hasattr checks (lines 129-136)
- [ ] Easier to add new tables
- [ ] No breaking changes to API

---

### Task 7: Add Custom Date Range 📆
**Priority:** 🟡 Medium
**Category:** Backend + Frontend Feature
**Estimated Time:** 3-4 hours

**Problem:**
- Only preset date ranges (today, 7/30/90 days)
- Cannot specify custom start/end dates
- Cannot analyze specific time periods

**Solution:**
Add `start_date` and `end_date` query parameters.

**Files to Modify:**
- Backend: `app/routes/database_explorer.py`
- Frontend: `Front_End_UI/clearpath-ui/src/pages/Database.tsx`

**Backend Implementation:**
```python
@router.get("/tables/{table_name}", response_model=TableDataResponse)
async def get_table_data(
    table_name: str,
    date_range: Optional[str] = Query("all", description="Preset: all, today, 7days, 30days, 90days"),
    start_date: Optional[str] = Query(None, description="Custom start date (YYYY-MM-DD)"),
    end_date: Optional[str] = Query(None, description="Custom end date (YYYY-MM-DD)"),
    # ... other params
):
    # Custom dates override preset ranges
    if start_date or end_date:
        if start_date:
            start = datetime.fromisoformat(start_date)
            query = query.filter(date_column >= start)
        if end_date:
            end = datetime.fromisoformat(end_date)
            query = query.filter(date_column <= end)
    elif date_range != "all":
        # Use preset ranges
```

**Frontend Implementation:**
- Add date picker component (React DatePicker or similar)
- Replace dropdown with date range selector
- Show preset shortcuts + custom range option

**Acceptance Criteria:**
- [ ] Accepts ISO format dates (YYYY-MM-DD)
- [ ] Validates date format and range
- [ ] Custom dates override preset ranges
- [ ] Frontend has date picker UI
- [ ] Shows selected date range clearly

---

### Task 8: Add Aggregation Endpoint 📈
**Priority:** 🟡 Medium
**Category:** Backend Feature
**Estimated Time:** 4-5 hours

**Problem:**
- Cannot get table summaries without fetching all rows
- No way to calculate SUM, AVG, MIN, MAX server-side
- Useful for dashboard widgets and quick insights

**Solution:**
Add `/tables/{table_name}/aggregate` endpoint.

**Files to Modify:**
- Backend: `app/routes/database_explorer.py` (new endpoint)

**Implementation:**
```python
from sqlalchemy import func

class AggregationRequest(BaseModel):
    columns: List[str]
    functions: List[str]  # sum, avg, min, max, count
    group_by: Optional[List[str]] = None
    filters: Optional[Dict[str, Any]] = None

class AggregationResponse(BaseModel):
    aggregations: List[Dict[str, Any]]

@router.post("/tables/{table_name}/aggregate")
async def aggregate_table_data(
    table_name: str,
    request: AggregationRequest,
    api_key: str = Depends(get_api_key),
    db: Session = Depends(get_db)
):
    """Get aggregated metrics for a table"""

    model = TABLE_MODELS[table_name]

    # Build aggregation functions
    agg_funcs = []
    for col, func_name in zip(request.columns, request.functions):
        column = getattr(model, col)

        if func_name == "sum":
            agg_funcs.append(func.sum(column).label(f"{col}_sum"))
        elif func_name == "avg":
            agg_funcs.append(func.avg(column).label(f"{col}_avg"))
        elif func_name == "min":
            agg_funcs.append(func.min(column).label(f"{col}_min"))
        elif func_name == "max":
            agg_funcs.append(func.max(column).label(f"{col}_max"))
        elif func_name == "count":
            agg_funcs.append(func.count(column).label(f"{col}_count"))

    query = db.query(*agg_funcs)

    # Apply group by
    if request.group_by:
        group_cols = [getattr(model, col) for col in request.group_by]
        query = query.group_by(*group_cols)

    results = query.all()
    return {"aggregations": [dict(r) for r in results]}
```

**Example Usage:**
```
POST /database/tables/keyword_performance/aggregate
{
  "columns": ["cost", "conversions", "clicks"],
  "functions": ["sum", "sum", "sum"],
  "group_by": ["campaign_id"]
}

Response:
{
  "aggregations": [
    {"campaign_id": 123, "cost_sum": 5000, "conversions_sum": 50, "clicks_sum": 1000},
    {"campaign_id": 456, "cost_sum": 3000, "conversions_sum": 30, "clicks_sum": 600}
  ]
}
```

**Acceptance Criteria:**
- [ ] Supports sum, avg, min, max, count functions
- [ ] Supports group by multiple columns
- [ ] Validates column names and types
- [ ] Works with filters from main query
- [ ] Returns formatted results

---

## 🟢 NICE TO HAVE TASKS

### Task 9: Add Caching Layer
**Priority:** 🟢 Nice to Have
**Category:** Backend Performance
**Estimated Time:** 4-5 hours

**Implementation:**
- Add Redis or in-memory LRU cache
- Cache table lists, row counts, common queries
- 5-minute TTL for most queries
- Cache invalidation on data updates

**Files to Modify:**
- `app/routes/database_explorer.py`
- `app/core/config.py` (add Redis config)

---

### Task 10: Add Rate Limiting
**Priority:** 🟢 Nice to Have
**Category:** Backend Security
**Estimated Time:** 2-3 hours

**Implementation:**
- Use `slowapi` library
- Limit to 100 requests/minute per API key
- Return 429 status with retry-after header

**Files to Modify:**
- `app/routes/database_explorer.py`
- `requirements.txt` (add slowapi)

---

### Task 11: Improve Error Messages
**Priority:** 🟢 Nice to Have
**Category:** Backend UX
**Estimated Time:** 2 hours

**Changes:**
- Return specific error codes (invalid filter, bad date format)
- Include suggestions for fixing errors
- Add error details in response body

---

### Task 12: Add Column Metadata to Response
**Priority:** 🟢 Nice to Have
**Category:** Backend Feature
**Estimated Time:** 2 hours

**Implementation:**
```python
class ColumnInfo(BaseModel):
    name: str
    type: str
    format: Optional[str]  # currency, percentage, number, date

class TableDataResponse(BaseModel):
    # ... existing fields
    columns: List[ColumnInfo]  # Enhanced from List[str]
```

---

### Task 13: Add Bulk Operations
**Priority:** 🟢 Nice to Have
**Category:** Backend Feature
**Estimated Time:** 6-8 hours

**Features:**
- Export multiple tables as ZIP
- Compare data across tables
- Join queries across related tables

---

### Task 14: Frontend Enhancements
**Priority:** 🟢 Nice to Have
**Category:** Frontend UX
**Estimated Time:** 8-10 hours

**Features:**
- Column resizing (draggable widths)
- Column visibility toggle (show/hide)
- Saved filters (save common filter combinations)
- Keyboard shortcuts (arrow keys, Cmd+F)
- Infinite scroll option (alternative to pagination)

---

## 🔧 CODE QUALITY TASKS

### Task 15: Refactor Repeated Logic
**Priority:** 🔧 Code Quality
**Category:** Backend Refactoring
**Estimated Time:** 2 hours

**Changes:**
- Extract primary key detection to helper function
- Lines 191-196 and 261-266 have duplicate code
- Create `get_primary_key_column(model)` helper

**Files to Modify:**
- `app/routes/database_explorer.py`

**Implementation:**
```python
def get_primary_key_column(model):
    """Get the primary key column for a model"""
    if hasattr(model, 'id'):
        return model.id
    elif hasattr(model, 'call_id'):
        return model.call_id
    else:
        inspector = inspect(model)
        for col in inspector.columns:
            if col.primary_key:
                return getattr(model, col.name)
    return None

# Usage
pk_column = get_primary_key_column(model)
if pk_column is None:
    raise HTTPException(400, "Table has no identifiable primary key")

results = query.order_by(pk_column.desc()).offset(offset).limit(limit).all()
```

---

### Task 16: Add Type Hints
**Priority:** 🔧 Code Quality
**Category:** Backend Code Quality
**Estimated Time:** 1 hour

**Changes:**
- Add return type hints to all functions
- Ensure all parameters have type annotations
- Use `mypy` for type checking

**Example:**
```python
async def get_row_details(
    table_name: str,
    row_id: int,
    api_key: str = Depends(get_api_key),
    db: Session = Depends(get_db)
) -> Dict[str, Any]:  # Add return type
```

---

### Task 17: Move Constants to Config
**Priority:** 🔧 Code Quality
**Category:** Backend Refactoring
**Estimated Time:** 1-2 hours

**Changes:**
- Move `TABLE_MODELS` and `TABLE_METADATA` to separate config file
- Create `app/config/database_tables.py`
- Makes it easier to add/remove tables
- Separates configuration from business logic

**New File:**
```python
# app/config/database_tables.py
from app.models.sqlalchemy_models import (
    CRMEnhancement,
    AdGroupPerformance,
    CallLevelData,
    KeywordPerformance
)

TABLE_MODELS = {
    "keyword_performance": KeywordPerformance,
    "call_level_data": CallLevelData,
    "crm_enhancement": CRMEnhancement,
    "ad_group_performance": AdGroupPerformance,
}

TABLE_METADATA = {
    # ... metadata
}
```

---

## Implementation Order

### Phase 1: Performance & Core Features (Week 1)
1. Task 1: Optimize Row Count Queries (2-3 hrs)
2. Task 2: Add Column Sorting (4-5 hrs)
3. Task 3: Add Server-Side Export (3-4 hrs)
4. Task 6: Improve Date Handling (2 hrs)

**Total:** ~13 hours

### Phase 2: Enhanced Filtering (Week 2)
5. Task 4: Column-Specific Filtering (5-6 hrs)
6. Task 5: Table Schema Endpoint (2-3 hrs)
7. Task 7: Custom Date Range (3-4 hrs)

**Total:** ~12 hours

### Phase 3: Advanced Features (Week 3)
8. Task 8: Aggregation Endpoint (4-5 hrs)
9. Task 15: Refactor Repeated Logic (2 hrs)
10. Task 16: Add Type Hints (1 hr)
11. Task 17: Move Constants to Config (1-2 hrs)

**Total:** ~9 hours

### Phase 4: Polish & Optimization (Week 4)
12. Task 9: Caching Layer (4-5 hrs)
13. Task 10: Rate Limiting (2-3 hrs)
14. Task 11: Improve Error Messages (2 hrs)
15. Task 14: Frontend Enhancements (8-10 hrs)

**Total:** ~18 hours

---

## Testing Checklist

For each task, ensure:
- [ ] Unit tests written and passing
- [ ] API endpoint tested with Postman/cURL
- [ ] Frontend integration tested
- [ ] Performance benchmarked (if applicable)
- [ ] Error cases handled
- [ ] Documentation updated
- [ ] No breaking changes to existing API

---

## Success Metrics

**Performance:**
- `/database/tables` response time < 200ms
- Large table queries (27K rows) < 1s
- Export 27K rows < 5s

**UX:**
- Column sorting works on all tables
- Custom date ranges functional
- Export full datasets without browser freeze

**Code Quality:**
- Type hints on all functions
- No duplicate code
- Configuration separated from logic

---

## Notes

- All backend changes maintain backward compatibility
- Frontend can be updated incrementally
- Database migrations not required (no schema changes)
- AWS RDS PostgreSQL connection unchanged

---

## Next Steps

1. Review and prioritize tasks with team
2. Set up development branch for database explorer improvements
3. Begin Phase 1 implementation
4. Create pull request template for reviews
5. Update API documentation as features are added

---

**Last Updated:** 2025-10-29
**Maintained By:** ClearPath ML Analytics Team
