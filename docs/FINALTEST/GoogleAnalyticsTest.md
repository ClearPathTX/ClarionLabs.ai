# Google Analytics (Campaign Dashboard) — Complete Test Plan

> **App**: Google Analytics (`/dashboard` for admins, `/client-dashboard` for clients)
> **Frontend**: `Front_End_UI/clearpath-ui/src/pages/Dashboard.tsx` (admin), `ClientDashboard.tsx` (client)
> **Backend**: `app/routes/analytics_api.py`
> **API Service**: `Front_End_UI/clearpath-ui/src/services/analyticsApi.ts`
> **Date**: 2026-02-11

---

## Table of Contents

1. [Authentication & Authorization](#1-authentication--authorization)
2. [Role-Based Routing](#2-role-based-routing)
3. [Page Load & Initial State](#3-page-load--initial-state)
4. [KPI Cards — Data & Display](#4-kpi-cards--data--display)
5. [KPI Cards — Delta Calculations](#5-kpi-cards--delta-calculations)
6. [KPI Cards — Sparkline Trends](#6-kpi-cards--sparkline-trends)
7. [Date Range Selector — Presets](#7-date-range-selector--presets)
8. [Date Range Selector — Custom Range](#8-date-range-selector--custom-range)
9. [Campaign Performance Table — Display](#9-campaign-performance-table--display)
10. [Campaign Performance Table — Sorting](#10-campaign-performance-table--sorting)
11. [Campaign Row Click → Detail Navigation](#11-campaign-row-click--detail-navigation)
12. [CSV Export](#12-csv-export)
13. [Campaign Count Badge](#13-campaign-count-badge)
14. [Error Handling](#14-error-handling)
15. [Loading States](#15-loading-states)
16. [Empty States](#16-empty-states)
17. [Backend API — GET /analytics/facilities](#17-backend-api--get-analyticsfacilities)
18. [Backend API — GET /analytics/kpis](#18-backend-api--get-analyticskpis)
19. [Backend API — GET /analytics/campaigns](#19-backend-api--get-analyticscampaigns)
20. [Backend API — GET /analytics/timeseries](#20-backend-api--get-analyticstimeseries)
21. [Backend API — GET /analytics/campaigns/{id}/details](#21-backend-api--get-analyticscampaignsiddetails)
22. [Campaign Detail — Campaign Info](#22-campaign-detail--campaign-info)
23. [Campaign Detail — KPIs](#23-campaign-detail--kpis)
24. [Campaign Detail — Keyword Analysis](#24-campaign-detail--keyword-analysis)
25. [Campaign Detail — Ad Group Analysis](#25-campaign-detail--ad-group-analysis)
26. [Campaign Detail — Call Analysis](#26-campaign-detail--call-analysis)
27. [Campaign Detail — Lead Funnel](#27-campaign-detail--lead-funnel)
28. [Campaign Detail — Time Series](#28-campaign-detail--time-series)
29. [Campaign Detail — AI Recommendations](#29-campaign-detail--ai-recommendations)
30. [Caching Behavior](#30-caching-behavior)
31. [Multi-Tenant Data Isolation](#31-multi-tenant-data-isolation)
32. [Client Dashboard Differences](#32-client-dashboard-differences)
33. [Data Accuracy Validation](#33-data-accuracy-validation)
34. [Navigation & Header](#34-navigation--header)
35. [Performance & Reliability](#35-performance--reliability)

---

## 1. Authentication & Authorization

| # | Test | Steps | Expected Result | Pass? |
|---|------|-------|-----------------|-------|
| 1.1 | Unauthenticated user cannot access `/dashboard` | Navigate to `/dashboard` without JWT token in localStorage | Redirected to `/login`, page never renders | |
| 1.2 | Valid JWT grants access | Log in with valid admin credentials, navigate to `/dashboard` | Dashboard loads, KPIs and campaigns populate | |
| 1.3 | Expired JWT triggers redirect | Set expired JWT in localStorage, navigate to `/dashboard` | API returns 401, user redirected to `/login` | |
| 1.4 | API calls include Bearer token | Open Network tab, load `/dashboard` | Every request to `/analytics/*` includes `Authorization: Bearer <token>` | |
| 1.5 | API key fallback works | Send request with valid API key instead of JWT | Returns 200 with full data (no campaign filtering) | |
| 1.6 | Invalid credentials return 401 | Send request with invalid token AND invalid API key | Returns `401 Unauthorized` with `WWW-Authenticate: Bearer` header | |
| 1.7 | Mock tokens fall back to API key | Set a token starting with `mock-` in localStorage | Frontend uses `Bearer <API_KEY>` instead of mock token | |

---

## 2. Role-Based Routing

| # | Test | Steps | Expected Result | Pass? |
|---|------|-------|-----------------|-------|
| 2.1 | Admin users see admin Dashboard | Log in as `admin`, navigate to `/dashboard` | Admin Dashboard renders (title: "Google Analytics") | |
| 2.2 | Client users are redirected to `/client-dashboard` | Log in as `client`, navigate to `/dashboard` | Automatically redirected to `/client-dashboard` via `useEffect` | |
| 2.3 | Client redirect uses `replace: true` | Check navigation history after redirect | Back button does NOT return to `/dashboard` (history replaced) | |
| 2.4 | Client user sees org-scoped data only | Log in as client belonging to Org A, load `/client-dashboard` | Only campaigns with `organization_id` matching Org A are returned (multi-tenant isolation via `TenantContext`) | |
| 2.5 | Client in org with no campaigns sees empty | Log in as client whose org has zero campaigns in `campaign_performance` | Returns empty campaign list, KPIs show zeros | |
| 2.6 | Admin sees all campaigns for their org | Log in as admin, load dashboard | All campaigns for the admin's org returned (scoped by `organization_id`) | |
| 2.7 | All analytics endpoints require JWT (no API key-only auth) | Send request with API key only (no JWT) | Returns `401 Unauthorized` — `get_tenant_context` requires a valid JWT to resolve organization membership | |

---

## 3. Page Load & Initial State

| # | Test | Steps | Expected Result | Pass? |
|---|------|-------|-----------------|-------|
| 3.1 | Default date range is 30 days | Navigate to `/dashboard` fresh | Date selector shows "Last 30 days", `dateRange` state = `30` | |
| 3.2 | KPIs and campaigns load in parallel | Open Network tab, load page | `GET /analytics/kpis?days=30` and `GET /analytics/campaigns?days=30` fire simultaneously via `Promise.all` | |
| 3.3 | All default state values correct | Inspect component state on load | `kpis: null`, `campaigns: []`, `isLoading: false→true→false`, `error: null`, `sortColumn: null`, `sortDirection: 'desc'`, `isCustomDateRange: false` | |
| 3.4 | Data loads on mount | Navigate to `/dashboard` | `loadDashboardData()` called by `useEffect` on first render | |
| 3.5 | No custom date inputs visible initially | Load page | Custom date Month/Day/Year selectors are NOT visible (only preset dropdown) | |

---

## 4. KPI Cards — Data & Display

| # | Test | Steps | Expected Result | Pass? |
|---|------|-------|-----------------|-------|
| 4.1 | All 6 KPI cards render | Load dashboard with data | Cards visible: Leads, VOB, Admissions, Click→Lead %, Cost/Conv, ROAS | |
| 4.2 | Leads card shows formatted number | KPIs loaded | `formatNumber(data.value)` applied (e.g., `1,234`) | |
| 4.3 | VOB card shows formatted number | KPIs loaded | `formatNumber(data.value)` applied | |
| 4.4 | Admissions card shows formatted number | KPIs loaded | `formatNumber(data.value)` applied | |
| 4.5 | Click→Lead % shows percentage | KPIs loaded | Format: `X.XX%` (e.g., `2.35%`) via `v.toFixed(2) + '%'` | |
| 4.6 | Cost/Conv shows currency | KPIs loaded | `formatCurrency(data.value)` applied (e.g., `$45.23`) | |
| 4.7 | ROAS shows 2 decimal places | KPIs loaded | Format: `X.XX` (e.g., `3.45`) via `v.toFixed(2)` | |
| 4.8 | KPI cards hidden when kpis is null | Before data loads | No KPI cards rendered; only loading spinner visible | |
| 4.9 | Cards fade to 50% opacity during reload | Change date range while data exists | Cards become `opacity-50` while loading, return to `opacity-100` when done | |
| 4.10 | KPI grid is responsive | Resize browser from desktop → mobile | Grid changes: 6 cols (xl) → 3 cols (lg) → 2 cols (md) → 1 col (mobile) | |

---

## 5. KPI Cards — Delta Calculations

| # | Test | Steps | Expected Result | Pass? |
|---|------|-------|-----------------|-------|
| 5.1 | Positive delta shows green TrendingUp | KPI with `delta > 0` | Green `TrendingUp` icon + green percentage text | |
| 5.2 | Negative delta shows red TrendingDown | KPI with `delta < 0` | Red `TrendingDown` icon + red percentage text | |
| 5.3 | Zero delta shows no icon | KPI with `delta == 0` | No trend icon, gray text showing `0.0%` | |
| 5.4 | Delta is percentage of period-over-period change | Compare with backend calculation | Delta = `(current - previous) / previous` displayed as `abs(delta * 100).toFixed(1)%` | |
| 5.5 | Leads delta calculated correctly | Query DB: count leads in current 30d vs previous 30d | Delta = `(current_leads - prev_leads) / prev_leads` matches displayed value | |
| 5.6 | VOB delta uses vob_verified=true filter | Query DB: count CRMEnhancement where vob_verified=true | Delta matches frontend display | |
| 5.7 | Admissions delta uses admitted=true filter | Query DB: count CRMEnhancement where admitted=true | Delta matches frontend display | |
| 5.8 | Cost/Conv delta uses average from AdGroupPerformance | Query DB: avg(cost_per_conversion) for both periods | Delta matches frontend display | |
| 5.9 | ROAS delta uses average from AdGroupPerformance | Query DB: avg(roas) for both periods | Delta matches frontend display | |
| 5.10 | Click→Lead % delta calculated correctly | Backend: `(leads/clicks)*100` for each period, then `(current - prev) / prev` | Matches displayed delta | |
| 5.11 | Previous period with 0 data returns delta=0 | Select date range where previous period has no data | Delta = `0` (not division by zero error), shows gray `0.0%` | |

---

## 6. KPI Cards — Sparkline Trends

| # | Test | Steps | Expected Result | Pass? |
|---|------|-------|-----------------|-------|
| 6.1 | Each KPI card has a sparkline chart | Load dashboard with data | Each of the 6 cards contains a small line chart below the delta | |
| 6.2 | Sparkline shows last 7 data points | Inspect `data.trend` array | Array length = `min(days, 7)`, chart renders 7 points max | |
| 6.3 | Sparkline color is cyan (#06b6d4) | Inspect chart Line element | `stroke="#06b6d4"`, `strokeWidth={2}`, `dot={false}` | |
| 6.4 | Sparkline uses ResponsiveContainer | Resize card | Chart resizes proportionally within the card, `width="100%" height="100%"` | |
| 6.5 | Sparkline height is 32px (h-8) | Inspect sparkline container | Container div has `h-8` class (32px) | |
| 6.6 | Leads trend sourced from daily CRM counts | Query DB: count leads per day for last 7 days | Trend array matches daily counts | |
| 6.7 | Cost/Conv trend sourced from daily AdGroupPerformance averages | Query DB: avg(cost_per_conversion) per day | Trend array matches daily averages | |
| 6.8 | Click→Lead % trend calculated per day | Backend: daily `(leads / clicks) * 100` | Trend array matches daily rates | |
| 6.9 | Trend with all zeros renders flat line | Period with no data | Flat line at y=0, no errors or empty chart | |
| 6.10 | Trend for 3-day range shows only 3 points | Set `days=3` (if 7-day preset unavailable, use custom) | `trend.length = 3`, sparkline renders 3 points | |

---

## 7. Date Range Selector — Presets

| # | Test | Steps | Expected Result | Pass? |
|---|------|-------|-----------------|-------|
| 7.1 | Dropdown shows all 6 options | Click date range selector | Options: "Last 7 days", "Last 30 days", "Last 90 days", "Last 365 days", "All time", "Custom range" | |
| 7.2 | Selecting "Last 7 days" sets dateRange=7 | Click "Last 7 days" | API calls fire with `?days=7`, data updates | |
| 7.3 | Selecting "Last 30 days" sets dateRange=30 | Click "Last 30 days" | API calls fire with `?days=30` | |
| 7.4 | Selecting "Last 90 days" sets dateRange=90 | Click "Last 90 days" | API calls fire with `?days=90` | |
| 7.5 | Selecting "Last 365 days" sets dateRange=365 | Click "Last 365 days" | API calls fire with `?days=365` | |
| 7.6 | Selecting "All time" sets dateRange=9999 | Click "All time" | API calls fire with `?days=9999`, backend treats `>3650` as no date filter | |
| 7.7 | Date change triggers data reload | Switch from 30 to 7 days | `loadDashboardData()` fires via `useEffect` dependency on `dateRange` | |
| 7.8 | Dropdown disabled during loading | While API call is in progress | Select component has `disabled={isLoading}` | |
| 7.9 | Switching from custom to preset clears custom state | Select "Custom range", set dates, then switch to "Last 30 days" | `isCustomDateRange` set to `false`, custom inputs disappear | |
| 7.10 | "All time" bypasses date filter in backend | Send `days=9999` to `/analytics/campaigns` | Backend skips date filter entirely: `if days > 3650: start_date = None` | |

---

## 8. Date Range Selector — Custom Range

| # | Test | Steps | Expected Result | Pass? |
|---|------|-------|-----------------|-------|
| 8.1 | Selecting "Custom range" shows date pickers | Click "Custom range" in dropdown | Start Date and End Date selectors appear (Month/Day/Year dropdowns each) | |
| 8.2 | Default custom range spans 2020-01-01 to today | Select "Custom range" | Start date defaults to `2020-01-01`, end date defaults to today's date | |
| 8.3 | Start date has Month/Day/Year dropdowns | Inspect custom start date UI | 3 separate Select components: Month (Jan-Dec), Day (1-31), Year (2020-2025) | |
| 8.4 | End date has Month/Day/Year dropdowns | Inspect custom end date UI | 3 separate Select components: Month (Jan-Dec), Day (1-31), Year (2020-2025) | |
| 8.5 | Year options range from 2020 to 2025 | Open Year dropdown | Shows 6 years: 2025, 2024, 2023, 2022, 2021, 2020 | |
| 8.6 | Day options range from 1 to 31 | Open Day dropdown | Shows days 01 through 31 (zero-padded) | |
| 8.7 | Month selection updates start date | Change start month from January to March | `customStartDate` updates to `YYYY-03-DD` | |
| 8.8 | Day selection updates start date | Change start day to 15 | `customStartDate` updates to `YYYY-MM-15` | |
| 8.9 | Year selection updates start date | Change start year to 2024 | `customStartDate` updates to `2024-MM-DD` | |
| 8.10 | "Apply" button triggers data reload | Set custom dates and click "Apply" | `loadDashboardData()` fires with `start_date` and `end_date` params | |
| 8.11 | Apply button disabled when loading | While API call is in progress | Button has `disabled={isLoading}`, shows 50% opacity | |
| 8.12 | Apply button disabled without both dates | Clear start or end date | Button has `disabled={!customStartDate \|\| !customEndDate}` | |
| 8.13 | Custom range sends start_date/end_date to API | Open Network tab, apply custom range | API calls include `?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD` (no `days` param) | |
| 8.14 | Auto-load on custom range selection | Select "Custom range" (auto-sets defaults) | After 100ms timeout, `loadDashboardData()` fires with default custom dates | |
| 8.15 | Arrow separator visible between dates | Custom range active | Cyan arrow (`→`) in a styled box visible between Start and End date groups | |
| 8.16 | Custom date selectors disabled during loading | While API is loading | All 6 dropdowns (3 start + 3 end) have `disabled={isLoading}` | |
| 8.17 | Invalid date (e.g., Feb 31) handled gracefully | Set start to Feb 31 (invalid date) | No crash; API may return empty data or backend handles gracefully | |

---

## 9. Campaign Performance Table — Display

| # | Test | Steps | Expected Result | Pass? |
|---|------|-------|-----------------|-------|
| 9.1 | Table renders with 8 columns | Load dashboard with campaigns | Headers: Campaign Name, Status, Impressions, Clicks, CTR, Cost, Conversions, ROAS | |
| 9.2 | Each campaign row displays all metrics | Inspect any row | All 8 cells populated with formatted values | |
| 9.3 | Campaign name shown with numbered badge | First campaign row | Shows `1` in a cyan badge + campaign name in white text | |
| 9.4 | Row numbering uses sorted index | Sort by clicks desc | Numbers 1, 2, 3... reflect visual position (index + 1), not original order | |
| 9.5 | Active status shows green badge | Campaign with status "Active" | Green badge: `bg-green-500/20 text-green-400 border-green-500/30` | |
| 9.6 | Inactive status shows gray badge | Campaign with non-"Active" status | Gray badge: `bg-gray-500/20 text-gray-400 border-gray-500/30` | |
| 9.7 | Impressions formatted with `formatNumber` | Large impression count | Shows locale-formatted number (e.g., `1,234,567`) | |
| 9.8 | Clicks formatted with `formatNumber` | Click count | Shows locale-formatted number | |
| 9.9 | CTR formatted with `formatPercent` | CTR value | Shows percentage (e.g., `3.45%`) | |
| 9.10 | Cost formatted with `formatCurrency` | Cost value | Shows dollar format (e.g., `$1,234.56`) | |
| 9.11 | Conversions formatted with `formatNumber` | Conversions value | Shows formatted number | |
| 9.12 | ROAS shown in cyan pill badge with 2 decimals | ROAS value | Cyan rounded badge showing `X.XX` (e.g., `3.45`) | |
| 9.13 | Row hover highlights entire row | Hover over any campaign row | Row gets `hover:bg-cyan-500/5` background, text colors brighten | |
| 9.14 | Campaign name turns cyan on hover | Hover over row | Name text changes: `group-hover:text-cyan-400` | |
| 9.15 | Table header has gradient background | Inspect thead | `bg-gradient-to-r from-cyan-500/10 to-blue-500/10` with bottom border | |
| 9.16 | Table section title is "Campaign Performance" | Load dashboard | Section header reads "Campaign Performance" in gradient text | |
| 9.17 | Subtitle says "Click any campaign to view detailed analytics" | Below title | Gray subtitle text present | |
| 9.18 | Table has horizontal scroll on overflow | Narrow viewport with many columns | `overflow-x-auto` container allows horizontal scrolling | |
| 9.19 | Cost correctly converted from micros | Compare displayed cost to DB `cost_micros` | Displayed cost = `cost_micros / 1,000,000` | |
| 9.20 | CTR calculated from totals not averaged | Compare with DB: `SUM(clicks)/SUM(impressions)` | CTR is `total_clicks / total_impressions` (not AVG of daily CTRs) | |

---

## 10. Campaign Performance Table — Sorting

| # | Test | Steps | Expected Result | Pass? |
|---|------|-------|-----------------|-------|
| 10.1 | Default sort is none (original order) | Load page | No sort arrow visible, `sortColumn: null` | |
| 10.2 | Clicking column header sorts descending first | Click "Clicks" header | Data sorted by clicks DESC, `ArrowDown` icon appears on Clicks column | |
| 10.3 | Clicking same column toggles to ascending | Click "Clicks" again | Data sorted by clicks ASC, `ArrowUp` icon appears | |
| 10.4 | Clicking different column resets to descending | While sorted by Clicks, click "Cost" | Sort switches to Cost DESC, arrow moves to Cost column | |
| 10.5 | Sort arrow only shown on active column | Sort by Impressions | ArrowDown on Impressions only; no arrows on other columns | |
| 10.6 | Campaign Name sortable (left-aligned) | Click "Campaign Name" | Sorts alphabetically; header is `align="left"` | |
| 10.7 | Status column NOT sortable | Click "Status" header | Nothing happens — Status uses plain `<th>`, not `SortableHeader` | |
| 10.8 | All metric columns are sortable | Click each: Impressions, Clicks, CTR, Cost, Conversions, ROAS | Each sorts correctly with arrow indicator | |
| 10.9 | Null values sorted to bottom | Column with null values | Null/undefined values appear last regardless of sort direction | |
| 10.10 | Sorting is client-side on current data | Sort after load | No new API calls fire; sorting uses `[...campaigns].sort()` in memory | |
| 10.11 | Sort header cursor changes | Hover over sortable column header | Cursor changes to pointer (`cursor-pointer`) | |
| 10.12 | Header text turns cyan-300 on hover | Hover over sortable header | Text transitions to `hover:text-cyan-300` | |

---

## 11. Campaign Row Click → Detail Navigation

| # | Test | Steps | Expected Result | Pass? |
|---|------|-------|-----------------|-------|
| 11.1 | Clicking a campaign row navigates to detail page | Click any campaign row | Navigates to `/dashboard/campaign/{campaign_id}` | |
| 11.2 | Correct campaign ID passed in URL | Click campaign with ID 23027192055 | URL becomes `/dashboard/campaign/23027192055` | |
| 11.3 | Row has pointer cursor | Hover over campaign row | Cursor is pointer (`cursor-pointer`) | |
| 11.4 | Navigation preserves date range context | On 90-day range, click campaign | Campaign detail page should load (separate page handles its own date range) | |

---

## 12. CSV Export

| # | Test | Steps | Expected Result | Pass? |
|---|------|-------|-----------------|-------|
| 12.1 | Export button visible in table header | Load dashboard with campaigns | "Export" button with Download icon visible in Campaign Performance header | |
| 12.2 | Export button disabled during loading | While API call is in progress | Button has `disabled={isLoading}` | |
| 12.3 | Clicking Export downloads CSV file | Click Export button | Browser downloads a `.csv` file | |
| 12.4 | Filename includes date range | Export with 30-day range | Filename is `all_campaigns_30days.csv` | |
| 12.5 | CSV has correct header row | Open exported CSV | Headers: `Campaign ID,Campaign Name,Status,Impressions,Clicks,CTR,Cost,Conversions,Cost/Conversion,Conversion Rate,ROAS` | |
| 12.6 | CSV has all campaign rows | Export with 19 campaigns | CSV has 19 data rows + 1 header row = 20 lines | |
| 12.7 | Campaign names wrapped in quotes | Check CSV content | Campaign names enclosed in `"..."` to handle commas in names | |
| 12.8 | CTR has 4 decimal places | Check CSV CTR column | Format: `0.0345` (via `.toFixed(4)`) | |
| 12.9 | Cost has 2 decimal places | Check CSV Cost column | Format: `1234.56` (via `.toFixed(2)`) | |
| 12.10 | ROAS has 2 decimal places | Check CSV ROAS column | Format: `3.45` (via `.toFixed(2)`) | |
| 12.11 | Export does nothing when no campaigns | Apply filter with 0 results, click Export | Nothing happens — `campaigns.length === 0` guard prevents export, console warns "No campaigns to export" | |
| 12.12 | Blob type is text/csv | Inspect Blob creation | `type: 'text/csv;charset=utf-8;'` | |
| 12.13 | Object URL revoked after download | Check memory cleanup | `window.URL.revokeObjectURL(url)` called after `link.click()` | |

---

## 13. Campaign Count Badge

| # | Test | Steps | Expected Result | Pass? |
|---|------|-------|-----------------|-------|
| 13.1 | Badge shows campaign count | Load dashboard with 19 campaigns | Badge shows `19 campaigns` in cyan text | |
| 13.2 | Singular form for 1 campaign | Filter to 1 campaign result | Badge shows `1 campaign` (no trailing "s") | |
| 13.3 | Zero campaigns show "0 campaigns" | Date range with no data | Badge shows `0 campaigns` | |
| 13.4 | Badge updates on date range change | Switch from 30 to 7 days | Count updates to reflect new campaign count | |
| 13.5 | Badge is visible in header bar | Check header area | Badge appears next to the date range selector with styled border | |

---

## 14. Error Handling

| # | Test | Steps | Expected Result | Pass? |
|---|------|-------|-----------------|-------|
| 14.1 | Error banner displays on API failure | Simulate network error or backend down | Red error banner with AlertCircle icon: "Error Loading Data" / "Failed to load dashboard data" | |
| 14.2 | "Try Again" button retries request | After error, click "Try Again" | `loadDashboardData()` called again, loading state activates | |
| 14.3 | Error clears on successful retry | Restore network and click "Try Again" | Error banner disappears, data loads normally | |
| 14.4 | Error state set to null before each load | Trigger error, then trigger reload | `setError(null)` called at start of `loadDashboardData` | |
| 14.5 | Error message includes error text | Backend returns specific error message | Error detail text shown in `text-red-300/80` below the title | |
| 14.6 | Error banner has proper styling | Trigger error | Red gradient background, red border, red icon, styled "Try Again" button | |
| 14.7 | Error does not crash page | API returns 500 | Error banner shown, page remains functional, no white screen | |
| 14.8 | KPIs still shown during error on reload | Have data loaded, change date range and get error | Existing KPI cards remain visible (faded), error banner appears above | |

---

## 15. Loading States

| # | Test | Steps | Expected Result | Pass? |
|---|------|-------|-----------------|-------|
| 15.1 | Initial loading spinner shown | Navigate to `/dashboard` (first load) | Animated double-ring spinner centered: "Loading dashboard data..." / "Please wait while we fetch your analytics" | |
| 15.2 | Initial loading shown only when kpis is null | First load only | `isLoading && !kpis` condition: spinner shows on first load but not on subsequent reloads | |
| 15.3 | KPI cards fade during subsequent loads | Change date range after initial data loaded | KPI grid gets `opacity-50` class | |
| 15.4 | Campaign table shows overlay during reload | Change date range while campaigns visible | Overlay: `bg-navy-900/80 backdrop-blur-sm` with spinner and "Updating campaigns..." text | |
| 15.5 | Loading spinner is animated | Observe spinner during load | Double-ring animation: outer ring spins clockwise, inner ring counter-clockwise at 1.5s | |
| 15.6 | isLoading set to false in finally block | Observe loading state after error | Loading state clears even if API throws an error | |
| 15.7 | Date selector disabled during loading | While loading | Select dropdown has `disabled={isLoading}` preventing changes | |
| 15.8 | Export button disabled during loading | While loading | Export button has `disabled={isLoading}` | |

---

## 16. Empty States

| # | Test | Steps | Expected Result | Pass? |
|---|------|-------|-----------------|-------|
| 16.1 | Empty state shown when no campaigns | Apply date range with no campaign data | Centered empty state: AlertCircle icon, "No campaign data available" | |
| 16.2 | Empty state suggests changing date range | Empty state visible | Subtitle: "Try selecting a different date range to see your campaigns" | |
| 16.3 | Empty state only shows when not loading and kpis loaded | Check condition | `!isLoading && campaigns.length === 0 && kpis` required for empty state | |
| 16.4 | Campaign table hidden when empty | Zero campaigns | No table rendered, only empty state card | |
| 16.5 | KPI cards still show with zero campaigns | Campaigns empty but kpis returned | KPI cards render with zero/default values, empty state below | |

---

## 17. Backend API — GET /analytics/facilities

| # | Test | Steps | Expected Result | Pass? |
|---|------|-------|-----------------|-------|
| 17.1 | Returns list of facilities | `GET /analytics/facilities` with valid auth | JSON array of `{ name, campaign_ids }` objects | |
| 17.2 | Facility name extracted from pipe separator | Campaign named `"Wellness Haven \| Leads-Search - CPTS"` | Facility name = `"Wellness Haven"` | |
| 17.3 | Facility name extracted from dash separator | Campaign named `"ForwardRecovery-Search"` (no pipe) | Facility name = `"ForwardRecovery"` | |
| 17.4 | Campaign IDs deduplicated per facility | Multiple campaigns for same facility | `campaign_ids` array has no duplicate IDs (`list(set(ids))`) | |
| 17.5 | Client users see only org-scoped facilities | Log in as client belonging to Org A | Only facilities from campaigns with `organization_id` matching Org A returned (multi-tenant isolation via `TenantContext`) | |
| 17.6 | Empty campaign names skipped | Campaign with `campaign_name=None` | Skipped, not included in results | |
| 17.7 | Returns 401 without auth | Call without auth header | `401 Unauthorized` | |
| 17.8 | Filtered by organization_id | Multi-tenant env | Only campaigns matching `ctx.org_id` returned | |

---

## 18. Backend API — GET /analytics/kpis

| # | Test | Steps | Expected Result | Pass? |
|---|------|-------|-----------------|-------|
| 18.1 | Returns all 6 KPI metrics | `GET /analytics/kpis?days=30` | Response has keys: `leads`, `vob`, `admissions`, `cost_per_conversion`, `roas`, `click_to_lead_rate` | |
| 18.2 | Each KPI has value, delta, and trend | Inspect any KPI | `{ value: number, delta: number, trend: number[] }` | |
| 18.3 | Default days parameter is 30 | `GET /analytics/kpis` (no days param) | Uses 30-day lookback | |
| 18.4 | Campaign IDs filter applied | `GET /analytics/kpis?campaign_ids=123,456` | Only data for campaigns 123 and 456 included | |
| 18.5 | Leads counted from CRMEnhancement | Query DB: count where `lead_created_at` in range | `leads.value` matches DB count | |
| 18.6 | VOB counted with vob_verified=True | Query DB: count where `vob_verified=True` AND date in range | `vob.value` matches DB count | |
| 18.7 | Admissions counted with admitted=True | Query DB: count where `admitted=True` AND date in range | `admissions.value` matches DB count | |
| 18.8 | Cost/Conv uses AVG from AdGroupPerformance | Query DB: `AVG(cost_per_conversion)` for date range | `cost_per_conversion.value` matches | |
| 18.9 | ROAS uses AVG from AdGroupPerformance | Query DB: `AVG(roas)` for date range | `roas.value` matches | |
| 18.10 | Click→Lead % = (leads / total_clicks) * 100 | Calculate manually from DB | `click_to_lead_rate.value` matches formula | |
| 18.11 | Delta = (current - previous) / previous | Calculate from two periods | Delta matches formula for all 6 metrics | |
| 18.12 | Previous period with 0 data returns 0 delta | Previous period has 0 VOB entries | `vob_prev` defaults to `0`, delta calculation returns `0` via `if prev > 0 else 0` guard (no artificial inflation) | |
| 18.13 | Trend has min(days, 7) data points | Request with `days=3` | Trend array length = 3 | |
| 18.14 | Trend has 7 data points for 30-day request | Request with `days=30` | Trend array length = 7 | |
| 18.15 | Cached for 5 minutes | Call twice within 5 minutes | Second call returns cached result (check logs: "KPIs cache hit") | |
| 18.16 | Cache key includes org, days, campaigns | Different orgs/days/campaigns | Different cache keys, separate cached results | |
| 18.17 | Returns 500 on database error | Simulate DB connection failure | `500` with `"Database error: ..."` message | |
| 18.18 | Returns 401 without auth | Call without auth header | `401 Unauthorized` | |

---

## 19. Backend API — GET /analytics/campaigns

| # | Test | Steps | Expected Result | Pass? |
|---|------|-------|-----------------|-------|
| 19.1 | Returns array of CampaignSummary objects | `GET /analytics/campaigns?days=30` | Each item has: `campaign_id, campaign_name, status, impressions, clicks, ctr, cost, conversions, cost_per_conversion, conversion_rate, roas` | |
| 19.2 | Default days is 30 | `GET /analytics/campaigns` (no days param) | Uses 30-day lookback | |
| 19.3 | "All time" when days > 3650 | `GET /analytics/campaigns?days=9999` | No date filter applied, all historical data included | |
| 19.4 | Cost converted from micros to dollars | Check cost values | `cost = SUM(cost_micros) / 1,000,000` | |
| 19.5 | CTR calculated from total clicks/impressions | Compare with DB aggregation | `ctr = total_clicks / total_impressions` (not averaged daily CTRs) | |
| 19.6 | Cost/Conversion calculated from totals | Check value | `cost_per_conversion = total_cost / total_conversions` | |
| 19.7 | Conversion rate = conversions / clicks | Check value | `conversion_rate = conversions / clicks` (0 if clicks=0) | |
| 19.8 | ROAS from AVG of CampaignPerformance.roas | Compare with DB | `roas = AVG(roas)` from CampaignPerformance table | |
| 19.9 | Campaign status from latest CampaignPerformance row | Check status | Uses `MAX(campaign_status)` from grouped query | |
| 19.10 | Unknown campaign name defaults to "Unknown" | Campaign with null name | Displays "Unknown" | |
| 19.11 | Unknown status defaults to "UNKNOWN" | Campaign with null status | Displays "UNKNOWN" | |
| 19.12 | Campaign IDs filter applied | `GET /analytics/campaigns?campaign_ids=123,456` | Only campaigns 123 and 456 returned | |
| 19.13 | Client user sees filtered campaigns | Log in as client | Only allowed campaigns returned | |
| 19.14 | Data sourced from CampaignPerformance table | Compare with AdGroupPerformance | Uses CampaignPerformance (has cost_micros, roas, budget) not AdGroupPerformance | |
| 19.15 | Date range excludes today | Check backend logic | `end_date = now() - 1 day` (yesterday 23:59:59), `start_date = end_date - days + 1` | |
| 19.16 | Results cached for 10 minutes | Call twice within 10 min | Second call returns cached result (check logs: "Campaigns cache hit") | |
| 19.17 | Grouped by campaign_id | Multiple rows per campaign | Aggregated into single row per campaign via `GROUP BY campaign_id` | |
| 19.18 | Returns 500 on database error | Simulate DB failure | `500` with `"Database error: ..."` | |

---

## 20. Backend API — GET /analytics/timeseries

| # | Test | Steps | Expected Result | Pass? |
|---|------|-------|-----------------|-------|
| 20.1 | Returns daily data points | `GET /analytics/timeseries?days=30` | Array of `{ date, clicks, cost, conversions, impressions }` per day | |
| 20.2 | Date is ISO format string | Check date values | Format: `YYYY-MM-DD` | |
| 20.3 | Cost from KeywordPerformance (deduplicated) | Compare with DB | Cost sourced from `KeywordPerformance.cost_micros` (not AdGroupPerformance) | |
| 20.4 | Cost converted from micros | Check cost values | `cost = SUM(cost_micros) / 1,000,000` | |
| 20.5 | Clicks/impressions/conversions from AdGroupPerformance | Compare with DB | Aggregated from AdGroupPerformance grouped by date | |
| 20.6 | Campaign IDs filter applied | `GET /analytics/timeseries?campaign_ids=123` | Only data for campaign 123 | |
| 20.7 | Ordered by date ascending | Check response order | Dates are chronologically ascending | |
| 20.8 | Null values default to 0 | Day with no data for a metric | Clicks=0, cost=0, conversions=0, impressions=0 | |
| 20.9 | Date range includes today | Check end_date | `end_date = now()` (includes today, unlike campaigns endpoint) | |

---

## 21. Backend API — GET /analytics/campaigns/{id}/details

| # | Test | Steps | Expected Result | Pass? |
|---|------|-------|-----------------|-------|
| 21.1 | Returns complete CampaignDetailResponse | `GET /analytics/campaigns/23027192055/details?days=30` | Response has: `campaign_info, kpis, keywords, ad_groups, calls, lead_funnel, time_series, recommendations` | |
| 21.2 | 404 for non-existent campaign | `GET /analytics/campaigns/999999/details` | `404: "Campaign 999999 not found"` | |
| 21.3 | 404 for out-of-org campaign | Client user requests campaign belonging to a different organization | `404: "Campaign {id} not found"` — query filters by `organization_id == ctx.org_id`, so out-of-org campaigns are invisible | |
| 21.4 | Admin can view any campaign | Admin requests any campaign | `200 OK` with full detail | |
| 21.5 | API key-only auth rejected for tenant-scoped endpoints | Request with API key only (no JWT) | `401 Unauthorized` — `get_tenant_context` requires JWT to resolve organization membership; API key alone cannot determine org context | |
| 21.6 | "All time" when days > 3650 | `GET /analytics/campaigns/{id}/details?days=9999` | No date filter applied | |
| 21.7 | Default days is 30 | Omit days parameter | Uses 30-day lookback | |
| 21.8 | Falls back to AdGroupPerformance if CampaignPerformance empty | Campaign only in AdGroupPerformance table | Still returns campaign info from AdGroupPerformance | |
| 21.9 | Returns 500 on database error | Simulate DB failure | `500: "Database error: ..."` | |
| 21.10 | HTTPException re-raised properly | 403/404 errors | Not wrapped in generic 500; original status code preserved | |

---

## 22. Campaign Detail — Campaign Info

| # | Test | Steps | Expected Result | Pass? |
|---|------|-------|-----------------|-------|
| 22.1 | Campaign name returned | Check `campaign_info.campaign_name` | Matches DB `campaign_name` (or "Unknown Campaign" if null) | |
| 22.2 | Campaign status returned | Check `campaign_info.status` | From `campaign_status` field (or "Active" default) | |
| 22.3 | Campaign type returned | Check `campaign_info.campaign_type` | From `campaign_type` field (nullable) | |
| 22.4 | Budget amount returned | Check `campaign_info.budget_amount` | From `campaign_budget_amount` (nullable) | |
| 22.5 | Bid strategy returned | Check `campaign_info.bid_strategy_type` | From `bidding_strategy_type` (nullable) | |
| 22.6 | Optimization score returned | Check `campaign_info.optimization_score` | From `optimization_score` (nullable) | |

---

## 23. Campaign Detail — KPIs

| # | Test | Steps | Expected Result | Pass? |
|---|------|-------|-----------------|-------|
| 23.1 | Total spend calculated from cost_micros | Check `kpis.total_spend` | `SUM(cost_micros) / 1,000,000` from CampaignPerformance | |
| 23.2 | Total conversions aggregated | Check `kpis.total_conversions` | `SUM(conversions)` from CampaignPerformance | |
| 23.3 | Total clicks aggregated | Check `kpis.total_clicks` | `SUM(clicks)` from CampaignPerformance | |
| 23.4 | Total impressions aggregated | Check `kpis.total_impressions` | `SUM(impressions)` from CampaignPerformance | |
| 23.5 | CTR from totals not averaged | Check `kpis.avg_ctr` | `total_clicks / total_impressions` (accurate, not AVG of daily CTRs) | |
| 23.6 | CPC from actual spend | Check `kpis.avg_cpc` | `total_spend / total_clicks` | |
| 23.7 | Quality score from KeywordPerformance | Check `kpis.avg_quality_score` | `AVG(quality_score)` where `quality_score IS NOT NULL` | |
| 23.8 | Conversion rate = conversions / clicks | Check `kpis.conversion_rate` | Formula applied, 0 if clicks=0 | |
| 23.9 | Cost/conversion = spend / conversions | Check `kpis.cost_per_conversion` | Formula applied, 0 if conversions=0 | |
| 23.10 | ROAS from CampaignPerformance AVG | Check `kpis.roas` | `AVG(roas)` from CampaignPerformance | |
| 23.11 | Lead count from CRMEnhancement | Check `kpis.lead_count` | Count of CRM rows for this campaign in date range | |
| 23.12 | VOB count filters vob_verified=True | Check `kpis.vob_count` | Count where `vob_verified=True` | |
| 23.13 | Admission count filters admitted=True | Check `kpis.admission_count` | Count where `admitted=True` | |
| 23.14 | Admission rate = admissions / leads | Check `kpis.admission_rate` | Formula applied, 0 if leads=0 | |

---

## 24. Campaign Detail — Keyword Analysis

| # | Test | Steps | Expected Result | Pass? |
|---|------|-------|-----------------|-------|
| 24.1 | Total keywords counted | Check `keywords.total_keywords` | Count of unique keywords (aggregated by `keyword_text`) | |
| 24.2 | Keywords aggregated by keyword_text | Multiple rows for same keyword | Clicks/impressions/conversions summed across dates | |
| 24.3 | Top 10 performers by clicks | Check `keywords.top_performers` | Sorted by clicks DESC, max 10 items | |
| 24.4 | Low quality keywords have QS < 5 | Check `keywords.low_quality_keywords` | All items have `quality_score < 5`, max 10 items | |
| 24.5 | Quality score distribution map | Check `keywords.quality_score_distribution` | Dict like `{"7": 15, "8": 10, "5": 3}` — count per QS value | |
| 24.6 | Match type breakdown included | Check `keywords.match_type_breakdown` | Dict with keys like `"EXACT"`, `"PHRASE"`, `"BROAD"` | |
| 24.7 | Match type has keyword_count | Check any match type entry | `keyword_count` = number of keywords with that match type | |
| 24.8 | Match type avg_ctr from totals | Check match type metrics | `avg_ctr = total_clicks / total_impressions` per match type | |
| 24.9 | Keyword CTR from individual totals | Check any keyword detail | `ctr = clicks / impressions` (0 if impressions=0) | |
| 24.10 | Unknown keywords handled | Keyword with `keyword_text=None` | Grouped under key `"Unknown"` | |

---

## 25. Campaign Detail — Ad Group Analysis

| # | Test | Steps | Expected Result | Pass? |
|---|------|-------|-----------------|-------|
| 25.1 | Total ad groups counted | Check `ad_groups.total_ad_groups` | Count of unique ad groups for this campaign | |
| 25.2 | Top 5 performers by clicks | Check `ad_groups.top_performers` | Sorted by clicks DESC, max 5 items | |
| 25.3 | Low performers = zero conversions, sorted by cost | Check `ad_groups.low_performers` | Only ad groups with `conversions == 0`, sorted by cost DESC, max 5 | |
| 25.4 | Ad group ROAS calculated | Check any ad group detail | `roas = conversion_value / cost` (0 if cost=0) | |
| 25.5 | Cost converted from micros | Check ad group cost | `cost = total_cost_micros / 1,000,000` | |
| 25.6 | Ad groups with null ID skipped | Ad group with `ad_group_id=None` | Filtered out by `ad_group_id.isnot(None)` | |
| 25.7 | Unknown ad group name defaults | Ad group with null name | Shows "Unknown Ad Group" | |

---

## 26. Campaign Detail — Call Analysis

| # | Test | Steps | Expected Result | Pass? |
|---|------|-------|-----------------|-------|
| 26.1 | Total calls counted | Check `calls.total_calls` | Count of CallLevelData rows for this campaign in date range | |
| 26.2 | Average duration calculated | Check `calls.avg_duration_seconds` | `SUM(duration) / total_calls` (0 if no calls) | |
| 26.3 | Outcome breakdown map | Check `calls.outcome_breakdown` | Dict like `{"Qualified": 15, "No Answer": 5, "Unknown": 3}` | |
| 26.4 | Age distribution grouped | Check `calls.demographics.age_distribution` | Groups: `"18-24"`, `"25-34"`, `"35-44"`, `"45-54"`, `"55+"` | |
| 26.5 | Gender distribution counted | Check `calls.demographics.gender_distribution` | Dict like `{"Male": 20, "Female": 15}` | |
| 26.6 | Top 5 locations by call count | Check `calls.demographics.top_locations` | Max 5 locations, sorted by call_count DESC | |
| 26.7 | Location format is "City, State" | Check location parsing | `city` and `state` correctly split from `"City, State"` | |
| 26.8 | Hourly distribution covers 24 hours | Check `calls.hourly_distribution` | Array of 24 elements (hours 0-23) | |
| 26.9 | Hourly avg_duration calculated | Check any hourly entry | `avg_duration = total_duration / count` for that hour | |
| 26.10 | Recent 5 calls returned | Check `calls.recent_calls` | Max 5 calls, sorted by `call_datetime` DESC (most recent first) | |
| 26.11 | Transcript preview truncated at 200 chars | Call with long transcript | `transcript_preview` = first 200 chars + `"..."` | |
| 26.12 | Transcript preview full if < 200 chars | Call with short transcript | Full transcript returned without truncation | |
| 26.13 | Null call_datetime handled | Call with missing datetime | Sorted to end (uses `datetime.min` as fallback) | |
| 26.14 | Null call_outcome defaults to "Unknown" | Call with missing outcome | Counted under `"Unknown"` in outcome_breakdown | |

---

## 27. Campaign Detail — Lead Funnel

| # | Test | Steps | Expected Result | Pass? |
|---|------|-------|-----------------|-------|
| 27.1 | Funnel has all 5 stages | Check `lead_funnel` | Fields: `impressions, clicks, leads, vob_verified, admissions` | |
| 27.2 | Impression→Click rate calculated | Check `impression_to_click_rate` | `clicks / impressions` (0 if impressions=0) | |
| 27.3 | Click→Lead rate calculated | Check `click_to_lead_rate` | `leads / clicks` (0 if clicks=0) | |
| 27.4 | Lead→VOB rate calculated | Check `lead_to_vob_rate` | `vob / leads` (0 if leads=0) | |
| 27.5 | VOB→Admission rate calculated | Check `vob_to_admission_rate` | `admissions / vob` (0 if vob=0) | |
| 27.6 | Overall conversion rate calculated | Check `overall_conversion_rate` | `admissions / impressions` (0 if impressions=0) | |
| 27.7 | Funnel values consistent with KPIs | Compare funnel impressions/clicks with kpis | `lead_funnel.impressions == kpis.total_impressions`, `lead_funnel.clicks == kpis.total_clicks` | |
| 27.8 | Funnel narrows correctly | Check each stage | `impressions >= clicks >= leads >= vob >= admissions` (in most cases) | |

---

## 28. Campaign Detail — Time Series

| # | Test | Steps | Expected Result | Pass? |
|---|------|-------|-----------------|-------|
| 28.1 | Returns daily data points | Check `time_series` array | Array of `{ date, impressions, clicks, conversions, cost, cpc, leads, vob, admissions }` | |
| 28.2 | Date is ISO format | Check date values | Format: `YYYY-MM-DD` | |
| 28.3 | Cost from deduplicated KeywordPerformance | Compare with DB | Cost uses `MAX(cost_micros)` per keyword/ad_group/date, then `SUM` per date | |
| 28.4 | CPC calculated per day | Check daily `cpc` | `cpc = cost / clicks` per day (0 if clicks=0) | |
| 28.5 | Leads/VOB/Admissions from CRM per day | Compare with DB | Daily counts from CRMEnhancement for this campaign | |
| 28.6 | Ordered by date ascending | Check date order | Chronologically ascending | |
| 28.7 | Days with no leads show 0 | Day with no CRM entries | `leads=0, vob=0, admissions=0` | |
| 28.8 | Cost converted from micros | Check cost values | `cost_micros / 1,000,000` | |

---

## 29. Campaign Detail — AI Recommendations

| # | Test | Steps | Expected Result | Pass? |
|---|------|-------|-----------------|-------|
| 29.1 | Low-quality keyword recommendation generated | Campaign has keywords with QS < 5 | Recommendation: category="keyword", priority="high", title="Pause Low-Quality Keywords" | |
| 29.2 | Recommendation lists up to 3 keyword names | 5 low-quality keywords exist | `action_items` lists first 3 keywords + "Review remaining low-quality keywords" | |
| 29.3 | Low ROAS recommendation generated | Campaign ROAS < 2.0 | Recommendation: category="budget", priority="high", title="Improve Return on Ad Spend" | |
| 29.4 | ROAS recommendation includes current value | ROAS = 1.5 | Description contains `"Current ROAS of 1.50"` | |
| 29.5 | Low quality score recommendation generated | Avg quality score < 7.0 | Recommendation: category="quality_score", priority="medium", title="Improve Quality Score" | |
| 29.6 | Quality score recommendation includes value | Avg QS = 5.3 | Description contains `"Average quality score of 5.3"` | |
| 29.7 | No recommendations when all metrics good | ROAS >= 2.0, avg QS >= 7.0, no low QS keywords | `recommendations` array is empty `[]` | |
| 29.8 | All 3 recommendations possible | Campaign with low QS, low ROAS, low quality keywords | 3 recommendations returned | |
| 29.9 | Expected impact for keyword recommendation | Low quality keywords exist | Impact: `"Potential savings of $X.XX/month"` (count * $50) | |
| 29.10 | Each recommendation has all required fields | Any recommendation | Has: `category, priority, title, description, expected_impact, action_items` | |

---

## 30. Caching Behavior

| # | Test | Steps | Expected Result | Pass? |
|---|------|-------|-----------------|-------|
| 30.1 | KPIs cached for 5 minutes | Call `/analytics/kpis` twice within 5 min | Second call returns cached result, check logs for "cache hit" | |
| 30.2 | Campaigns cached for 10 minutes | Call `/analytics/campaigns` twice within 10 min | Second call returns cached result | |
| 30.3 | Cache key includes org_id | Same request from different orgs | Different cached results per org | |
| 30.4 | Cache key includes days parameter | Request with `days=7` then `days=30` | Different cache keys, separate results | |
| 30.5 | Cache key includes campaign_ids | Request with different campaign filters | Different cache keys per campaign filter | |
| 30.6 | Campaign IDs sorted in cache key | Request with `campaign_ids=456,123` vs `123,456` | Same cache key (sorted before hashing) | |
| 30.7 | "all" used when no campaign filter | Request without campaign_ids | Cache key contains `campaigns=all` | |
| 30.8 | Cache expires after TTL | Wait 5+ minutes, call KPIs again | Fresh data fetched from DB | |
| 30.9 | Timeseries NOT cached | Call `/analytics/timeseries` twice | Both calls hit the database (no caching logic) | |
| 30.10 | Campaign details NOT cached | Call `/analytics/campaigns/{id}/details` twice | Both calls hit the database | |

---

## 31. Multi-Tenant Data Isolation

| # | Test | Steps | Expected Result | Pass? |
|---|------|-------|-----------------|-------|
| 31.1 | All queries filter by organization_id | Inspect backend SQL queries | Every DB query includes `organization_id == ctx.org_id` | |
| 31.2 | Facilities filtered by org | Call `/analytics/facilities` from different orgs | Each org sees only their own facilities | |
| 31.3 | KPIs filtered by org | Call `/analytics/kpis` from different orgs | Each org gets their own KPI values | |
| 31.4 | Campaigns filtered by org | Call `/analytics/campaigns` from different orgs | Each org sees only their own campaigns | |
| 31.5 | Timeseries filtered by org | Call `/analytics/timeseries` from different orgs | Each org gets their own time series data | |
| 31.6 | Campaign details filtered by org | Call `/analytics/campaigns/{id}/details` from different orgs | Campaign must belong to requesting org | |
| 31.7 | CRM data filtered by org | KPIs pull leads/VOB/admissions | CRMEnhancement queries include `organization_id` filter | |
| 31.8 | Call data filtered by org | Campaign detail pulls calls | CallLevelData queries include `organization_id` filter | |
| 31.9 | Keyword data filtered by org | Campaign detail pulls keywords | KeywordPerformance queries include `organization_id` filter | |

---

## 32. Client Dashboard Differences

| # | Test | Steps | Expected Result | Pass? |
|---|------|-------|-----------------|-------|
| 32.1 | Title says "Performance Dashboard" | Load `/client-dashboard` | Header shows "Performance Dashboard" (not "Google Analytics") | |
| 32.2 | Subtitle says "Real-time Campaign Analytics" | Check subtitle | Different from admin ("Real-time KPIs & metrics") | |
| 32.3 | Only 3 date range presets | Open date selector | Options: "Last 7 days", "Last 30 days", "Last 90 days" only (no 365, All time, Custom) | |
| 32.4 | No custom date range | Check dropdown options | "Custom range" option NOT available | |
| 32.5 | No "Back to Home" button | Check header | No `← Back to Home` button (logo is not clickable) | |
| 32.6 | No sorting on campaign table | Click column headers | Headers are plain `<th>`, not `SortableHeader` — no sort functionality | |
| 32.7 | Campaigns auto-filtered by org on backend | Load client dashboard | No frontend campaign ID filtering — backend `get_tenant_context` resolves org from JWT and filters all queries by `organization_id == ctx.org_id` | |
| 32.8 | Export filename includes user name | Client exports CSV | Filename: `{user.full_name}_{dateRange}days.csv` | |
| 32.9 | Same 6 KPI cards | Load client dashboard | Same metrics: Leads, VOB, Admissions, Click→Lead %, Cost/Conv, ROAS | |
| 32.10 | Sparkline color is blue (#0080ff) | Check client sparkline | Different from admin cyan (#06b6d4) | |
| 32.11 | Campaign rows still clickable | Click campaign row | Navigates to `/dashboard/campaign/{campaign_id}` | |
| 32.12 | Uses Card/Badge components | Inspect UI | Client uses Card/CardHeader/Badge components (admin uses raw divs/spans) | |

---

## 33. Data Accuracy Validation

> **Critical**: Every number displayed must match the source database exactly.

### KPI Accuracy

| # | Test | Steps | Expected Result | Pass? |
|---|------|-------|-----------------|-------|
| 33.1 | Leads count matches DB | Query: `SELECT COUNT(*) FROM crm_enhancement WHERE lead_created_at BETWEEN start AND end AND organization_id = X` | `kpis.leads.value` matches exactly | |
| 33.2 | VOB count matches DB | Query: `SELECT COUNT(*) FROM crm_enhancement WHERE vob_verified = true AND lead_created_at BETWEEN start AND end` | `kpis.vob.value` matches exactly | |
| 33.3 | Admissions count matches DB | Query: `SELECT COUNT(*) FROM crm_enhancement WHERE admitted = true AND lead_created_at BETWEEN start AND end` | `kpis.admissions.value` matches exactly | |
| 33.4 | Cost/Conv matches DB average | Query: `SELECT AVG(cost_per_conversion) FROM ad_group_performance WHERE date BETWEEN start AND end` | Matches within $0.01 | |
| 33.5 | ROAS matches DB average | Query: `SELECT AVG(roas) FROM ad_group_performance WHERE date BETWEEN start AND end` | Matches within 0.01 | |

### Campaign Table Accuracy

| # | Test | Steps | Expected Result | Pass? |
|---|------|-------|-----------------|-------|
| 33.6 | Campaign impressions match DB | Query: `SELECT SUM(impressions) FROM campaign_performance WHERE campaign_id = X AND date BETWEEN start AND end` | Exact match | |
| 33.7 | Campaign clicks match DB | Query: `SELECT SUM(clicks) FROM campaign_performance WHERE campaign_id = X` | Exact match | |
| 33.8 | Campaign cost = SUM(cost_micros)/1M | Query: `SELECT SUM(cost_micros) FROM campaign_performance WHERE campaign_id = X` | Displayed cost = query result / 1,000,000 within $0.01 | |
| 33.9 | Campaign conversions match DB | Query: `SELECT SUM(conversions) FROM campaign_performance WHERE campaign_id = X` | Exact match | |
| 33.10 | CTR = clicks / impressions | Calculate manually | Displayed CTR = SUM(clicks) / SUM(impressions), NOT AVG of daily CTRs | |
| 33.11 | ROAS = AVG(roas) from CampaignPerformance | Query: `SELECT AVG(roas) FROM campaign_performance WHERE campaign_id = X` | Matches within 0.01 | |

### Campaign Detail Accuracy

| # | Test | Steps | Expected Result | Pass? |
|---|------|-------|-----------------|-------|
| 33.12 | Detail total spend matches sum of cost_micros | Cross-reference DB | `kpis.total_spend = SUM(cost_micros) / 1,000,000` | |
| 33.13 | Detail lead count matches CRM | Cross-reference DB | `kpis.lead_count = COUNT(crm_enhancement) for campaign` | |
| 33.14 | Detail keyword count matches unique keywords | Cross-reference DB | `keywords.total_keywords = COUNT(DISTINCT keyword_text)` for campaign | |
| 33.15 | Detail call count matches CallLevelData | Cross-reference DB | `calls.total_calls = COUNT(call_level_data) for campaign` | |
| 33.16 | Funnel impressions consistent with KPI impressions | Compare two values | `lead_funnel.impressions == kpis.total_impressions` | |
| 33.17 | Quality score average matches DB | Query: `SELECT AVG(quality_score) FROM keyword_performance WHERE campaign_id = X AND quality_score IS NOT NULL` | Matches within 0.1 | |
| 33.18 | No fabricated numbers in response | Compare every number to DB | Every value traceable to a database query | |

---

## 34. Navigation & Header

| # | Test | Steps | Expected Result | Pass? |
|---|------|-------|-----------------|-------|
| 34.1 | Logo click navigates to /home | Click ClarionLabs.AI logo | `navigate('/home')` called, navigates to Command Center | |
| 34.2 | "Back to Home" button navigates to /home | Click `← Back to Home` | Navigates to `/home` | |
| 34.3 | Header title says "Google Analytics" | Load `/dashboard` | `<h1>` shows "Google Analytics" in gradient text | |
| 34.4 | Subtitle says "Real-time KPIs & metrics" | Check subtitle | Cyan text below title | |
| 34.5 | ProfileButton present | Check header right side | ProfileButton component renders (user menu) | |
| 34.6 | Header is sticky | Scroll down page | Header stays fixed at top with `sticky top-0 z-50` | |
| 34.7 | Header has backdrop blur | Check header styling | `backdrop-blur-xl` class applied | |
| 34.8 | Logo has glow effect on hover | Hover over logo | `opacity-30` glow transitions to `opacity-50` | |
| 34.9 | Home card in Command Center links here | Check Home.tsx | Card: id="dashboard", title="Google Analytics", path="/dashboard", icon=BarChart3 | |
| 34.10 | Dashboard accessible to all authenticated users | Check Home.tsx card config | No `requiresAdmin: true` flag (accessible to all roles) | |

---

## 35. Performance & Reliability

| # | Test | Steps | Expected Result | Pass? |
|---|------|-------|-----------------|-------|
| 35.1 | KPIs and campaigns load in parallel | Check Network tab | Both requests fire simultaneously via `Promise.all`, not sequentially | |
| 35.2 | Dashboard loads within 5 seconds | Time from navigation to data rendered | KPIs and campaigns visible within 5 seconds on production | |
| 35.3 | Date range switch loads within 3 seconds | Switch from 30 to 7 days | New data visible within 3 seconds | |
| 35.4 | Campaign detail loads within 5 seconds | Click campaign row | Detail page with all sections visible within 5 seconds | |
| 35.5 | Cached responses return in < 500ms | Second request within cache TTL | Response returned from cache in < 500ms | |
| 35.6 | Sorting is instant (client-side) | Click column header | Table re-renders immediately, no API call | |
| 35.7 | No memory leaks on repeated date changes | Switch date range 20 times | Memory usage stable, no growing arrays or unreleased resources | |
| 35.8 | CSV export handles large datasets | Export 50+ campaigns | CSV generates and downloads without freeze or timeout | |
| 35.9 | Multiple rapid date changes don't cause race conditions | Quickly click 7, 30, 90, 365 days | Only the final selection's data is displayed (no stale data) | |
| 35.10 | Campaign detail handles 1000+ keywords | Campaign with many keywords | Keyword analysis returns without timeout, top/low capped at 10 | |
| 35.11 | Time series handles 365+ data points | "All time" request | All daily points returned without truncation | |
| 35.12 | Concurrent users don't share cache incorrectly | Two users from different orgs | Each gets their own cached results (cache key includes org_id) | |

---

## Test Execution Checklist

### Pre-Test Setup
- [ ] Backend running (`uvicorn app.main:app --reload`)
- [ ] Frontend running (`npm run dev`)
- [ ] PostgreSQL databases accessible (both `clarion_postgres` and `clearpath_app_db`)
- [ ] Redis running (for caching)
- [ ] Valid JWT token available for admin user
- [ ] Valid JWT token available for client user (with `allowed_campaign_ids` set)
- [ ] At least 1 campaign with data in `campaign_performance` table
- [ ] At least 1 campaign with keywords in `keyword_performance` table
- [ ] At least 1 campaign with calls in `call_level_data` table
- [ ] At least 1 campaign with leads in `crm_enhancement` table
- [ ] Data spanning at least 30 days for delta/trend calculations

### Test Order (Recommended)
1. Authentication & Authorization (Section 1) — verify access control
2. Role-Based Routing (Section 2) — verify correct page loads
3. Page Load & Initial State (Section 3) — verify defaults
4. Backend APIs (Sections 17-20) — verify data sources work
5. KPI Cards (Sections 4-6) — verify metrics display
6. Date Range (Sections 7-8) — verify filtering
7. Campaign Table (Sections 9-10) — verify table display and sort
8. Data Accuracy (Section 33) — **CRITICAL** — verify numbers match DB
9. Campaign Details (Sections 21-29) — verify drill-down
10. Caching (Section 30) — verify performance layer
11. Multi-Tenant (Section 31) — verify data isolation
12. All remaining sections

### Accuracy Spot-Check Protocol
For every data-displaying view, perform this 3-step verification:
1. **Pick 3 numbers** from the dashboard at random
2. **Query the database** directly for those same metrics with the same date range and organization
3. **Compare** — numbers must match exactly (or within rounding tolerance of $0.01 / 0.01)

If ANY number fails verification, the test fails and the data pipeline must be investigated.

---

## Test Summary

| Category | Test Count |
|----------|-----------|
| Authentication & Authorization | 7 |
| Role-Based Routing | 7 |
| Page Load & Initial State | 5 |
| KPI Cards — Data & Display | 10 |
| KPI Cards — Delta Calculations | 11 |
| KPI Cards — Sparkline Trends | 10 |
| Date Range Selector — Presets | 10 |
| Date Range Selector — Custom Range | 17 |
| Campaign Table — Display | 20 |
| Campaign Table — Sorting | 12 |
| Campaign Row Click → Navigation | 4 |
| CSV Export | 13 |
| Campaign Count Badge | 5 |
| Error Handling | 8 |
| Loading States | 8 |
| Empty States | 5 |
| Backend — Facilities API | 8 |
| Backend — KPIs API | 18 |
| Backend — Campaigns API | 18 |
| Backend — Timeseries API | 9 |
| Backend — Campaign Details API | 10 |
| Campaign Detail — Info | 6 |
| Campaign Detail — KPIs | 14 |
| Campaign Detail — Keywords | 10 |
| Campaign Detail — Ad Groups | 7 |
| Campaign Detail — Calls | 14 |
| Campaign Detail — Lead Funnel | 8 |
| Campaign Detail — Time Series | 8 |
| Campaign Detail — Recommendations | 10 |
| Caching Behavior | 10 |
| Multi-Tenant Isolation | 9 |
| Client Dashboard Differences | 12 |
| Data Accuracy Validation | 18 |
| Navigation & Header | 10 |
| Performance & Reliability | 12 |
| **TOTAL** | **357** |
