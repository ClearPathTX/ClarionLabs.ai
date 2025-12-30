# Database Explorer - Real AWS RDS Integration

Your Database Explorer now connects directly to your AWS RDS PostgreSQL database!

## What Changed

### Backend (FastAPI)
- **New API Routes**: [app/routes/database_explorer.py](app/routes/database_explorer.py)
  - `GET /database/tables` - List all tables with row counts
  - `GET /database/tables/{table_name}` - Get table data with filtering
  - `GET /database/tables/{table_name}/row/{row_id}` - Get row details
  - `GET /database/health` - Database health check

### Frontend (React)
- **New API Service**: [Front_End_UI/clearpath-ui/src/services/databaseApi.ts](Front_End_UI/clearpath-ui/src/services/databaseApi.ts)
  - TypeScript service for database operations
  - CSV export functionality

- **Updated Component**: [Front_End_UI/clearpath-ui/src/pages/Database.tsx](Front_End_UI/clearpath-ui/src/pages/Database.tsx)
  - Removed all mock data
  - Added real-time loading states
  - Added error handling with retry
  - Added pagination (50 rows per page)
  - Added search with debounce (500ms)
  - Added date range filtering

## Available Tables

Your 6 AWS RDS tables are now accessible:

1. **Campaign Performance** - Campaign-level aggregated metrics
2. **Keyword Performance** - Keyword-level performance and quality metrics
3. **Call Tracking** - Call data with transcripts, outcomes, and demographics
4. **CRM & Leads** - Lead data with VOB verification and admission status
5. **Ad Group Data** - Ad group level performance metrics
6. **Conversion Actions** - Google Ads conversion tracking by action type

## Features

### 1. Table Browser
- Sidebar shows all tables with live row counts
- Click any table to view its data
- Table descriptions on hover

### 2. Search & Filter
- **Search**: Type to filter across all text columns (debounced)
- **Date Range**: Filter by date (Today, Last 7/30/90 days, All Time)
- **Pagination**: Navigate through 50 rows at a time

### 3. Export
- Export current view to CSV
- Includes filtered results
- Handles special characters and commas

### 4. Row Details
- Click any row to view full details in side drawer
- All columns displayed with proper formatting
- Boolean values shown as Yes/No
- Null values shown as "-"

## How to Test

### 1. Start Backend

```bash
cd /Users/bencastro/Documents/ClearPath/clearpath-ml-analytics

# Make sure backend is running
./scripts/start_services.sh

# Or manually:
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

### 2. Start Frontend

```bash
cd /Users/bencastro/Documents/ClearPath/clearpath-ml-analytics/Front_End_UI/clearpath-ui

# Install dependencies (if needed)
npm install

# Start dev server
npm run dev
```

### 3. Test the Connection

**Option A: Via API (Terminal)**
```bash
# Check database health
curl http://127.0.0.1:8000/database/health

# Get table list
curl -H "Authorization: Bearer clearpath-ml-dev-key-2024" \
  http://127.0.0.1:8000/database/tables

# Get campaign performance data
curl -H "Authorization: Bearer clearpath-ml-dev-key-2024" \
  "http://127.0.0.1:8000/database/tables/campaign_performance?limit=10"
```

**Option B: Via UI (Browser)**
1. Open http://localhost:5173
2. Navigate to **Database Explorer**
3. You should see all 6 tables in the sidebar with real row counts
4. Click on any table to view data
5. Try searching, filtering by date, and exporting

## API Endpoints

### List Tables
```http
GET /database/tables
Authorization: Bearer clearpath-ml-dev-key-2024
```

**Response:**
```json
[
  {
    "name": "campaign_performance",
    "display_name": "Campaign Performance",
    "row_count": 1250,
    "description": "Campaign-level aggregated metrics..."
  }
]
```

### Get Table Data
```http
GET /database/tables/{table_name}?search=query&date_range=30days&limit=50&offset=0
Authorization: Bearer clearpath-ml-dev-key-2024
```

**Response:**
```json
{
  "table_name": "campaign_performance",
  "total_rows": 1250,
  "filtered_rows": 45,
  "data": [
    {
      "id": 1,
      "campaign_id": 12345,
      "campaign_name": "Brand Campaign",
      "impressions": 50000,
      "clicks": 2500,
      "cost_micros": 1500000000,
      "conversions": 125,
      "date": "2025-10-29"
    }
  ],
  "columns": ["id", "campaign_id", "campaign_name", ...]
}
```

### Get Row Details
```http
GET /database/tables/{table_name}/row/{row_id}
Authorization: Bearer clearpath-ml-dev-key-2024
```

## Error Handling

The UI now handles:
- **Connection errors**: Shows error banner with retry button
- **Empty tables**: Shows friendly "No data found" message
- **Loading states**: Spinner while fetching data
- **Invalid searches**: Shows "No results" when search returns nothing

## Performance Features

1. **Pagination**: Only loads 50 rows at a time
2. **Debounced Search**: Waits 500ms before searching
3. **Indexed Queries**: Uses database indexes for fast filtering
4. **Lazy Loading**: Tables load data only when selected

## Troubleshooting

### Issue: "Failed to load tables"
**Cause**: Backend not running or wrong URL

**Fix:**
```bash
# Check backend is running
curl http://127.0.0.1:8000/health

# Check database connection
curl http://127.0.0.1:8000/database/health

# Restart backend
cd /Users/bencastro/Documents/ClearPath/clearpath-ml-analytics
./scripts/start_services.sh
```

### Issue: "No data found"
**Possible causes:**
1. Table is actually empty
2. Date filter is too restrictive
3. Search query has no matches

**Fix:**
- Try "All Time" date range
- Clear search query
- Check another table

### Issue: TypeScript errors
**Fix:**
```bash
cd Front_End_UI/clearpath-ui
npm install
# Restart dev server
```

### Issue: "Authorization failed"
**Cause**: API key mismatch

**Fix:**
Check your `.env` file has:
```
VITE_API_KEY=clearpath-ml-dev-key-2024
```

## Next Steps (Optional Enhancements)

### 1. Column Sorting
Add sortable column headers:
```typescript
const [sortColumn, setSortColumn] = useState<string>('')
const [sortDirection, setSortDirection] = useState<'asc' | 'desc'>('asc')
```

### 2. Advanced Filters
Add filters for specific columns:
```typescript
const [columnFilters, setColumnFilters] = useState<Record<string, string>>({})
```

### 3. Bulk Export
Export entire table (not just current page):
```typescript
const exportFullTable = async () => {
  const allData = await databaseApi.getTableData(selectedTable, {
    limit: 10000
  })
  databaseApi.exportToCSV(allData.data, selectedTable)
}
```

### 4. Real-time Updates
Add auto-refresh for tables:
```typescript
useEffect(() => {
  const interval = setInterval(() => {
    loadTableData()
  }, 30000) // Refresh every 30 seconds

  return () => clearInterval(interval)
}, [selectedTable])
```

## Summary

Your Database Explorer is now:
- ✅ Connected to AWS RDS PostgreSQL
- ✅ Displaying all 6 real tables
- ✅ Showing actual row counts
- ✅ Fetching real data with pagination
- ✅ Searching across columns
- ✅ Filtering by date range
- ✅ Exporting to CSV
- ✅ Displaying row details
- ✅ Handling errors gracefully
- ✅ Loading states for better UX

**No more mock data!** 🎉

Start exploring your real marketing data now!
