# Database Explorer App — Complete Test Plan

> **App**: Database Explorer (`/database`)
> **Frontend**: `Front_End_UI/clearpath-ui/src/pages/Database.tsx`
> **Backend**: `app/routes/database_explorer.py`
> **API Service**: `Front_End_UI/clearpath-ui/src/services/databaseApi.ts`
> **Date**: 2026-02-11

---

## Table of Contents

1. [Authentication & Authorization](#1-authentication--authorization)
2. [Page Load & Initial State](#2-page-load--initial-state)
3. [Table Sidebar](#3-table-sidebar)
4. [KPI Cards](#4-kpi-cards)
5. [Data Table Display](#5-data-table-display)
6. [Text Search](#6-text-search)
7. [Date Range Filtering](#7-date-range-filtering)
8. [Custom Date Range](#8-custom-date-range)
9. [Column Sorting](#9-column-sorting)
10. [Pagination](#10-pagination)
11. [Row Detail Drawer](#11-row-detail-drawer)
12. [CSV Export](#12-csv-export)
13. [Active Filters Display & Clear](#13-active-filters-display--clear)
14. [Error Handling](#14-error-handling)
15. [Loading States](#15-loading-states)
16. [Empty States](#16-empty-states)
17. [Backend API Endpoint Tests](#17-backend-api-endpoint-tests)
18. [Navigation & Header](#18-navigation--header)

---

## 1. Authentication & Authorization

### TEST 1.1 — Unauthenticated user is redirected to login
- **Steps**: Navigate to `/database` without being logged in (no JWT token in localStorage)
- **Expected**: User is redirected to `/login`
- **Verify**: URL changes to `/login`, Database page never renders

### TEST 1.2 — Authenticated user can access the page
- **Steps**: Log in with valid credentials, then navigate to `/database`
- **Expected**: Database Explorer page loads, table list populates
- **Verify**: Sidebar shows tables, no redirect occurs

### TEST 1.3 — Expired JWT token triggers redirect
- **Steps**: Set an expired JWT token in localStorage, navigate to `/database`
- **Expected**: API returns 401, user is redirected to `/login`
- **Verify**: `authApi.isAuthenticated()` check or API 401 response triggers redirect

### TEST 1.4 — API calls include Bearer token
- **Steps**: Open Network tab, load `/database` page while authenticated
- **Expected**: Every request to `/database/*` endpoints includes `Authorization: Bearer <token>` header
- **Verify**: Check `GET /database/tables` request headers in Network tab

---

## 2. Page Load & Initial State

### TEST 2.1 — Tables load automatically on mount
- **Steps**: Navigate to `/database`
- **Expected**: `GET /database/tables` is called, sidebar populates with 10 tables
- **Verify**: Sidebar shows all 10 tables with names and row counts

### TEST 2.2 — First table is auto-selected
- **Steps**: Navigate to `/database` (fresh load)
- **Expected**: The first table in the list (`keyword_performance`) is automatically selected and highlighted
- **Verify**: Sidebar highlights first table, data grid loads its data

### TEST 2.3 — Table data loads for auto-selected table
- **Steps**: Navigate to `/database`
- **Expected**: After tables load, `GET /database/tables/keyword_performance` is called with default params (`limit=50`, `offset=0`, `sort_order=desc`)
- **Verify**: Data grid shows rows, KPI cards populate

### TEST 2.4 — All default state values are correct
- **Steps**: Navigate to `/database`, inspect initial state
- **Expected**:
  - `searchQuery` = `""` (empty)
  - `dateRange` = `"all"`
  - `customStartDate` = `""` (empty)
  - `customEndDate` = `""` (empty)
  - `sortBy` = `null`
  - `sortOrder` = `"desc"`
  - `currentPage` = `0`
  - `selectedRow` = `null`
  - `pageSize` = `50`
- **Verify**: No active filter chips, no sort arrows active, page 1 selected, no drawer open

---

## 3. Table Sidebar

### TEST 3.1 — All 10 tables are displayed
- **Steps**: Load the Database page
- **Expected**: Sidebar lists exactly these 10 tables:
  1. Keyword Performance
  2. Call Tracking
  3. CRM & Leads
  4. Ad Group Data
  5. Campaign Performance
  6. Search Terms
  7. Ad Group Performance
  8. Individual Ads
  9. Conversion Actions
  10. Change History
- **Verify**: Count sidebar items = 10, display names match TABLE_METADATA

### TEST 3.2 — Each table shows its row count
- **Steps**: Load the Database page
- **Expected**: Each table entry shows a badge with its row count (formatted with commas, e.g. "27,339")
- **Verify**: Row counts are non-zero integers, formatted with `toLocaleString()`

### TEST 3.3 — Clicking a table switches selection
- **Steps**: Click on "CRM & Leads" in the sidebar
- **Expected**:
  - "CRM & Leads" becomes highlighted (cyan/blue gradient border)
  - Previous table becomes unhighlighted
  - Data grid reloads with `crm_enhancement` data
  - `currentPage` resets to 0
  - `selectedRow` clears (drawer closes)
- **Verify**: API call `GET /database/tables/crm_enhancement` fires, grid shows new data

### TEST 3.4 — Selected table shows description
- **Steps**: Select any table in the sidebar
- **Expected**: The selected table entry expands to show a short description text below the name
- **Verify**: Description text is visible only for the selected table, not for others

### TEST 3.5 — Sidebar header shows table count
- **Steps**: Load the page
- **Expected**: Sidebar header says "AWS RDS Tables" with "{N} tables available" subtitle
- **Verify**: Shows "10 tables available"

### TEST 3.6 — Table hover states work
- **Steps**: Hover over an unselected table in the sidebar
- **Expected**: Background lightens, text color changes to white
- **Verify**: CSS transition is smooth, no layout shift

---

## 4. KPI Cards

### TEST 4.1 — Total Tables card shows correct count
- **Steps**: Load the page
- **Expected**: "Total Tables" card shows `10`
- **Verify**: Value matches `tables.length`

### TEST 4.2 — Total Rows card shows sum across all tables
- **Steps**: Load the page
- **Expected**: "Total Rows" card shows the sum of all table row counts (formatted with commas)
- **Verify**: Value equals `tables.reduce((sum, t) => sum + t.row_count, 0)`

### TEST 4.3 — Table Rows card shows filtered row count
- **Steps**: Select a table, observe the "Table Rows" KPI
- **Expected**: Shows `tableData.filtered_rows` for the currently selected table
- **Verify**: When filters are applied, this number decreases accordingly

### TEST 4.4 — Columns card shows column count for selected table
- **Steps**: Select a table
- **Expected**: "Columns" card shows `tableData.columns.length`
- **Verify**: Matches the number of column headers in the data grid

### TEST 4.5 — KPI cards show dash when no table selected
- **Steps**: (Edge case) If no table is selected
- **Expected**: "Table Rows" and "Columns" cards show `—` instead of a number
- **Verify**: Subtitle says "Select a table"

### TEST 4.6 — KPI cards update when switching tables
- **Steps**: Switch from `keyword_performance` to `call_level_data`
- **Expected**: "Table Rows" and "Columns" cards update to reflect the new table's data
- **Verify**: Values change after data loads

---

## 5. Data Table Display

### TEST 5.1 — Column headers render for selected table
- **Steps**: Select any table
- **Expected**: Table header row shows all column names with underscores replaced by spaces
- **Verify**: `keyword_text` displays as `keyword text`, each column has a sort icon

### TEST 5.2 — Data rows render correctly
- **Steps**: Select a table with data
- **Expected**: Rows appear with values for each column, 50 rows per page (pageSize)
- **Verify**: Row count matches min(50, filtered_rows)

### TEST 5.3 — Null/empty values display as dash
- **Steps**: Find a row with null or empty values
- **Expected**: Null, empty string, or undefined values display as `—` (em dash) in gray
- **Verify**: No "null", "undefined", or blank cells — all show styled dash

### TEST 5.4 — Numeric values are formatted with commas
- **Steps**: View a table with numeric columns (e.g., `impressions`, `clicks`)
- **Expected**: Numbers display with locale formatting (e.g., `1,234,567`)
- **Verify**: `toLocaleString()` formatting applied

### TEST 5.5 — Long text values are truncated at 50 characters
- **Steps**: View a table with long text fields (e.g., `transcript` in call_level_data)
- **Expected**: Text longer than 50 characters shows first 50 chars + `...`
- **Verify**: Truncated text ends with ellipsis, no horizontal overflow

### TEST 5.6 — Row hover highlight works
- **Steps**: Hover over any data row
- **Expected**: Row background changes to a cyan/blue gradient, left border turns cyan, text brightens
- **Verify**: Smooth transition, chevron icon appears/highlights on right

### TEST 5.7 — Alternating row colors
- **Steps**: View the data table
- **Expected**: Even rows have slightly different background than odd rows (zebra striping)
- **Verify**: Visual distinction between adjacent rows

### TEST 5.8 — Showing X-Y of Z rows indicator
- **Steps**: Select a table with > 50 rows
- **Expected**: Above the table, text reads "Showing 1-50 of {total} rows"
- **Verify**: Numbers formatted with commas, update on page change

### TEST 5.9 — All 10 tables render data without errors
- **Steps**: Click through each of the 10 tables one by one
- **Expected**: Each table loads and displays data without errors
- **Verify for each**:
  - `keyword_performance` — loads with `date`, `keyword_text`, `quality_score` columns
  - `call_level_data` — loads with `call_id`, `caller_phone`, `transcript` columns
  - `crm_enhancement` — loads with `lead_id`, `gclid`, `campaign_name` columns
  - `ad_group_performance` — loads with `ad_group_id`, `clicks`, `impressions` columns
  - `campaign_performance` — loads with `campaign_id`, `campaign_name`, `budget_amount` columns
  - `search_term_performance` — loads with `search_term`, `keyword_text`, `clicks` columns
  - `ad_group_performance` — loads with `ad_group_id`, `roas`, `clicks` columns
  - `ads_performance` — loads with `ad_id`, `ad_type`, `headline` columns
  - `conversion_actions` — loads with `conversion_action_id`, `all_conversions` columns
  - `google_ads_change_events` — loads with `resource_name`, `change_date_time` columns

---

## 6. Text Search

### TEST 6.1 — Search input is present and starts empty
- **Steps**: Load the page
- **Expected**: Search input with placeholder "Search table data..." is visible and empty
- **Verify**: Input is enabled when a table is selected

### TEST 6.2 — Search input is disabled when no table is selected
- **Steps**: (Edge case) If somehow no table is selected
- **Expected**: Search input is disabled/grayed out
- **Verify**: `disabled={!selectedTable}` attribute

### TEST 6.3 — Typing triggers debounced search after 500ms
- **Steps**: Type "recovery" in the search box
- **Expected**: After 500ms of no further typing, `GET /database/tables/{table}?search=recovery` fires
- **Verify**: No API call during typing, single call 500ms after last keystroke

### TEST 6.4 — Search resets pagination to page 1
- **Steps**: Navigate to page 3, then type a search query
- **Expected**: `currentPage` resets to 0 (page 1)
- **Verify**: Pagination shows page 1, offset=0 in API call

### TEST 6.5 — Search filters across all string columns
- **Steps**: Search for "Los Angeles" on `call_level_data` table
- **Expected**: Returns rows where ANY text/string column contains "Los Angeles" (case-insensitive)
- **Verify**: Results may match on `city`, `transcript`, `caller_name`, etc.

### TEST 6.6 — Search is case-insensitive
- **Steps**: Search for "EXACT" on `keyword_performance`
- **Expected**: Returns same results as searching "exact" or "Exact"
- **Verify**: Backend uses `ilike` for case-insensitive matching

### TEST 6.7 — Search with no results shows empty state
- **Steps**: Search for "zzzznonexistent999"
- **Expected**: Table shows empty state: "No data found" with "Try adjusting your search query"
- **Verify**: Empty state renders, "Clear all filters" button appears

### TEST 6.8 — Clearing search reloads unfiltered data
- **Steps**: Search for something, then clear the search input (backspace to empty)
- **Expected**: After 500ms debounce, data reloads without search filter
- **Verify**: Full dataset returns, filtered_rows equals total_rows (if no other filters active)

### TEST 6.9 — Search filter chip appears
- **Steps**: Type a search query
- **Expected**: An active filter chip appears below showing `Search: "query text"`
- **Verify**: Chip shows truncated search text (max 20 chars + `...`), has an X button to dismiss

### TEST 6.10 — Dismissing search chip clears search
- **Steps**: Click the X on the search filter chip
- **Expected**: Search input clears, data reloads without search filter
- **Verify**: `searchQuery` resets to `""`, chip disappears

---

## 7. Date Range Filtering

### TEST 7.1 — Date range dropdown defaults to "All Time"
- **Steps**: Load the page
- **Expected**: Date range selector shows "All Time"
- **Verify**: `dateRange` state is `"all"`

### TEST 7.2 — Date range dropdown is disabled when no table selected
- **Steps**: (Edge case) No table selected
- **Expected**: Dropdown is disabled
- **Verify**: `disabled={!selectedTable}` attribute

### TEST 7.3 — Selecting "Today" filters to today's data
- **Steps**: Select "Today" from the date range dropdown
- **Expected**: API call includes `?date_range=today`, data filters to today only
- **Verify**: All returned rows have dates matching today's date

### TEST 7.4 — Selecting "Last 7 Days" filters correctly
- **Steps**: Select "Last 7 Days"
- **Expected**: API call includes `?date_range=7days`, data shows last 7 days
- **Verify**: Row dates fall within last 7 days

### TEST 7.5 — Selecting "Last 30 Days" filters correctly
- **Steps**: Select "Last 30 Days"
- **Expected**: API call includes `?date_range=30days`
- **Verify**: Row dates fall within last 30 days

### TEST 7.6 — Selecting "Last 90 Days" filters correctly
- **Steps**: Select "Last 90 Days"
- **Expected**: API call includes `?date_range=90days`
- **Verify**: Row dates fall within last 90 days

### TEST 7.7 — Date filter resets pagination to page 1
- **Steps**: Navigate to page 3, change date range to "Last 7 Days"
- **Expected**: `currentPage` resets to 0
- **Verify**: Pagination shows page 1

### TEST 7.8 — Date filter chip appears when not "All Time"
- **Steps**: Select "Last 30 Days"
- **Expected**: Active filter chip appears with calendar icon and "Last 30 days" text
- **Verify**: Chip has X button to dismiss

### TEST 7.9 — Dismissing date chip resets to "All Time"
- **Steps**: Click X on the date filter chip
- **Expected**: Date range resets to `"all"`, custom dates clear, data reloads
- **Verify**: Dropdown shows "All Time", chip disappears

### TEST 7.10 — Date filtering works on tables with different date columns
- **Steps**: Apply "Last 30 Days" on `keyword_performance` (uses `date`), then on `call_level_data` (uses `call_datetime`), then on `google_ads_change_events` (uses `change_date_time`)
- **Expected**: Each table filters correctly using its configured date column from TABLE_METADATA
- **Verify**: No errors, results respect the date range for each table's specific date column

---

## 8. Custom Date Range

### TEST 8.1 — Selecting "Custom Range" shows date inputs
- **Steps**: Select "Custom Range" from the date range dropdown
- **Expected**: Two date input fields appear (Start Date and End Date) with a "to" label between them
- **Verify**: Inputs are `type="date"`, styled within a bordered container

### TEST 8.2 — Setting start date only filters from that date forward
- **Steps**: Select "Custom Range", set start date to `2025-09-01`, leave end date empty
- **Expected**: API call includes `?start_date=2025-09-01`, returns rows from Sep 1 onward
- **Verify**: All returned rows have dates >= 2025-09-01

### TEST 8.3 — Setting end date only filters up to that date
- **Steps**: Select "Custom Range", leave start date empty, set end date to `2025-10-01`
- **Expected**: API call includes `?end_date=2025-10-01`, returns rows up to Oct 1
- **Verify**: All returned rows have dates <= 2025-10-01

### TEST 8.4 — Setting both dates creates a bounded range
- **Steps**: Select "Custom Range", set start = `2025-09-01`, end = `2025-09-30`
- **Expected**: API call includes `?start_date=2025-09-01&end_date=2025-09-30`
- **Verify**: All rows fall within September 2025

### TEST 8.5 — Custom dates override preset date range
- **Steps**: Select "Last 7 Days", then switch to "Custom Range" and set dates
- **Expected**: API call sends `start_date` and `end_date` params, NOT `date_range`
- **Verify**: Frontend logic: `(customStartDate || customEndDate) ? undefined : dateRange`

### TEST 8.6 — Selecting a non-custom preset clears custom dates
- **Steps**: Set custom dates, then switch dropdown to "Last 30 Days"
- **Expected**: `customStartDate` and `customEndDate` reset to `""`, API uses `date_range=30days`
- **Verify**: Custom date inputs disappear, preset filter applied

### TEST 8.7 — Custom date inputs are disabled when no table selected
- **Steps**: (Edge case) No table selected, custom range selected
- **Expected**: Date inputs are disabled
- **Verify**: `disabled={!selectedTable}` attribute on inputs

### TEST 8.8 — Invalid date format returns 400 error
- **Steps**: (API test) Call `GET /database/tables/keyword_performance?start_date=invalid`
- **Expected**: Backend returns HTTP 400 with message "Invalid date format. Use YYYY-MM-DD format."
- **Verify**: Error message is descriptive

### TEST 8.9 — Custom date resets pagination
- **Steps**: Be on page 3, then set a custom start date
- **Expected**: `currentPage` resets to 0
- **Verify**: Pagination shows page 1

---

## 9. Column Sorting

### TEST 9.1 — Clicking a column header sorts descending first
- **Steps**: Click the "clicks" column header
- **Expected**: Data sorts by clicks descending, arrow-down icon appears on that column
- **Verify**: API call includes `?sort_by=clicks&sort_order=desc`, highest values at top

### TEST 9.2 — Clicking the same column again toggles to ascending
- **Steps**: Click "clicks" column header again (already sorted desc)
- **Expected**: Data sorts by clicks ascending, arrow-up icon appears
- **Verify**: API call includes `?sort_by=clicks&sort_order=asc`, lowest values at top

### TEST 9.3 — Clicking a different column switches sort target
- **Steps**: While sorted by "clicks", click "impressions" column
- **Expected**: Sort switches to "impressions" descending, arrow moves to new column
- **Verify**: API call: `?sort_by=impressions&sort_order=desc`

### TEST 9.4 — Sort icons display correctly
- **Steps**: Observe column headers
- **Expected**:
  - Unsorted columns: faded `ArrowUpDown` icon (opacity 30%)
  - Active sort ascending: `ArrowUp` icon
  - Active sort descending: `ArrowDown` icon
- **Verify**: Only one column at a time has an active sort icon

### TEST 9.5 — Sorting resets pagination to page 1
- **Steps**: Navigate to page 3, then click a column header to sort
- **Expected**: `currentPage` resets to 0
- **Verify**: Pagination shows page 1, API offset=0

### TEST 9.6 — Sorting handles null values (NULLS LAST)
- **Steps**: Sort by a column that contains null values (e.g., `quality_score`)
- **Expected**: Null values appear at the bottom regardless of sort direction
- **Verify**: Backend uses `.nullslast()` on sort, non-null values appear first

### TEST 9.7 — Invalid sort column returns 400
- **Steps**: (API test) Call `GET /database/tables/keyword_performance?sort_by=nonexistent_column`
- **Expected**: HTTP 400 with "Invalid sort column: nonexistent_column. Valid columns: ..."
- **Verify**: Error lists valid column names

### TEST 9.8 — Default sort is by primary key descending
- **Steps**: Load a table without clicking any sort
- **Expected**: Data is sorted by `id` (or `call_id` for call_level_data) descending
- **Verify**: Newest/highest ID rows appear first

### TEST 9.9 — Sort persists when switching pages
- **Steps**: Sort by "clicks" desc, then navigate to page 2
- **Expected**: Page 2 data is still sorted by clicks descending
- **Verify**: API call includes `sort_by=clicks&sort_order=desc&offset=50`

---

## 10. Pagination

### TEST 10.1 — Page size is 50 rows
- **Steps**: Load a table with > 50 rows
- **Expected**: Exactly 50 rows display in the data grid
- **Verify**: API call includes `limit=50`

### TEST 10.2 — Total pages calculated correctly
- **Steps**: Load a table with 27,339 rows
- **Expected**: Total pages = `Math.ceil(27339 / 50)` = 547
- **Verify**: Pagination footer shows "Page 1 of 547"

### TEST 10.3 — Next button advances to next page
- **Steps**: Click "Next" button
- **Expected**: Page advances from 1 to 2, data reloads with `offset=50`
- **Verify**: "Showing 51-100 of {total} rows", page 2 highlighted

### TEST 10.4 — Previous button goes back one page
- **Steps**: Navigate to page 3, click "Previous"
- **Expected**: Page goes back to 2, data reloads with `offset=50`
- **Verify**: "Showing 51-100 of {total} rows"

### TEST 10.5 — Previous button disabled on page 1
- **Steps**: Be on page 1
- **Expected**: "Previous" button is visually disabled (grayed out) and not clickable
- **Verify**: `disabled={currentPage === 0}`, cursor-not-allowed style

### TEST 10.6 — Next button disabled on last page
- **Steps**: Navigate to the last page
- **Expected**: "Next" button is visually disabled and not clickable
- **Verify**: `disabled={currentPage >= totalPages - 1}`

### TEST 10.7 — Page number buttons work
- **Steps**: Click page number "3" in the pagination
- **Expected**: Page jumps to 3, data reloads with `offset=100`
- **Verify**: Page 3 button highlighted, data updates

### TEST 10.8 — Maximum 5 page buttons shown at a time
- **Steps**: Load a table with many pages (e.g., 547 pages)
- **Expected**: Only 5 page number buttons displayed at any time
- **Verify**: Buttons use sliding window logic around current page

### TEST 10.9 — Page buttons show correct numbers at start
- **Steps**: Be on page 1 of a table with 547 pages
- **Expected**: Page buttons show 1, 2, 3, 4, 5
- **Verify**: First 5 pages visible

### TEST 10.10 — Page buttons show correct numbers in middle
- **Steps**: Navigate to page 100
- **Expected**: Page buttons show 98, 99, 100, 101, 102 (centered on current)
- **Verify**: Current page in center of button group

### TEST 10.11 — Page buttons show correct numbers at end
- **Steps**: Navigate to the last page (e.g., page 547)
- **Expected**: Page buttons show 543, 544, 545, 546, 547
- **Verify**: Last 5 pages visible

### TEST 10.12 — Last page shows remaining rows
- **Steps**: Navigate to last page of a table where total_rows is not evenly divisible by 50
- **Expected**: Shows fewer than 50 rows (the remainder), e.g., "Showing 27,301-27,339 of 27,339 rows"
- **Verify**: Row count matches expected remainder

### TEST 10.13 — Pagination hidden for single-page results
- **Steps**: Apply filters so that <= 50 rows remain
- **Expected**: Pagination bar (Previous/Next/page numbers) is not rendered
- **Verify**: `totalPages <= 1` hides pagination

### TEST 10.14 — Page buttons disabled during loading
- **Steps**: Click a page number and immediately observe button states
- **Expected**: All pagination buttons are disabled while `isLoading` is true
- **Verify**: `disabled={isLoading}` on all buttons

---

## 11. Row Detail Drawer

### TEST 11.1 — Clicking a row opens the detail drawer
- **Steps**: Click on any data row in the table
- **Expected**: A 420px-wide drawer slides in from the right with "Row Details" header
- **Verify**: Drawer is visible, shows all field/value pairs for the clicked row

### TEST 11.2 — Drawer shows all columns as field/value pairs
- **Steps**: Click a row, inspect the drawer
- **Expected**: Every column from the table appears as a labeled card with:
  - Label: column name (underscores replaced with spaces, uppercase)
  - Value: the cell value for that row
- **Verify**: Count of cards matches `tableData.columns.length`

### TEST 11.3 — Null values display as italic dash in drawer
- **Steps**: Click a row that has null/empty values
- **Expected**: Null fields show `—` in gray italic
- **Verify**: Styled differently from non-null values

### TEST 11.4 — Numeric values are formatted in drawer
- **Steps**: Click a row with numeric fields
- **Expected**: Numbers display with locale formatting (commas)
- **Verify**: `toLocaleString()` applied

### TEST 11.5 — Boolean values show Yes/No badges in drawer
- **Steps**: Click a row with boolean fields (e.g., `vob_verified` in crm_enhancement)
- **Expected**: `true` shows green "Yes" badge, `false` shows gray "No" badge
- **Verify**: Styled badges, not raw `true`/`false` text

### TEST 11.6 — Long text values display fully in drawer
- **Steps**: Click a row with long text (e.g., transcript)
- **Expected**: Full text displays in the drawer (no 50-char truncation), with word wrapping
- **Verify**: `break-words` class applied, full value visible

### TEST 11.7 — Close button (X) closes the drawer
- **Steps**: Open the drawer, click the X button in the drawer header
- **Expected**: Drawer closes, `selectedRow` set to null
- **Verify**: Drawer disappears, row in table is no longer highlighted

### TEST 11.8 — Clicking a different row updates the drawer
- **Steps**: With drawer open for row A, click row B in the table
- **Expected**: Drawer updates to show row B's data
- **Verify**: All field values update to row B's data

### TEST 11.9 — Selected row is visually highlighted in the table
- **Steps**: Click a row to open the drawer
- **Expected**: The clicked row has a cyan left border and slightly different background
- **Verify**: `bg-cyan-500/10 border-l-4 border-cyan-500` class applied

### TEST 11.10 — Switching tables closes the drawer
- **Steps**: Open the drawer for a row, then click a different table in the sidebar
- **Expected**: Drawer closes, `selectedRow` resets to null
- **Verify**: Drawer disappears when table changes

### TEST 11.11 — Drawer is scrollable for rows with many columns
- **Steps**: Click a row in `crm_enhancement` (which has many columns)
- **Expected**: Drawer content is scrollable via `overflow-y-auto`
- **Verify**: Can scroll through all fields, header stays sticky at top

---

## 12. CSV Export

### TEST 12.1 — Export button is present
- **Steps**: Load the page with a table selected
- **Expected**: "Export CSV" button with download icon is visible in the filter bar
- **Verify**: Button text says "Export CSV"

### TEST 12.2 — Export button disabled when no data
- **Steps**: Apply filters so zero rows are returned
- **Expected**: Export button is disabled (grayed out)
- **Verify**: `disabled={!tableData || tableData.data.length === 0}`

### TEST 12.3 — Clicking Export downloads a CSV file
- **Steps**: Select a table with data, click "Export CSV"
- **Expected**: Browser downloads a `.csv` file named `{table_name}_{timestamp}.csv`
- **Verify**: File appears in Downloads, filename format correct

### TEST 12.4 — Exported CSV includes all filtered rows (not just current page)
- **Steps**: Select a table with 27,339 rows (no filters), click Export
- **Expected**: Downloaded CSV contains all 27,339 rows + 1 header row
- **Verify**: Open CSV, count rows (should be total, not just 50)

### TEST 12.5 — Export respects active search filter
- **Steps**: Search for "recovery", then click Export
- **Expected**: CSV only contains rows matching "recovery" search
- **Verify**: API call to `/export` includes `?search=recovery`

### TEST 12.6 — Export respects active date filter
- **Steps**: Set "Last 30 Days" filter, then click Export
- **Expected**: CSV only contains rows from the last 30 days
- **Verify**: API call to `/export` includes `?date_range=30days`

### TEST 12.7 — Export respects custom date range
- **Steps**: Set custom date range, then click Export
- **Expected**: CSV contains only rows within the custom date range
- **Verify**: API call includes `?start_date=...&end_date=...`

### TEST 12.8 — Export respects sort order
- **Steps**: Sort by "clicks" descending, then click Export
- **Expected**: CSV rows are sorted by clicks descending
- **Verify**: API call includes `?sort_by=clicks&sort_order=desc`

### TEST 12.9 — Export handles special characters in CSV
- **Steps**: Export a table that contains commas and quotes in text fields
- **Expected**: CSV properly escapes these characters (values with commas wrapped in quotes, quotes doubled)
- **Verify**: Open CSV in a text editor, check escaping is correct

### TEST 12.10 — Export shows loading state
- **Steps**: Click Export on a large table
- **Expected**: Loading indicator shows while export is in progress
- **Verify**: `isLoading` is true during export, returns to false after download

### TEST 12.11 — Export uses server-side streaming
- **Steps**: Export a large table (27K+ rows), observe Network tab
- **Expected**: Response uses `StreamingResponse` with `Content-Type: text/csv`
- **Verify**: Response headers include `Content-Disposition: attachment; filename=...`

---

## 13. Active Filters Display & Clear

### TEST 13.1 — Active filter count badge shows correct number
- **Steps**: Apply a search query AND a date range filter
- **Expected**: Badge next to "Search & Filter" header shows "2 active"
- **Verify**: Count increments for: search query (+1), date range not "all" (+1), custom dates (+1)

### TEST 13.2 — No filter badge when no filters active
- **Steps**: Load page with default state (no search, date = "All Time")
- **Expected**: No badge shown next to "Search & Filter"
- **Verify**: `activeFiltersCount === 0`

### TEST 13.3 — Search chip shows with truncated query
- **Steps**: Search for "a very long search query that exceeds twenty characters"
- **Expected**: Chip shows `Search: "a very long search qu..."`
- **Verify**: Query truncated at 20 chars + ellipsis

### TEST 13.4 — Date range chips show correct labels
- **Steps**: Select each date range option
- **Expected**:
  - "Today" → chip: "Today"
  - "Last 7 Days" → chip: "Last 7 days"
  - "Last 30 Days" → chip: "Last 30 days"
  - "Last 90 Days" → chip: "Last 90 days"
  - "Custom Range" → chip: "Custom range"
- **Verify**: Labels match, calendar icon on chip

### TEST 13.5 — "Clear All" button clears everything
- **Steps**: Apply search + date range filter, then click "Clear All"
- **Expected**:
  - `searchQuery` → `""`
  - `dateRange` → `"all"`
  - `customStartDate` → `""`
  - `customEndDate` → `""`
  - `currentPage` → `0`
- **Verify**: All chips disappear, data reloads unfiltered, filter count badge disappears

### TEST 13.6 — Filter bar border appears when filters are active
- **Steps**: Apply any filter
- **Expected**: A separator line and the active filters section appears at the bottom of the filter panel
- **Verify**: `border-t border-navy-500/30` section visible

### TEST 13.7 — Individual filter chip X buttons work independently
- **Steps**: Have both search and date filter active, click X on search chip only
- **Expected**: Search clears but date filter remains active
- **Verify**: Only search chip removed, date chip still present, count decreases by 1

---

## 14. Error Handling

### TEST 14.1 — Error banner displays on API failure
- **Steps**: Simulate a network error (disconnect network, or backend down)
- **Expected**: Red error banner appears with "Error Loading Data" title and error message
- **Verify**: Error banner has AlertCircle icon, red styling

### TEST 14.2 — "Try Again" button retries the request
- **Steps**: Trigger an error, then click "Try Again" button in the error banner
- **Expected**: `loadTableData()` is called again, loading spinner shows
- **Verify**: API request fires again, error clears if successful

### TEST 14.3 — Error clears on successful retry
- **Steps**: Get an error, restore network, click "Try Again"
- **Expected**: Error banner disappears, data loads normally
- **Verify**: `error` state set to null on success

### TEST 14.4 — 404 error for invalid table name
- **Steps**: (API test) Call `GET /database/tables/nonexistent_table`
- **Expected**: HTTP 404 with "Table 'nonexistent_table' not found"
- **Verify**: Clean error message

### TEST 14.5 — 404 error for invalid row ID
- **Steps**: (API test) Call `GET /database/tables/keyword_performance/row/999999999`
- **Expected**: HTTP 404 with "Row 999999999 not found"
- **Verify**: Clean error message

### TEST 14.6 — Error on table list load shows in sidebar
- **Steps**: If `GET /database/tables` fails
- **Expected**: Sidebar shows error message in red text
- **Verify**: `error && tables.length === 0` condition triggers error display in sidebar

### TEST 14.7 — 503 on database health check failure
- **Steps**: (API test) Call `GET /database/health` when database is unreachable
- **Expected**: HTTP 503 with "Database connection failed"
- **Verify**: Status code 503, descriptive message

---

## 15. Loading States

### TEST 15.1 — Loading spinner shows while tables load
- **Steps**: Navigate to `/database`, observe initial load
- **Expected**: "Loading tables..." text appears in sidebar while API call is in progress
- **Verify**: `isLoading && tables.length === 0` renders loading text

### TEST 15.2 — Loading spinner shows while table data loads
- **Steps**: Click a table in the sidebar
- **Expected**: Animated spinner with "Loading data..." and "Please wait while we fetch your data" text
- **Verify**: Double-ring spinner animation, centered in content area

### TEST 15.3 — Loading state replaces data table (not overlay)
- **Steps**: Switch between tables
- **Expected**: Loading spinner replaces the data grid (not shown on top of it)
- **Verify**: `{isLoading && (...)}` renders instead of the table, not alongside it

### TEST 15.4 — Loading clears after data arrives
- **Steps**: Wait for table data to load
- **Expected**: Spinner disappears, data table renders
- **Verify**: `isLoading` set to false in `finally` block

### TEST 15.5 — Pagination buttons disabled during loading
- **Steps**: Click "Next" and observe button states during load
- **Expected**: All pagination buttons show disabled state while loading
- **Verify**: `disabled={isLoading}` on Previous, Next, and page number buttons

---

## 16. Empty States

### TEST 16.1 — Empty state shows when table has no data
- **Steps**: Select a table that is empty (or apply filters that return 0 rows)
- **Expected**: Centered empty state with database icon, "No data found", and "This table is empty" subtitle
- **Verify**: `tableData.data.length === 0` triggers empty state

### TEST 16.2 — Empty state with search shows search-specific message
- **Steps**: Search for something that returns no results
- **Expected**: Subtitle says "Try adjusting your search query" instead of "This table is empty"
- **Verify**: `searchQuery ? 'Try adjusting...' : 'This table is empty'`

### TEST 16.3 — "Clear all filters" button in empty state
- **Steps**: Apply filters that return 0 results
- **Expected**: A "Clear all filters" button appears in the empty state
- **Verify**: `activeFiltersCount > 0` shows the button, clicking it calls `clearAllFilters()`

### TEST 16.4 — Clearing filters from empty state loads data
- **Steps**: In the empty state, click "Clear all filters"
- **Expected**: Filters clear, data reloads, table populates with results
- **Verify**: Data grid replaces empty state

---

## 17. Backend API Endpoint Tests

### GET /database/tables

#### TEST 17.1 — Returns all 10 tables with correct schema
- **Request**: `GET /database/tables` with valid Bearer token
- **Expected**: JSON array of 10 objects, each with `name`, `display_name`, `row_count`, `description`
- **Verify**:
  ```json
  [
    {"name": "keyword_performance", "display_name": "Keyword Performance", "row_count": <number>, "description": "Keyword-level performance..."},
    ...
  ]
  ```

#### TEST 17.2 — Row counts are cached for 5 minutes
- **Request**: Call `GET /database/tables` twice within 5 minutes
- **Expected**: Second call returns faster (uses cache), same row counts
- **Verify**: Check logs for "Using cached row count" on second call

#### TEST 17.3 — Row counts use pg_class approximate counts
- **Request**: Call `GET /database/tables`
- **Expected**: Backend queries `pg_class.reltuples` for performance
- **Verify**: Check logs for "Using approximate count"

#### TEST 17.4 — Returns 401 without authentication
- **Request**: `GET /database/tables` without Authorization header
- **Expected**: HTTP 401 Unauthorized
- **Verify**: Error response, no data returned

### GET /database/tables/{table_name}

#### TEST 17.5 — Returns paginated data with correct structure
- **Request**: `GET /database/tables/keyword_performance?limit=10&offset=0`
- **Expected**:
  ```json
  {
    "table_name": "keyword_performance",
    "total_rows": <number>,
    "filtered_rows": <number>,
    "data": [<array of row objects>],
    "columns": [<array of column name strings>]
  }
  ```
- **Verify**: `data.length <= 10`, all columns present in each row

#### TEST 17.6 — Limit parameter is capped at 1000
- **Request**: `GET /database/tables/keyword_performance?limit=5000`
- **Expected**: HTTP 422 validation error (limit must be <= 1000)
- **Verify**: FastAPI validation rejects `limit > 1000`

#### TEST 17.7 — Offset parameter must be >= 0
- **Request**: `GET /database/tables/keyword_performance?offset=-1`
- **Expected**: HTTP 422 validation error
- **Verify**: FastAPI validation rejects negative offset

#### TEST 17.8 — Search filters on string/text columns only
- **Request**: `GET /database/tables/keyword_performance?search=exact`
- **Expected**: Results include only rows where at least one string column contains "exact"
- **Verify**: Numeric/date columns not searched, case-insensitive match

#### TEST 17.9 — Column filter with eq operator
- **Request**: `GET /database/tables/keyword_performance?match_type__eq=EXACT`
- **Expected**: All returned rows have `match_type == "EXACT"`
- **Verify**: No rows with other match types

#### TEST 17.10 — Column filter with gte operator
- **Request**: `GET /database/tables/keyword_performance?quality_score__gte=7`
- **Expected**: All returned rows have `quality_score >= 7`
- **Verify**: No rows with quality_score < 7

#### TEST 17.11 — Column filter with in operator
- **Request**: `GET /database/tables/keyword_performance?match_type__in=EXACT,PHRASE`
- **Expected**: All returned rows have match_type of either "EXACT" or "PHRASE"
- **Verify**: No other match types in results

#### TEST 17.12 — Column filter with like operator
- **Request**: `GET /database/tables/keyword_performance?keyword_text__like=recovery`
- **Expected**: All returned rows have keyword_text containing "recovery" (case-insensitive)
- **Verify**: Pattern matching with `ilike`

#### TEST 17.13 — Column filter with boolean eq
- **Request**: `GET /database/tables/crm_enhancement?vob_verified__eq=true`
- **Expected**: All returned rows have `vob_verified == true`
- **Verify**: Boolean conversion handles "true", "1", "yes"

#### TEST 17.14 — Invalid column filter is silently ignored
- **Request**: `GET /database/tables/keyword_performance?nonexistent_column__eq=value`
- **Expected**: No error, filter is skipped, full results returned
- **Verify**: Warning logged but no HTTP error

#### TEST 17.15 — DateTime values serialized as ISO strings
- **Request**: `GET /database/tables/keyword_performance?limit=1`
- **Expected**: Date/datetime values in response are ISO format strings (e.g., `"2025-09-15"` or `"2025-09-15T14:30:00"`)
- **Verify**: No raw datetime objects, parseable ISO strings

#### TEST 17.16 — Null values converted to empty string
- **Request**: Get a row that has null values
- **Expected**: Null values appear as `""` in the JSON response
- **Verify**: No `null` values in the data array

#### TEST 17.17 — total_rows vs filtered_rows distinction
- **Request**: `GET /database/tables/keyword_performance?search=recovery`
- **Expected**: `total_rows` = count with date filter only, `filtered_rows` = count after search + column filters applied
- **Verify**: `filtered_rows <= total_rows`

### GET /database/tables/{table_name}/row/{row_id}

#### TEST 17.18 — Returns complete row data
- **Request**: `GET /database/tables/keyword_performance/row/1`
- **Expected**: JSON object with all columns and their values for row ID 1
- **Verify**: All columns present, values match database

#### TEST 17.19 — Works with call_level_data (uses call_id instead of id)
- **Request**: `GET /database/tables/call_level_data/row/{valid_call_id}`
- **Expected**: Returns the row matching `call_id = {valid_call_id}`
- **Verify**: Correct row returned, no "primary key" error

#### TEST 17.20 — 404 for non-existent row
- **Request**: `GET /database/tables/keyword_performance/row/0`
- **Expected**: HTTP 404 "Row 0 not found"
- **Verify**: Clean 404 response

### GET /database/tables/{table_name}/schema

#### TEST 17.21 — Returns column schema array
- **Request**: `GET /database/tables/keyword_performance/schema`
- **Expected**: Array of ColumnSchema objects with `name`, `type`, `nullable`, `primary_key`, `default`, `description`
- **Verify**: Schema matches actual table structure

#### TEST 17.22 — Primary key column identified
- **Request**: `GET /database/tables/keyword_performance/schema`
- **Expected**: At least one column has `primary_key: true`
- **Verify**: `id` column marked as primary key

#### TEST 17.23 — Column types are correct
- **Request**: `GET /database/tables/keyword_performance/schema`
- **Expected**: Types match SQLAlchemy model (e.g., `INTEGER`, `VARCHAR`, `DATETIME`, `FLOAT`, `BOOLEAN`)
- **Verify**: Types are stringified SQL types

### GET /database/tables/{table_name}/export

#### TEST 17.24 — Returns streaming CSV response
- **Request**: `GET /database/tables/keyword_performance/export`
- **Expected**: Response with `Content-Type: text/csv`, `Content-Disposition: attachment; filename=keyword_performance_{timestamp}.csv`
- **Verify**: Valid CSV content, header row + data rows

#### TEST 17.25 — CSV has all columns as header
- **Request**: Export any table
- **Expected**: First line of CSV contains all column names comma-separated
- **Verify**: Header matches `tableData.columns`

#### TEST 17.26 — Export supports all filter parameters
- **Request**: `GET /database/tables/keyword_performance/export?search=recovery&date_range=30days&sort_by=clicks&sort_order=desc`
- **Expected**: CSV contains only matching rows, sorted correctly
- **Verify**: Filtered and sorted, same logic as `get_table_data`

#### TEST 17.27 — Export handles large datasets via batched streaming
- **Request**: Export a table with 27K+ rows
- **Expected**: Full CSV generated without timeout or memory issues, streamed in 1000-row batches
- **Verify**: Complete file, no truncation

### GET /database/health

#### TEST 17.28 — Returns healthy when DB connected
- **Request**: `GET /database/health`
- **Expected**: `{"status": "healthy", "database": "connected"}`
- **Verify**: HTTP 200

#### TEST 17.29 — Returns 503 when DB unreachable
- **Request**: `GET /database/health` (with DB connection down)
- **Expected**: HTTP 503 "Database connection failed"
- **Verify**: Proper error status and message

#### TEST 17.30 — Health endpoint does not require authentication
- **Request**: `GET /database/health` without Bearer token
- **Expected**: HTTP 200 (no auth required on health endpoint)
- **Verify**: No `get_current_user` dependency on this route

---

## 18. Navigation & Header

### TEST 18.1 — Logo click navigates to /home
- **Steps**: Click the ClearPath logo in the header
- **Expected**: User navigates to `/home` (Command Center)
- **Verify**: `onClick={() => navigate('/home')}`, URL changes

### TEST 18.2 — Header shows "Database Explorer" title
- **Steps**: Load the page
- **Expected**: Header displays "Database Explorer" in gradient text
- **Verify**: Title is visible and styled

### TEST 18.3 — Header subtitle shows row count for selected table
- **Steps**: Select a table
- **Expected**: Subtitle reads "AWS RDS PostgreSQL • {N} rows"
- **Verify**: Row count updates when table changes

### TEST 18.4 — Header subtitle shows "Select a table" when none selected
- **Steps**: (Edge case) No table selected
- **Expected**: Subtitle reads "AWS RDS PostgreSQL • Select a table"
- **Verify**: Fallback text shown

### TEST 18.5 — ProfileButton is present and functional
- **Steps**: Look at the top-right of the header
- **Expected**: ProfileButton component renders (user avatar/menu)
- **Verify**: ProfileButton visible, clickable

### TEST 18.6 — Page accessible from Home Command Center
- **Steps**: From `/home`, click the "Database" card under "Analytics & Data"
- **Expected**: Navigates to `/database`
- **Verify**: Card has path `/database`, correct icon and gradient

### TEST 18.7 — Database card requires admin access
- **Steps**: Check the Home.tsx app configuration
- **Expected**: Database card has `requiresAdmin: true`
- **Verify**: Non-admin users should not see this card (if access control enforced)

---

## Test Summary

| Category | Test Count |
|----------|-----------|
| Authentication & Authorization | 4 |
| Page Load & Initial State | 4 |
| Table Sidebar | 6 |
| KPI Cards | 6 |
| Data Table Display | 9 |
| Text Search | 10 |
| Date Range Filtering | 10 |
| Custom Date Range | 9 |
| Column Sorting | 9 |
| Pagination | 14 |
| Row Detail Drawer | 11 |
| CSV Export | 11 |
| Active Filters Display & Clear | 7 |
| Error Handling | 7 |
| Loading States | 5 |
| Empty States | 4 |
| Backend API Endpoints | 30 |
| Navigation & Header | 7 |
| **TOTAL** | **163** |
