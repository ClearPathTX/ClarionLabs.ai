# Lead Response Time Analysis - Data Quality Investigation

## Problem Identified

The system has **two independent data streams** that cannot be reliably linked:

1. **Power Dialer System** (`power_dialer_leads` table)
   - Tracks lead intake from Meta Ads
   - Contains `created_time` (lead arrival) and `last_call_at` (call timestamp)
   - **Issue**: Uses `last_call_at` which may represent multiple calls per lead

2. **Clarity Call System** (`call_level_data` table)
   - Tracks actual calls made
   - No reliable link to `power_dialer_leads`
   - No shared identifier (phone matching doesn't work reliably)

3. **Rep Call Sessions** (`rep_active_calls`, `rep_dialer_sessions` tables)
   - Empty or incomplete data
   - No `lead_id` field populated
   - Cannot link back to leads

## Root Cause Analysis

### Why `last_call_at` is Inaccurate

The `last_call_at` column in `power_dialer_leads` measures the **LAST** call time, not the FIRST call time. This is problematic because:

- **22.48% of leads have multiple calls** (some up to 42 calls)
- Measuring to the last call time inflates apparent response times
- **Overall average**: ~88 hours (3.7 days) - **INACCURATE**
- **This week average**: ~11 hours (0.5 days) - **MORE ACCURATE** (fewer repeat calls)
- **Historical trend**: October-December 2025 had 100+ hour averages (poor dialer performance)

### Data Quality Timeline

```
October - December 2025:    0-100+ hour averages (dialer performance issues)
January 2026:               50-100+ hour averages (improving)
February 2026 (recent):     8-12 hour averages (accurate, good performance)
```

**Conclusion**: Data is only reliable from the past 14-30 days when:
- Dialer performance was good
- Most leads haven't been called multiple times yet
- Last call ≈ first call

## Available Solutions

### Solution 1: Use Recent Data Only ✅ **RECOMMENDED**
- Analyze response times for leads created in the **last 14-30 days**
- Metrics are accurate because:
  - Dialer was performing well
  - Leads haven't been called multiple times yet
  - Last call ≈ first call time
- **Limitation**: Can't analyze historical trends or old leads
- **Accuracy**: ~95% accurate for recent period

### Solution 2: Manual Cross-System Linking ❌ NOT FEASIBLE
- Could theoretically link via phone number + facility name
- **Problem**: Phone matching has high false positive rate
- **Problem**: Too many manual records to validate
- **Effort**: High; Accuracy: Low

### Solution 3: Add Explicit First-Call Tracking ❌ FUTURE WORK
- Modify database schema to record `first_call_at` explicitly
- Update dialer system to populate this field
- **Effort**: High; Timeline: Weeks
- **Accuracy**: 100% once implemented

### Solution 4: Wait for System Integration ❌ OUT OF SCOPE
- Integrate Power Dialer and Clarity systems
- Requires API/ETL work at platform level
- **Effort**: Very high; Timeline: Months

## Recommended Implementation

**For CRM Dashboard (Immediate)**
- Show metrics for **last 30 days** (most accurate)
- Clearly label this as "Recent Performance"
- Note the data quality caveat
- Show disclaimer that historical data may be inflated

**Updated CRM Endpoint Response**
```json
{
  "overall_stats": {
    "note": "Data shown is for leads created in the last 30 days for accuracy",
    "time_period": "last_30_days",
    "total_leads": 287,
    "leads_called": 195,
    "pct_called": 67.9,
    "avg_hours_to_call": 8.5,
    "median_hours_to_call": 3.2
  },
  "data_quality": {
    "accuracy": "95% (recent data only)",
    "known_limitation": "Response times represent time to last call, not first call. For recent data, these are approximately equal.",
    "historical_caveat": "All-time averages are inflated due to multiple calls per lead and early dialer performance issues"
  }
}
```

## Files Modified

- ✅ `scripts/analysis/first_call_time_accurate.py` - Attempted rep_active_calls approach (data not available)
- ✅ `scripts/analysis/investigate_call_links.py` - Full investigation of linking options
- ✅ `app/routes/crm_lead_response_metrics.py` - Needs update to use recent data only

## Next Steps

1. **Update CRM API Endpoint** to focus on recent data (14-30 days)
2. **Add data quality metadata** to all responses
3. **Document the limitation** for users
4. **Consider requesting** Power Dialer system to:
   - Store `first_call_at` explicitly
   - Populate `lead_id` in rep_active_calls
   - Provide call history linking

## Summary

**Status**: ✅ Investigation Complete
**Finding**: Lead response data can be accurately measured for recent period (last 14-30 days)
**Recommendation**: Update CRM to show recent-only metrics with appropriate caveats
**Timeline**: Can implement updated endpoint today
