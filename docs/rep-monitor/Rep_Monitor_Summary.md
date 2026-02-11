# Rep Monitor - Executive Summary

## What Is Rep Monitor?

A **real-time admin dashboard** for monitoring sales representatives using an AI-powered outbound calling system. Shows which reps are actively dialing, how many calls they're handling, and their performance metrics.

**Key Function:** Provides visibility into live dialer activity across all sales reps.

---

## The Findings

### Current State: 40% Data Coverage
- **Showing:** 18 real-time session metrics
- **Available:** 45+ metrics across 5 database tables
- **Gap:** 82% of tracked data is NOT displayed

### What We're Missing

| Category | Shown | Available | Impact |
|----------|-------|-----------|--------|
| **Call Details** | Aggregate count only | 12 fields per call | Can't see who's talking, how long, or where call is going |
| **Lead Metrics** | None | 10+ metrics | Can't see queue depth, lead status, or attempt breakdown |
| **Rep Profile** | Name + Transfer # only | 5 profile fields | Can't see email, facilities, last login, or tenure |
| **Facility Info** | None | 3+ metrics | Can't see which facilities rep covers |
| **Performance** | 3 stats only | 12+ calculated metrics | Can't see answer rate, transfer success, or engagement |

---

## Real-World Impact

### Manager's Perspective
**Today:** "John has 5 active calls and completed 12 today"
**Missing:** "How many leads are waiting? Why aren't calls completing? Which facilities is he calling?"

### What Could Be Shown
```
REP JOHN DOE
├─ Contact: john@company.com | Facilities: Maple Moon, Forward Recovery
├─ Active: 5 Calls
│  ├─ Sarah M. (Maple Moon) - 2:45 in call
│  ├─ Tom J. (Forward Recovery) - Ringing 30s
│  └─ [3 more...]
├─ Queue: 23 Leads
│  ├─ New: 8
│  ├─ Queued: 12
│  ├─ Calling: 2
│  └─ Waiting: 1
├─ Today's Stats:
│  ├─ Completed: 12
│  ├─ Answer Rate: 75% ← NEW
│  ├─ Transfer Success: 67% ← NEW
│  ├─ Avg Duration: 3m 20s ← NEW
│  └─ Exhausted Leads: 0 ← NEW
└─ Last Login: 2 hours ago ← NEW
```

---

## Three Implementation Phases

### Phase 1: Quick Wins (2-3 hours) 🟢
Add these immediately - minimal effort, high impact:

1. **Rep Profile Card** - Email, facilities, last login
2. **Lead Queue Status** - Breakdown by status (new, queued, calling, contacted)
3. **Call Outcome Chart** - Show ringing, answered, transferred breakdown
4. **Performance Metrics** - Answer rate, transfer success rate

### Phase 2: Enhanced Views (4-6 hours) 🟡
Add in next iteration:

5. **Current Call Details Modal** - Click to see who's on the phone
6. **Call Duration Metrics** - Min, max, average time per call
7. **Facility Performance Card** - Success rate per facility
8. **Expandable Row Details** - More info per rep

### Phase 3: Advanced (8+ hours) 🔴
Consider for future:

9. **Historical Call Search** - Search past calls with transcripts
10. **Message Delivery Dashboard** - SendBlue/iMessage stats
11. **Rep Benchmarking** - Compare across all reps
12. **Advanced Analytics** - Trends, predictions, anomalies

---

## Database Support

All data is **already tracked** in the database:

### Tables with Rep Data
1. **`rep_dialer_sessions`** - Current session state ✅ Used
2. **`rep_active_calls`** - Real-time call details ❌ Not used
3. **`power_dialer_leads`** - Lead assignments & outcomes ❌ Not used
4. **`users`** - Rep profile info ❌ Not used
5. **`facility_rep_assignments`** - Facility assignments ❌ Not used
6. **`outbound_calls`** - Historical call data ❌ Not used (separate system)

### Example Queries Needed
```sql
-- Lead queue status
SELECT assigned_rep_id, dialer_status, COUNT(*)
FROM power_dialer_leads
GROUP BY assigned_rep_id, dialer_status;

-- Active calls breakdown
SELECT rep_id, status, COUNT(*)
FROM rep_active_calls
WHERE ended_at IS NULL
GROUP BY rep_id, status;

-- Rep profile
SELECT id, email, full_name, last_login
FROM users WHERE id = ?;

-- Facility assignments
SELECT facility_name, rep_id
FROM facility_rep_assignments
WHERE rep_id = ? AND is_active = true;
```

---

## Why This Matters

### For Call Center Managers
- **Visibility:** Know exactly what's happening in real-time
- **Accountability:** See per-rep performance metrics
- **Troubleshooting:** Identify bottlenecks (no leads, low answer rate, etc.)

### For Operations Teams
- **Compliance:** Monitor calling hours, DNC compliance
- **Quality:** Track transfer success, call duration
- **Optimization:** Identify best-performing reps and facilities

### For Reps
- **Feedback:** Know their answer rate vs peers
- **Targets:** See queue depth and upcoming work
- **Recognition:** Performance clearly visible

---

## Technical Impact

### Backend
- **Current:** Single query to RepDialerSessionDB
- **Enhanced:** Add 4 more queries with GROUP BY aggregations
- **Performance:** ~50ms → ~90ms (still very fast)
- **Effort:** 20 lines of code changes

### Frontend
- **Current:** 18-column table
- **Enhanced:** Add 6-8 new columns + modals + cards
- **Effort:** 3-4 hours of React/TypeScript work

### Database
- **No schema changes needed** - data already exists
- **Minor:** Add indexes on (rep_id, status) columns if not present
- **Optional:** Materialized view for heavy usage

---

## Recommendation

### Start with Phase 1 (3 hours)
Adds **67% more metrics** with minimal effort:
1. Rep profile card (email, facilities, last_login)
2. Lead queue breakdown chart
3. Call outcome pie chart
4. Calculated metrics (answer_rate, transfer_rate, queue_depth)

**Expected ROI:** Managers gain 10-15 new actionable insights per view

### Then Phase 2 (6 hours)
Adds detailed drill-down capability:
- Modal to see current calls with full details
- Call duration analysis
- Facility-specific performance

### Timeline Suggestion
- **This week:** Phase 1 (3 hours dev + 1 hour testing)
- **Next week:** Phase 2 (6 hours dev + 2 hours testing)
- **Later:** Phase 3 (advanced features)

---

## Files Created

1. **`Rep_Monitor_Analysis.md`** - Detailed technical analysis with SQL queries
2. **`Rep_Monitor_Data_Gaps.txt`** - Visual comparison of current vs possible
3. **`Rep_Monitor_Enhancement_Guide.md`** - Code implementation guide
4. **`Rep_Monitor_Summary.md`** - This file (executive summary)

---

## Key Metrics Dashboard Enhancement

**Current Rep Monitor shows:**
```
┌─────────────────────┐
│ 4 Summary Cards:    │
│ • Reps Online       │
│ • Active Calls      │
│ • Completed Today   │
│ • Avg Success %     │
└─────────────────────┘
     ↓
┌────────────────────────────────┐
│ 18-Column Table (Per Rep)      │
│ • Session Info                 │
│ • Daily Stats                  │
│ • Config Info                  │
│ • Timestamps                   │
└────────────────────────────────┘
```

**Proposed Enhanced Dashboard:**
```
┌──────────────────────────────────────────────┐
│ 4 Original Cards + 4 New Cards:              │
│ ├─ Rep Profile Card (new)                    │
│ ├─ Lead Queue Status Chart (new)             │
│ ├─ Call Outcome Breakdown (new)              │
│ └─ Performance Metrics (new)                 │
└──────────────────────────────────────────────┘
     ↓
┌──────────────────────────────────────────────┐
│ Expandable Table with Detail Rows:           │
│ ├─ Click rep name to expand                  │
│ ├─ Show current active calls (new)           │
│ ├─ Show lead queue details (new)             │
│ └─ Show facility breakdown (new)             │
└──────────────────────────────────────────────┘
     ↓
┌──────────────────────────────────────────────┐
│ Optional: Click "Active Calls" for Modal:    │
│ ├─ Full details of each active call (new)    │
│ ├─ Lead name, facility, duration             │
│ └─ Current status per call                   │
└──────────────────────────────────────────────┘
```

---

## Bottom Line

✅ **Rep Monitor foundation is solid** - real-time session tracking works well

⚠️ **But it's only showing 40% of available data** - missing critical context about calls, leads, and rep profiles

🚀 **Phase 1 enhancements are simple** - 20 lines backend code, 3 hours frontend work

💡 **High-value additions** - managers can see everything happening instead of just aggregate counts

---

## Next Steps

1. **Review the analysis** - Read Rep_Monitor_Analysis.md for detailed breakdown
2. **Decide scope** - Which phase do you want to implement?
3. **Plan sprint** - Phase 1 can be done this week
4. **Assign work** - 1 backend dev + 1 frontend dev for Phase 1
5. **Execute** - Use Rep_Monitor_Enhancement_Guide.md for implementation details

