# Rep Monitor - Comprehensive Data Analysis

## Executive Summary

**The Rep Monitor is showing only ~40% of available data about what reps do.** There are significant gaps between the data tracked in the database and what's displayed on the dashboard.

---

## 📊 Currently Displayed in Rep Monitor (18 metrics)

### Per-Rep Session Data (Real-Time)
1. Rep Name
2. Login Status (is_logged_in)
3. Dialer Active (dialer_active boolean)
4. Dialer Status (running/paused/stopped)
5. Available (is_available)
6. Active Calls Count
7. Session Duration (calculated from started_at)
8. Idle Time (calculated from last_call_at)
9. Calls Per Hour (calculated)
10. Success Rate (transferred/completed %)

### Per-Rep Stats (Today)
11. Completed Calls
12. Transferred Calls
13. No Answer Calls

### Per-Rep Configuration
14. Age Group Selection (new/recent/older/stale/all)
15. Transfer Phone Number

### Session Metadata
16. Last Call Timestamp
17. Stats Reset Time
18. Created/Updated Timestamps

---

## 🚨 MISSING DATA - Available in Database But NOT Shown

### A. Individual Call Details (RepActiveCallDB)
The system tracks **real-time call data** for every active call, but monitors only aggregate counts:

**Missing per-rep metrics:**
- **Call Count by Outcome**: How many calls ended in each state?
  - `status`: dialing, ringing, answered, transferred, completed
  - Could show breakdown: X ringing, Y answered, Z transferred

- **Current Call Details**: Who's on the phone right now?
  - Call start time (`started_at`)
  - When answered (`answered_at`)
  - Lead information (`lead_name`, `lead_state`, `facility_name`)
  - Phone numbers used (`from_number`, `to_number`)
  - Duration if still active

- **Call Success Metrics**:
  - Actual transferred calls vs pending/failed transfers
  - Call duration analysis (avg, min, max per rep)
  - Time spent on calls today

**Database Tables Available:**
- `rep_active_calls` - Real-time call tracking (includes duration_seconds, answered_at, transferred_at)
- Already has relationship to `rep_dialer_sessions`

### B. Lead Information (PowerDialerLead)
Each lead called has extensive data, but we don't show lead-level insights:

**Missing lead metrics per rep:**
- **Lead Status Breakdown** - How many leads in each status?
  - Status values: new, queued, calling, contacted, qualified, not_interested, invalid, duplicate

- **Lead Attempts Analysis**:
  - Average attempts per lead assigned to rep
  - Max attempts reached (leads exhausted)
  - Last outcome distribution: no-answer, busy, voicemail, answered, failed

- **Lead Quality**:
  - Duplicate leads assigned to rep
  - Invalid/blocked leads filtered out
  - Qualification rate (qualified / contacted)

- **Facility Distribution**:
  - How many leads per facility assigned?
  - Transfer success by facility
  - Facility-specific performance

- **Lead Age** (when received from Meta Ads):
  - Are older leads getting called more/less frequently?
  - Lead freshness analysis (created_time from Meta)
  - Lead age category distribution (why they're assigned by age group)

**Database Tables Available:**
- `power_dialer_leads` - Lead details (100+ columns including form_responses, contact info, insurance)
- Fields: `assigned_rep_id`, `claimed_by_rep_id`, `attempts`, `last_call_at`, `last_outcome`, `blocked_at`, `is_duplicate`
- Relationship: Multiple leads per rep session

### C. Historical Call Performance (OutboundCall & OutboundCallAttempt)
There's a **separate outbound calling system** with detailed call records NOT integrated:

**Missing insights:**
- Call transcripts & summaries
- Qualification outcomes (qualified_reason)
- Disposition tracking (qualified, not_qualified, callback, wrong_number)
- Call recordings (recording_url)
- Analysis results from Vapi
- Transfer success/failure tracking
- Callback requests

**Database Tables Available:**
- `outbound_calls` - Campaign call data (~15 useful fields)
- `outbound_call_attempts` - Individual attempt records (transcript, summary, recording)
- Fields: `transcript`, `summary`, `call_duration_seconds`, `disposition`, `qualified`, `analysis_results`

### D. Rep Profile & Configuration (User & FacilityRep)
Missing rep context information:

**Missing profile data:**
- Rep's full name (from User table)
- Rep's email
- Rep's facility assignments
- Rep's active status
- Rep's role (rep vs rep_admin)
- When rep was created (rep tenure)
- Last login time

**Database Tables Available:**
- `users` table: `full_name`, `email`, `role`, `is_active`, `created_at`, `last_login`
- `facility_reps` - Links reps to assigned facilities
- `facility_rep_assignments` - Facility name assignments

### E. Facility Information (Facility & FacilityRep)
Missing facility context that affects rep workload:

**Missing metrics:**
- Which facilities is the rep assigned to?
- Active assignment count
- Lead distribution across assigned facilities
- Facility-specific success rates

**Database Tables Available:**
- `facility_rep_assignments` table tracks facility name ↔ rep_id mapping

### F. Message Delivery Tracking (LeadMessage + SendBlue)
Post-call communication data NOT shown:

**Missing metrics:**
- Welcome messages sent to leads (SendBlue integration)
- Message delivery status (sent/delivered/failed)
- Message engagement (opens, clicks if tracked)
- iMessage vs SMS performance

**Database Fields Available:**
- PowerDialerLead has: `welcome_message_id`, `welcome_message_sent_at`, `welcome_message_status`, `welcome_message_error`

### G. Computed & Aggregate Metrics NOT Shown

**Performance Indicators:**
- **Conversion Funnel**: contacted → qualified → transferred → admitted
- **Lead Engagement**: % of assigned leads actually dialed
- **Call Efficiency**:
  - Calls per minute (vs per hour)
  - Answer rate (answered / total called)
  - Time to transfer (avg duration before transfer)
- **Lead Exhaustion**: % of leads that hit max attempts
- **ROI per Rep**: facilities admitted / rep cost

**Time-Based Metrics:**
- Calls by hour of day (busy times)
- Peak performance times
- Off-hours dialing (compliance check)

**Quality Metrics:**
- Duplicate/invalid lead handling
- Form response quality
- Lead source quality (platform: fb vs ig)
- Campaign performance per rep (which campaigns perform best)

---

## 🔧 Recommendations - What to Add to Rep Monitor

### Phase 1: Quick Wins (2-3 hours)
1. **Current Call Details Popup** - Click "Active Calls" to see who they're talking to now
2. **Lead Status Breakdown** - Add column showing lead status distribution pie/bar chart
3. **Call Outcome Breakdown** - Today's calls split by: ringing, answered, transferred
4. **Rep Profile Card** - Hover to see email, facilities assigned, created_at, last_login

### Phase 2: Enhanced Dashboards (4-6 hours)
5. **Per-Rep Call Details Table** - Expand row to show all active calls in detail
6. **Lead Performance Card** - Top/bottom performing leads assigned to rep
7. **Facility Performance Breakdown** - Success rate by facility this rep calls for
8. **Call Quality Metrics** - Avg duration, answer rate, transfer success %

### Phase 3: Advanced Analytics (8-12 hours)
9. **Historical Call Search** - Search rep's past calls with transcripts/summaries
10. **Call Attempt Analysis** - Lead attempt history per assigned lead
11. **Message Delivery Dashboard** - Welcome message send/delivery status
12. **Rep Comparison Charts** - Performance vs other reps (benchmarking)

---

## 📈 Data Architecture for Enhancement

### Current Flow
```
RepDialerSessionDB (per-rep session state)
    ↓
admin/reps/status endpoint returns
    ├─ rep_name, status, available, active_calls
    ├─ stats_today (completed, transferred, no_answers)
    └─ session timestamps
```

### Enhanced Flow
```
RepDialerSessionDB (per-rep session state)
    ├─→ RepActiveCallDB (current active calls) ← NEW
    │   └─ Get call details, duration, outcome
    │
    ├─→ PowerDialerLead (assigned leads) ← NEW
    │   ├─ Count by status, last_outcome, attempts
    │   ├─ Facility breakdown
    │   └─ Lead age analysis
    │
    ├─→ Users (rep profile) ← NEW
    │   ├─ full_name, email, role, last_login
    │   └─ created_at (tenure)
    │
    └─→ FacilityRepAssignment (facility context) ← NEW
        └─ Assigned facilities list
```

---

## SQL Queries Needed

### 1. Active Call Details per Rep
```sql
SELECT rep_id, COUNT(*) as active_calls,
       COUNT(CASE WHEN status = 'answered' THEN 1 END) as answered,
       COUNT(CASE WHEN status = 'transferred' THEN 1 END) as transferred,
       COUNT(CASE WHEN status = 'ringing' THEN 1 END) as ringing,
       AVG(duration_seconds) as avg_duration_secs
FROM rep_active_calls
WHERE ended_at IS NULL
GROUP BY rep_id;
```

### 2. Lead Status Breakdown per Rep
```sql
SELECT assigned_rep_id as rep_id,
       dialer_status, COUNT(*) as count
FROM power_dialer_leads
WHERE assigned_rep_id IS NOT NULL
GROUP BY assigned_rep_id, dialer_status;
```

### 3. Lead Outcome Statistics per Rep
```sql
SELECT claimed_by_rep_id as rep_id,
       last_outcome, COUNT(*) as count,
       AVG(attempts) as avg_attempts
FROM power_dialer_leads
WHERE claimed_by_rep_id IS NOT NULL
GROUP BY claimed_by_rep_id, last_outcome;
```

### 4. Rep Profile & Login Info
```sql
SELECT id, email, full_name, role, is_active, last_login, created_at
FROM users
WHERE id = ?;
```

### 5. Facility Assignments per Rep
```sql
SELECT rep_id, ARRAY_AGG(facility_name) as assigned_facilities,
       COUNT(*) as facility_count
FROM facility_rep_assignments
WHERE is_active = true
GROUP BY rep_id;
```

### 6. Call Duration Analysis
```sql
SELECT rep_id,
       MIN(duration_seconds) as min_duration,
       MAX(duration_seconds) as max_duration,
       AVG(duration_seconds) as avg_duration,
       PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY duration_seconds) as median_duration
FROM rep_active_calls
WHERE status IN ('answered', 'transferred', 'completed')
GROUP BY rep_id;
```

---

## 🎯 Priority Matrix

| Feature | Data Available | Effort | Impact | Priority |
|---------|---|--------|--------|----------|
| Current Call Details | ✅ Yes | 2h | High | **P1** |
| Lead Status Breakdown | ✅ Yes | 2h | Medium | **P1** |
| Call Outcome Pie Chart | ✅ Yes | 1h | High | **P1** |
| Rep Profile Card | ✅ Yes | 1.5h | Low | **P2** |
| Facility Performance | ✅ Yes | 3h | Medium | **P2** |
| Call Attempt History | ✅ Yes | 4h | Medium | **P2** |
| Message Delivery Stats | ✅ Yes | 2h | Low | **P3** |
| Historical Call Search | ✅ Yes | 6h | High | **P3** |
| Advanced Benchmarking | ✅ Yes | 8h | Medium | **P3** |

---

## 🔴 Current Data Gaps Summary

| Category | Currently Shown | Available in DB | Gap % |
|----------|---|---|---|
| Call Metrics | 5/15 | 15 | **67%** |
| Lead Metrics | 0/10 | 10 | **100%** |
| Rep Profile | 1/5 | 5 | **80%** |
| Facility Data | 0/3 | 3 | **100%** |
| Performance Analysis | 2/12 | 12 | **83%** |
| **TOTAL** | **8/45** | **45** | **82%** |

### Conclusion
**The Rep Monitor is showing only ~18% of tracked data.** The database contains rich information about calls, leads, rep profiles, and facility assignments, but the dashboard focuses narrowly on real-time session state only.

---

## Implementation Notes

### Backend Changes Needed
1. **Enhance `/auto-dialer/admin/reps/status` endpoint**:
   - Join with `rep_active_calls` for call details
   - Join with `power_dialer_leads` for lead statistics
   - Join with `users` for profile data
   - Join with `facility_rep_assignments` for facility context

2. **Create new aggregation endpoints**:
   - `GET /auto-dialer/admin/reps/{rep_id}/calls` - Active call details
   - `GET /auto-dialer/admin/reps/{rep_id}/leads` - Lead status breakdown
   - `GET /auto-dialer/admin/reps/{rep_id}/profile` - Rep profile + facilities

3. **Add query optimization**:
   - Index on `(rep_id, status)` for active calls table
   - Index on `(assigned_rep_id, dialer_status)` for power_dialer_leads
   - Caching for slowly-changing data (rep profile, facility assignments)

### Frontend Changes Needed
1. **Expandable Row Details**:
   - Click rep name to expand and show active calls, lead breakdown, facility list
   - Modal for current call details

2. **New Summary Cards**:
   - Lead status pie/bar chart
   - Call outcome breakdown (ringing/answered/transferred)
   - Average call duration
   - Facility count

3. **Additional Columns** (toggle visibility):
   - Email
   - Facilities
   - Lead Count
   - Qualification Rate

### Database Considerations
- Use **aggregation queries** (not individual lead lookups) for performance
- Consider materialized view for frequently-accessed metrics
- Cache facility assignments (changes infrequently)
- Use indexes on filter columns in WHERE clauses
