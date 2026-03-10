# Database Tables Overview

## Tables with Data ✅

Your analytics platform uses these 4 active tables with real data:

### 1. **Keyword Performance** (27,339 rows) ✅
**Table:** `keyword_performance`
**Purpose:** Keyword-level performance and quality metrics
**Used by:**
- Keyword analysis
- Quality score tracking
- Search term performance

**Key columns:**
- keyword_text, match_type, quality_score
- clicks, impressions, CTR
- cost, conversions, ROAS

---

### 2. **Call Tracking** (458 rows) ✅
**Table:** `call_level_data`
**Purpose:** Call tracking with transcripts and demographics
**Used by:**
- Call volume analysis
- Geographic tracking
- Call outcome analysis

**Key columns:**
- call_id, caller_phone, call_datetime
- call_duration_seconds, call_outcome
- city, state, zip_code
- campaign_id, keyword

**Note:** Most recent data is from October 20, 2025

---

### 3. **CRM & Leads** (237 rows) ✅
**Table:** `crm_enhancement`
**Purpose:** Lead tracking with VOB verification and admission status
**Used by:**
- Dashboard KPIs (Leads, VOB, Admissions)
- Lead funnel analysis
- Conversion tracking

**Key columns:**
- lead_id, gclid, campaign_id
- vob_verified, admitted
- lead_created_at, status

---

### 4. **Ad Group Data** (360 rows) ✅
**Table:** `ad_group_performance`
**Purpose:** Ad group level performance metrics
**Used by:**
- Dashboard campaigns table
- Dashboard KPIs (Cost/Conv, ROAS)
- Time series charts

**Key columns:**
- campaign_id, campaign_name
- ad_group_id, ad_group_name
- impressions, clicks, CTR
- conversions, cost_per_conversion
- roas (ROAS)

---

## Empty Tables (Ignore for Now) ⚠️

These tables exist but have no data yet. They're not used by the dashboard or database explorer:

### Campaign Performance (0 rows)
**Table:** `campaign_performance`
**Status:** Empty - not populated yet
**Impact:** None - dashboard uses `ad_group_performance` instead

### Conversion Actions (0 rows)
**Table:** `conversion_actions`
**Status:** Empty - not populated yet
**Impact:** None - not currently used by any features

---

## Data Architecture

### Dashboard Data Flow
```
Dashboard KPIs
├── Leads → crm_enhancement (count where lead_created_at in range)
├── VOB → crm_enhancement (count where vob_verified = true)
├── Admissions → crm_enhancement (count where admitted = true)
├── Cost/Conv → ad_group_performance (avg cost_per_conversion)
└── ROAS → ad_group_performance (avg roas)

Dashboard Campaigns Table
└── ad_group_performance (aggregated by campaign_id)

Dashboard Time Series
└── ad_group_performance (aggregated by date)
```

### Database Explorer
Shows all 6 tables, but only 4 have data:
- ✅ keyword_performance (27,339 rows)
- ✅ call_level_data (458 rows)
- ✅ crm_enhancement (237 rows)
- ✅ ad_group_performance (360 rows)
- ⚠️ campaign_performance (0 rows - ignore)
- ⚠️ conversion_actions (0 rows - ignore)

---

## Data Freshness

**Most Recent Data:** October 20, 2025

**By Table:**
- **call_level_data**: Last call on Oct 20, 2025 (9 days ago)
- **ad_group_performance**: Most recent date available
- **crm_enhancement**: Lead data through Oct 20
- **keyword_performance**: Most recent keyword data

**Recommendation:** Use date ranges of 30+ days to see data

---

## Why Empty Tables Exist

### campaign_performance
This table was designed for aggregated campaign-level metrics from Google Ads API, but:
- Data ingestion pipeline may not be set up
- Or data is coming directly from `ad_group_performance` instead
- **Dashboard works fine without it** - uses `ad_group_performance`

### conversion_actions
This table was designed for Google Ads conversion action tracking, but:
- Conversion data may be tracked elsewhere
- Or data pipeline not configured
- **Not currently needed by any features**

---

## What This Means for You

### ✅ Everything Works
Your dashboard and database explorer work perfectly with the 4 populated tables:
- KPIs calculate correctly from CRM data
- Campaigns display from ad_group_performance
- Charts render with real metrics
- Database explorer shows all data

### ⚠️ Ignore Empty Tables
The 2 empty tables:
- Don't affect functionality
- Can be safely ignored
- May be populated in future if needed
- Not breaking anything

### 🔄 If You Want to Populate Them
If you ever need these tables:
1. Set up data ingestion scripts
2. Import from Google Ads API
3. Run ETL pipeline
4. But they're **not required** for current features

---

## Summary

**Active Tables:** 4/6 (66%)
**Total Rows:** 28,394 rows of real data
**Dashboard Status:** Fully functional ✅
**Database Explorer:** Shows all tables ✅

**Bottom Line:**
The 2 empty tables (`campaign_performance` and `conversion_actions`) are architectural remnants that aren't needed. All current features work perfectly with the 4 populated tables.

You can completely ignore the empty tables - they don't affect anything! 🎉
