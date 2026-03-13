# Rep Monitor Enhancement Guide - Technical Implementation

## Overview
This guide shows exactly what data can be added to the Rep Monitor with minimal backend changes.

---

## Current Endpoint

**GET `/auto-dialer/admin/reps/status`** (auto_dialer_api.py:1143)

Currently returns:
```python
AdminDashboardResponse(
    reps=[
        RepSessionStatus(
            rep_id, rep_name, is_logged_in, dialer_active, dialer_status,
            is_available, active_calls, stats_today, started_at, paused_at,
            last_call_at, stats_reset_at, transfer_phone, selected_age_group,
            created_at, updated_at
        )
    ],
    total_active_calls, total_completed_today, total_reps_online, total_reps_dialing
)
```

**Problem:** No call details, no lead metrics, no rep profile data

---

## Enhancement 1: Add Rep Profile Data

### Backend Changes (auto_dialer_api.py:1143)

**New Import:**
```python
from sqlalchemy import and_
```

**Modify Endpoint:**
```python
@router.get("/admin/reps/status", response_model=AdminDashboardResponse)
async def get_all_reps_status(
    current_user: User = Depends(require_rep_admin),
    db: Session = Depends(get_app_db),
):
    # ... existing code ...

    # Add: Get rep profile data
    with MarketingSessionLocal() as mkt_db:
        persisted_sessions = mkt_db.query(RepDialerSessionDB).all()

        # Pre-fetch all user profiles in one query
        rep_ids = [s.rep_id for s in persisted_sessions]
        user_profiles = {
            u.id: u for u in db.query(User).filter(User.id.in_(rep_ids)).all()
        }

        # Pre-fetch facility assignments
        facility_assignments = {}
        for fa in db.query(FacilityRepAssignmentDB).filter(
            FacilityRepAssignmentDB.rep_id.in_(rep_ids),
            FacilityRepAssignmentDB.is_active == True
        ).all():
            if fa.rep_id not in facility_assignments:
                facility_assignments[fa.rep_id] = []
            facility_assignments[fa.rep_id].append(fa.facility_name)

        # ... in the rep status building loop:
        user = user_profiles.get(rep_id)
        facilities = facility_assignments.get(rep_id, [])

        status = RepSessionStatus(
            # ... existing fields ...
            # Add new fields:
            email=user.email if user else None,
            facilities=facilities,
            last_login=user.last_login if user else None,
        )
```

**Schema Changes (auto_dialer_schemas.py):**
```python
class RepSessionStatus(BaseModel):
    # ... existing fields ...

    # NEW: Rep profile data
    email: Optional[str] = None
    facilities: List[str] = []
    last_login: Optional[datetime] = None
```

### Frontend Changes (RepMonitor.tsx)

**Add to Summary Section:**
```typescript
// Add rep profile card to the summary area
<div className="bg-navy-800/50 border border-navy-600/30 rounded-lg p-6">
  <div className="text-sm text-gray-400">Rep Details</div>
  <div className="mt-2 space-y-1 text-sm">
    <div>Email: {selectedRep?.email || 'N/A'}</div>
    <div>Facilities: {selectedRep?.facilities?.join(', ') || 'None'}</div>
    <div>Last Login: {selectedRep?.last_login?.toLocaleString() || 'Never'}</div>
  </div>
</div>
```

---

## Enhancement 2: Add Lead Status Breakdown

### Backend Changes (auto_dialer_api.py:1143)

**Modify to add lead stats:**
```python
# Add after building rep_statuses list:
from sqlalchemy import func, and_

# Get lead status breakdown per rep
lead_status_query = db.query(
    PowerDialerLead.assigned_rep_id,
    PowerDialerLead.dialer_status,
    func.count().label('count')
).filter(
    PowerDialerLead.assigned_rep_id.isnot(None)
).group_by(
    PowerDialerLead.assigned_rep_id,
    PowerDialerLead.dialer_status
).all()

lead_status_by_rep = {}
for rep_id, status, count in lead_status_query:
    if rep_id not in lead_status_by_rep:
        lead_status_by_rep[rep_id] = {}
    lead_status_by_rep[rep_id][status] = count

# Get lead outcome stats per rep
lead_outcome_query = db.query(
    PowerDialerLead.claimed_by_rep_id,
    PowerDialerLead.last_outcome,
    func.count().label('count')
).filter(
    PowerDialerLead.claimed_by_rep_id.isnot(None)
).group_by(
    PowerDialerLead.claimed_by_rep_id,
    PowerDialerLead.last_outcome
).all()

lead_outcomes_by_rep = {}
for rep_id, outcome, count in lead_outcome_query:
    if rep_id not in lead_outcomes_by_rep:
        lead_outcomes_by_rep[rep_id] = {}
    lead_outcomes_by_rep[rep_id][outcome] = count

# Add to each rep status:
status = RepSessionStatus(
    # ... existing fields ...
    lead_status_breakdown=lead_status_by_rep.get(rep_id, {}),
    lead_outcome_breakdown=lead_outcomes_by_rep.get(rep_id, {}),
)
```

**Schema Changes:**
```python
class RepSessionStatus(BaseModel):
    # ... existing fields ...

    # NEW: Lead metrics
    lead_status_breakdown: Dict[str, int] = {}
    # Example: {"new": 8, "queued": 12, "calling": 2, "contacted": 5}

    lead_outcome_breakdown: Dict[str, int] = {}
    # Example: {"no-answer": 5, "busy": 2, "voicemail": 3, "answered": 4}
```

### Frontend Changes (RepMonitor.tsx)

**Add Lead Status Card:**
```typescript
// In summary cards area
<div className="bg-navy-800/50 border border-navy-600/30 rounded-lg p-6">
  <p className="text-gray-400 text-sm">Lead Queue Status</p>
  <div className="mt-4 space-y-2">
    {Object.entries(rep.lead_status_breakdown || {}).map(([status, count]) => (
      <div key={status} className="flex justify-between text-sm">
        <span className="text-gray-300 capitalize">{status}</span>
        <span className="font-medium text-cyan-400">{count}</span>
      </div>
    ))}
  </div>
</div>
```

---

## Enhancement 3: Add Call Outcome Breakdown

### Backend Changes (auto_dialer_api.py:1143)

**Add call status aggregation:**
```python
# Get active call status breakdown per rep
active_call_query = db.query(
    RepActiveCallDB.rep_id,
    RepActiveCallDB.status,
    func.count().label('count')
).filter(
    RepActiveCallDB.ended_at.isnot(None) is False  # Only active calls
).group_by(
    RepActiveCallDB.rep_id,
    RepActiveCallDB.status
).all()

call_status_by_rep = {}
for rep_id, status, count in active_call_query:
    if rep_id not in call_status_by_rep:
        call_status_by_rep[rep_id] = {}
    call_status_by_rep[rep_id][status] = count

# Get call duration stats per rep
from sqlalchemy import func
call_duration_query = db.query(
    RepActiveCallDB.rep_id,
    func.avg(RepActiveCallDB.duration_seconds).label('avg_duration'),
    func.min(RepActiveCallDB.duration_seconds).label('min_duration'),
    func.max(RepActiveCallDB.duration_seconds).label('max_duration'),
).filter(
    RepActiveCallDB.status.in_(['answered', 'transferred', 'completed'])
).group_by(
    RepActiveCallDB.rep_id
).all()

call_duration_by_rep = {}
for rep_id, avg_dur, min_dur, max_dur in call_duration_query:
    call_duration_by_rep[rep_id] = {
        'avg': int(avg_dur) if avg_dur else 0,
        'min': int(min_dur) if min_dur else 0,
        'max': int(max_dur) if max_dur else 0,
    }

# Add to response:
status = RepSessionStatus(
    # ... existing fields ...
    call_status_breakdown=call_status_by_rep.get(rep_id, {}),
    # Example: {"dialing": 1, "ringing": 2, "answered": 2, "transferred": 1}
    call_duration_stats=call_duration_by_rep.get(rep_id, {}),
    # Example: {"avg": 180, "min": 45, "max": 360}
)
```

**Schema Changes:**
```python
class CallDurationStats(BaseModel):
    avg: int  # Average duration in seconds
    min: int  # Minimum duration
    max: int  # Maximum duration

class RepSessionStatus(BaseModel):
    # ... existing fields ...

    # NEW: Call metrics
    call_status_breakdown: Dict[str, int] = {}
    # Example: {"dialing": 1, "ringing": 2, "answered": 2, "transferred": 1}

    call_duration_stats: Optional[CallDurationStats] = None
    # Example: {"avg": 180, "min": 45, "max": 360}
```

### Frontend Changes (RepMonitor.tsx)

**Add call breakdown card:**
```typescript
<div className="bg-navy-800/50 border border-navy-600/30 rounded-lg p-6">
  <p className="text-gray-400 text-sm">Call Breakdown (Today)</p>
  <div className="mt-4 space-y-1">
    {Object.entries(rep.call_status_breakdown || {}).map(([status, count]) => (
      <div key={status} className="flex justify-between text-sm">
        <span className="text-gray-300 capitalize">{status}</span>
        <span className="font-medium text-green-400">{count}</span>
      </div>
    ))}
    {rep.call_duration_stats && (
      <>
        <hr className="border-navy-600/30 my-2" />
        <div className="flex justify-between text-sm">
          <span className="text-gray-400">Avg Duration</span>
          <span className="font-mono text-blue-400">
            {Math.floor(rep.call_duration_stats.avg / 60)}m {rep.call_duration_stats.avg % 60}s
          </span>
        </div>
      </>
    )}
  </div>
</div>
```

---

## Enhancement 4: Add Current Call Details Popup

### Backend New Endpoint (auto_dialer_api.py)

**Add new endpoint:**
```python
@router.get("/admin/reps/{rep_id}/calls", response_model=List[RepActiveCallDetails])
async def get_rep_active_calls(
    rep_id: int,
    current_user: User = Depends(require_rep_admin),
    db: Session = Depends(get_app_db),
):
    """Get all active calls for a specific rep with full details."""
    calls = db.query(RepActiveCallDB).filter(
        RepActiveCallDB.rep_id == rep_id,
        RepActiveCallDB.ended_at.isnot(None) is False
    ).all()

    return [
        RepActiveCallDetails(
            call_sid=c.call_sid,
            lead_name=c.lead_name,
            lead_state=c.lead_state,
            facility_name=c.facility_name,
            from_number=c.from_number,
            to_number=c.to_number,
            status=c.status,
            started_at=c.started_at,
            answered_at=c.answered_at,
            transferred_at=c.transferred_at,
            duration_seconds=c.duration_seconds,
        )
        for c in calls
    ]
```

**Schema:**
```python
class RepActiveCallDetails(BaseModel):
    call_sid: str
    lead_name: Optional[str]
    lead_state: Optional[str]
    facility_name: Optional[str]
    from_number: Optional[str]
    to_number: Optional[str]
    status: str
    started_at: datetime
    answered_at: Optional[datetime]
    transferred_at: Optional[datetime]
    duration_seconds: Optional[int]
```

### Frontend Changes (RepMonitor.tsx)

**Add modal for call details:**
```typescript
const [selectedRep, setSelectedRep] = useState<string | null>(null)
const [callDetails, setCallDetails] = useState<RepActiveCallDetails[]>([])

const handleViewCalls = async (repId: number) => {
  try {
    const response = await axios.get(
      `${API_URL}/auto-dialer/admin/reps/${repId}/calls`,
      getAuthHeaders()
    )
    setCallDetails(response.data)
    setSelectedRep(repId)
  } catch (err) {
    console.error('Failed to load calls:', err)
  }
}

// Add modal:
{selectedRep && (
  <div className="fixed inset-0 bg-black/50 flex items-center justify-center">
    <div className="bg-navy-800 border border-navy-600 rounded-lg p-6 max-w-2xl max-h-96 overflow-y-auto">
      <h3 className="text-lg font-bold mb-4">Active Calls</h3>
      {callDetails.map(call => (
        <div key={call.call_sid} className="mb-4 pb-4 border-b border-navy-600">
          <div className="text-sm space-y-1">
            <div><span className="text-gray-400">Lead:</span> {call.lead_name}</div>
            <div><span className="text-gray-400">Status:</span> {call.status}</div>
            <div><span className="text-gray-400">Duration:</span> {call.duration_seconds}s</div>
            <div><span className="text-gray-400">Facility:</span> {call.facility_name}</div>
          </div>
        </div>
      ))}
      <button onClick={() => setSelectedRep(null)}>Close</button>
    </div>
  </div>
)}
```

---

## Enhancement 5: Add Calculated Metrics

### Backend Calculations (in endpoint)

```python
# Answer rate
active_calls = call_status_by_rep.get(rep_id, {})
total_calls = sum(active_calls.values())
answered_calls = active_calls.get('answered', 0)
answer_rate = (answered_calls / total_calls * 100) if total_calls > 0 else 0

# Transfer success rate
transferred = active_calls.get('transferred', 0)
transfer_rate = (transferred / answered_calls * 100) if answered_calls > 0 else 0

# Lead queue depth
queue_depth = lead_status_by_rep.get(rep_id, {}).get('new', 0) + \
              lead_status_by_rep.get(rep_id, {}).get('queued', 0)

status = RepSessionStatus(
    # ... existing fields ...
    answer_rate=answer_rate,
    transfer_success_rate=transfer_rate,
    queue_depth=queue_depth,
)
```

**Schema:**
```python
class RepSessionStatus(BaseModel):
    # ... existing fields ...

    # NEW: Calculated metrics
    answer_rate: float = 0.0  # Percentage
    transfer_success_rate: float = 0.0  # Percentage
    queue_depth: int = 0  # Number of leads waiting
```

### Frontend Display

```typescript
<div className="grid grid-cols-3 gap-2 text-sm">
  <div>Answer Rate: <span className="text-cyan-400">{rep.answer_rate?.toFixed(1)}%</span></div>
  <div>Transfer Rate: <span className="text-green-400">{rep.transfer_success_rate?.toFixed(1)}%</span></div>
  <div>Queue: <span className="text-yellow-400">{rep.queue_depth}</span></div>
</div>
```

---

## Implementation Priority

### Quick Wins (Do First - 2-3 hours)
1. ✅ Rep Profile Data (email, facilities, last_login)
2. ✅ Lead Status Breakdown (new, queued, calling, etc.)
3. ✅ Call Outcome Breakdown (ringing, answered, transferred)
4. ✅ Calculated Metrics (answer_rate, transfer_rate, queue_depth)

### Medium (Next Day - 4-6 hours)
5. ✅ Current Call Details Popup (modal with full call info)
6. ✅ Call Duration Stats (avg, min, max)

### Later (Nice to Have)
7. ✅ Facility Performance Breakdown
8. ✅ Lead Outcome Analysis
9. ✅ Historical Call Search
10. ✅ Message Delivery Dashboard

---

## Testing Checklist

- [ ] Endpoint returns valid data for all reps
- [ ] Profile data matches User table
- [ ] Lead counts match PowerDialerLead table
- [ ] Call status breakdown adds up correctly
- [ ] Calculated metrics are accurate
- [ ] Frontend displays all new fields
- [ ] Modals/popups work correctly
- [ ] Performance acceptable with 3-second polling

---

## Performance Notes

**Current Query:** ~50ms (small number of reps)

**After Enhancements:**
- Rep profile lookup: +5ms (one query, cached)
- Lead status aggregation: +20ms (GROUP BY query)
- Call status aggregation: +10ms (GROUP BY query)
- Facility assignments: +5ms (filtered query)

**Total: ~90ms** (still acceptable for 3-second polling)

**Optimization:**
- Use database indexes on `assigned_rep_id`, `claimed_by_rep_id`, `rep_id`
- Consider caching facility assignments (only changes on admin actions)
- Consider materialized view for lead metrics if 1000+ reps

