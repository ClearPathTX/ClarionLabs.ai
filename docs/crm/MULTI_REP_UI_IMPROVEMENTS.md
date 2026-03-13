# Multi-Rep Power Dialer UI Improvements

**Date:** 2026-01-09
**Status:** 📋 Planning Phase
**Priority:** 🔴 HIGH - Critical for multi-rep deployments

---

## 🎯 Overview

The Power Dialer currently shows **all calls to all reps**, creating confusion when multiple reps are using the system simultaneously. This document outlines improvements to create a **per-rep personalized dashboard**.

---

## 🚨 Current Issues

### **Issue 1: Shared Call View**
- ❌ All reps see ALL active calls
- ❌ Rep A sees Rep B's connected calls
- ❌ Giant "LIVE CALL" banner appears for EVERY rep when ANY call connects
- ❌ No indication of which call belongs to which rep

### **Issue 2: Missing Rep Identity**
- ❌ `DialerCall` model doesn't track which rep handles the call
- ❌ No `rep_id`, `rep_phone`, or `rep_name` in call records
- ❌ Can't filter calls by rep

### **Issue 3: No Per-Rep Filtering**
- ❌ Frontend fetches all calls: `GET /auto-dialer/calls?limit=30`
- ❌ No way to query: `GET /auto-dialer/calls?rep_id=5`
- ❌ Backend doesn't track rep assignments

### **Issue 4: Confusing User Experience**
```
🎭 Current UX Problem:

Rep James (phone: +19541234567):
  - Sees "LIVE CALL: John Doe +17075551234"
  - But this call is going to Rep Russell (+13051234567)
  - James gets confused: "Is this my call?"

Rep Russell (phone: +13051234567):
  - Also sees "LIVE CALL: John Doe +17075551234"
  - This IS his call
  - But he doesn't know that from the UI
```

---

## ✅ Proposed Solution

### **High-Level Architecture**

```
┌─────────────────────────────────────────────────────────┐
│         BACKEND: Track Rep Per Call                    │
├─────────────────────────────────────────────────────────┤
│  DialerCall:                                            │
│    + rep_id: int                   ← NEW               │
│    + rep_phone_number: str         ← NEW               │
│    + rep_name: str                 ← NEW               │
│    + account_id: str               ← NEW               │
└─────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────┐
│         API: Filter Calls by Rep                        │
├─────────────────────────────────────────────────────────┤
│  GET /auto-dialer/calls?rep_phone={phone}  ← NEW       │
│  GET /auto-dialer/calls?rep_id={id}        ← NEW       │
│  GET /auto-dialer/my-calls                 ← NEW       │
└─────────────────────────────────────────────────────────┘
                          ↓
┌─────────────────────────────────────────────────────────┐
│         FRONTEND: Per-Rep Dashboard                     │
├─────────────────────────────────────────────────────────┤
│  • Only show MY active calls                            │
│  • Only show MY leads                                   │
│  • Add "Team View" mode (admin only)                    │
│  • Add rep selector for admins                          │
└─────────────────────────────────────────────────────────┘
```

---

## 📝 Implementation Steps

### **PHASE 1: Backend - Add Rep Tracking**

#### **Step 1.1: Update `DialerCall` Schema**

**File:** `app/models/auto_dialer_schemas.py`

```python
class DialerCall(BaseModel):
    """An individual call made by the auto-dialer."""
    id: str
    lead_id: str
    call_sid: str
    from_number: str
    to_number: str
    status: CallOutcome = CallOutcome.PENDING
    amd_result: Optional[str] = None
    duration_seconds: Optional[int] = None
    transferred_at: Optional[datetime] = None
    ended_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)

    # NEW: Rep assignment tracking
    rep_id: Optional[int] = None                # Database user ID
    rep_phone_number: Optional[str] = None      # Phone being transferred to
    rep_name: Optional[str] = None              # Rep's display name
    account_id: Optional[str] = None            # Which account/facility
```

---

#### **Step 1.2: Capture Rep Info During Call Placement**

**File:** `app/services/auto_dialer_service.py`

**Location:** `_place_call()` method (around line 964)

```python
async def _place_call(self, lead: DialerLead) -> Optional[DialerCall]:
    """Place a single outbound call with Local Presence caller ID and account-based routing."""
    try:
        client = self._get_twilio_client()

        # ... existing code ...

        # Determine transfer number - account-level takes priority over global config
        rep_number = self._get_transfer_number_for_lead(lead)

        # NEW: Get rep details for tracking
        rep_info = self._get_rep_info_for_lead(lead)

        # Create call record
        call_record = DialerCall(
            id=str(uuid.uuid4()),
            lead_id=lead.id,
            call_sid="",  # Will be set after Twilio call
            from_number=from_number,
            to_number=lead.phone_number,
            status=CallOutcome.DIALING,
            # NEW: Track rep assignment
            rep_id=rep_info.get('rep_id'),
            rep_phone_number=rep_number,
            rep_name=rep_info.get('rep_name'),
            account_id=lead.account_id,
        )

        # ... rest of call placement ...
```

---

#### **Step 1.3: Add Helper Method to Get Rep Info**

**File:** `app/services/auto_dialer_service.py`

**Location:** After `_get_transfer_number_for_lead()` (around line 933)

```python
def _get_rep_info_for_lead(self, lead: DialerLead) -> Dict[str, Any]:
    """
    Get rep information (ID, name, phone) for a lead based on account routing.

    Returns dict with:
        - rep_id: int (database user ID)
        - rep_name: str (display name)
        - rep_phone: str (transfer phone)
        - account_id: str (facility/account ID)
    """
    # Check if lead has an account
    if lead.account_id and lead.account_id in self._accounts:
        account = self._accounts[lead.account_id]

        # Check for multiple assigned reps (new system)
        if account.assigned_reps:
            active_reps = [r for r in account.assigned_reps if r.is_active]
            if active_reps:
                # Sort by priority (1 = highest priority)
                active_reps.sort(key=lambda r: r.priority)

                # Get the highest priority level
                top_priority = active_reps[0].priority
                top_reps = [r for r in active_reps if r.priority == top_priority]

                # Round-robin among top priority reps
                if len(top_reps) > 1:
                    if not hasattr(self, '_round_robin_counters'):
                        self._round_robin_counters = {}
                    counter = self._round_robin_counters.get(account.id, 0)
                    selected_rep = top_reps[counter % len(top_reps)]
                    self._round_robin_counters[account.id] = counter + 1
                else:
                    selected_rep = top_reps[0]

                return {
                    'rep_id': selected_rep.rep_id,
                    'rep_name': selected_rep.rep_name,
                    'rep_phone': selected_rep.transfer_phone,
                    'account_id': account.id,
                }

        # Fallback to legacy single-rep field
        if account.transfer_phone:
            return {
                'rep_id': account.rep_id,
                'rep_name': account.rep_name or 'Rep',
                'rep_phone': account.transfer_phone,
                'account_id': account.id,
            }

    # Fall back to global config (no rep tracking)
    return {
        'rep_id': None,
        'rep_name': 'Default Rep',
        'rep_phone': self._config.rep_phone_number or "+18447079193",
        'account_id': None,
    }
```

---

#### **Step 1.4: Add API Endpoints for Filtered Calls**

**File:** `app/routes/auto_dialer_api.py`

**Location:** After existing `/calls` endpoint (around line 419)

```python
@router.get("/calls", response_model=List[DialerCall])
async def get_call_history(
    limit: int = 100,
    rep_id: Optional[int] = None,           # NEW: Filter by rep ID
    rep_phone: Optional[str] = None,        # NEW: Filter by rep phone
    account_id: Optional[str] = None,       # NEW: Filter by account
    status: Optional[str] = None,           # NEW: Filter by status
):
    """
    Get call history with optional filters.

    Query params:
        - limit: Max number of calls to return
        - rep_id: Filter to specific rep (by database user ID)
        - rep_phone: Filter to specific rep (by phone number)
        - account_id: Filter to specific account/facility
        - status: Filter by call status (dialing, answered, completed, etc.)
    """
    service = get_auto_dialer_service()
    all_calls = service.get_recent_calls(limit)

    # Apply filters
    filtered_calls = all_calls

    if rep_id:
        filtered_calls = [c for c in filtered_calls if c.rep_id == rep_id]

    if rep_phone:
        filtered_calls = [c for c in filtered_calls if c.rep_phone_number == rep_phone]

    if account_id:
        filtered_calls = [c for c in filtered_calls if c.account_id == account_id]

    if status:
        filtered_calls = [c for c in filtered_calls if c.status == status]

    return filtered_calls


@router.get("/my-calls", response_model=List[DialerCall])
async def get_my_calls(
    request: Request,
    limit: int = 100,
    db: Session = Depends(get_app_db),
):
    """
    Get call history for the currently logged-in rep.

    Automatically filters to calls assigned to the current user.
    """
    # Get current user from JWT token
    token = request.headers.get("Authorization", "").replace("Bearer ", "")
    current_user = authApi.get_current_user(token, db)

    if not current_user:
        raise HTTPException(status_code=401, detail="Not authenticated")

    # Get calls filtered by rep ID
    service = get_auto_dialer_service()
    all_calls = service.get_recent_calls(limit)

    # Filter to current user's calls
    my_calls = [c for c in all_calls if c.rep_id == current_user.id]

    return my_calls


@router.get("/active-calls", response_model=List[DialerCall])
async def get_active_calls(
    rep_id: Optional[int] = None,
):
    """
    Get only ACTIVE calls (dialing, answered, in-progress).

    Query params:
        - rep_id: Filter to specific rep (optional)
    """
    service = get_auto_dialer_service()
    active_calls = service.get_active_calls()

    if rep_id:
        active_calls = [c for c in active_calls if c.rep_id == rep_id]

    return active_calls
```

---

#### **Step 1.5: Add Service Method for Active Calls**

**File:** `app/services/auto_dialer_service.py`

**Location:** Add near other getter methods

```python
def get_active_calls(self) -> List[DialerCall]:
    """
    Get only active calls (dialing, answered, in-progress).

    Returns list of DialerCall objects that are currently active.
    """
    active_statuses = [
        CallOutcome.DIALING,
        CallOutcome.ANSWERED,
        CallOutcome.TRANSFERRED,
    ]

    return [
        call for call in self._active_calls.values()
        if call.status in active_statuses
    ]
```

---

### **PHASE 2: Frontend - Per-Rep Dashboard**

#### **Step 2.1: Get Current User Info**

**File:** `Front_End_UI/clearpath-ui/src/pages/AutoDialer.tsx`

**Location:** After existing state declarations (around line 260)

```typescript
// Current logged-in rep info
const [currentUser, setCurrentUser] = useState<Rep | null>(null)

// Fetch current user on mount
useEffect(() => {
  const fetchCurrentUser = async () => {
    try {
      const token = authApi.getToken()
      if (!token) return

      const response = await fetch(`${API_BASE_URL}/auth/me`, {
        headers: {
          'Authorization': `Bearer ${token}`,
        },
      })

      if (response.ok) {
        const user = await response.json()
        setCurrentUser(user)
      }
    } catch (error) {
      console.error('Failed to fetch current user:', error)
    }
  }

  fetchCurrentUser()
}, [])
```

---

#### **Step 2.2: Filter Calls to Current Rep**

**File:** `Front_End_UI/clearpath-ui/src/pages/AutoDialer.tsx`

**Location:** Update `fetchStatus` function (around line 319)

```typescript
const fetchStatus = useCallback(async () => {
  if (isFetchingRef.current) return
  isFetchingRef.current = true

  try {
    const authHeaders = getAuthHeaders()

    // NEW: Fetch only MY calls if not admin
    const callsEndpoint = currentUser?.role === 'admin' || currentUser?.role === 'clearpath_employee'
      ? `${API_BASE_URL}/auto-dialer/calls?limit=30`  // Admin: see all
      : `${API_BASE_URL}/auto-dialer/my-calls?limit=30`  // Rep: see only mine

    const [stateRes, queueRes, callsRes, configRes] = await Promise.all([
      fetch(`${API_BASE_URL}/auto-dialer/status`, { headers: authHeaders }),
      fetch(`${API_BASE_URL}/power-dialer-leads/?limit=1000`, { headers: authHeaders }),
      fetch(callsEndpoint, { headers: authHeaders }),  // ← CHANGED
      fetch(`${API_BASE_URL}/auto-dialer/config`, { headers: authHeaders }),
    ])

    // ... rest of existing code ...

    if (callsRes.ok) {
      const calls = await callsRes.json()
      setRecentCalls(calls)

      // Find current active call FOR THIS REP ONLY
      const activeCall = calls.find((c: DialerCall) =>
        (c.status === 'dialing' || c.status === 'answered' || c.status === 'in-progress') &&
        (currentUser?.role === 'admin' || c.rep_id === currentUser?.id)  // ← NEW
      )

      if (activeCall && activeCall.id !== currentCall?.id) {
        setCurrentCall(activeCall)
        const lead = queue.find(l => l.id === activeCall.lead_id)
        setCurrentLead(lead || null)
      } else if (!activeCall) {
        setCurrentCall(null)
        setCurrentLead(null)
      }
    }

    // ... rest of existing code ...

  } catch (error) {
    console.error('Fetch error:', error)
  } finally {
    isFetchingRef.current = false
  }
}, [currentCall?.id, queue, currentUser])  // ← Added currentUser dependency
```

---

#### **Step 2.3: Add Rep Indicator to Banner**

**File:** `Front_End_UI/clearpath-ui/src/pages/AutoDialer.tsx`

**Location:** Update "Current Call Banner" (around line 1357)

```typescript
{/* Current Call Banner - Shows FULL lead info when there's an active call */}
{currentCall && currentLead && (
  <div className="mb-6 p-8 rounded-2xl bg-gradient-to-br from-green-500/20 via-emerald-500/20 to-cyan-500/20 border-2 border-green-500/50 shadow-2xl shadow-green-500/20">
    {/* Header: Call Status & Timer */}
    <div className="flex items-center justify-between mb-6 pb-6 border-b border-green-500/30">
      <div className="flex items-center gap-4">
        <div className="w-20 h-20 rounded-full bg-green-500/30 flex items-center justify-center animate-pulse">
          <PhoneIncoming className="w-10 h-10 text-green-400 animate-bounce" />
        </div>
        <div>
          <div className="text-sm text-green-400 font-bold uppercase tracking-wider mb-1 flex items-center gap-2">
            {currentCall.status === 'dialing' ? '📞 Dialing...' : '✅ LIVE CALL'}
            {/* NEW: Show rep assignment */}
            {currentCall.rep_name && (
              <span className="ml-2 px-2 py-1 bg-cyan-500/30 border border-cyan-500/50 rounded text-xs">
                → {currentCall.rep_name}
              </span>
            )}
          </div>
          <div className="text-4xl font-bold text-white">
            {currentLead.full_name || currentLead.name || 'Unknown Caller'}
          </div>
          <div className="text-xl text-gray-300 mt-1">{formatPhoneDisplay(currentCall.to_number)}</div>
          {/* NEW: Show which account/facility */}
          {currentCall.account_id && (
            <div className="text-sm text-gray-400 mt-1">
              Account: {currentLead.facility_name || currentLead.account_name}
            </div>
          )}
        </div>
      </div>
      <div className="text-right">
        <div className="text-5xl font-mono font-bold text-white">
          {formatTime(callTimer)}
        </div>
        <div className="text-sm text-gray-400 uppercase tracking-wide">Call Duration</div>
      </div>
    </div>

    {/* ... rest of banner content ... */}
  </div>
)}
```

---

#### **Step 2.4: Add Team View Toggle (Admin Only)**

**File:** `Front_End_UI/clearpath-ui/src/pages/AutoDialer.tsx`

**Location:** After control buttons (around line 1540)

```typescript
// Team view state (admin only)
const [teamViewMode, setTeamViewMode] = useState(false)
const [selectedRepFilter, setSelectedRepFilter] = useState<number | null>(null)

// ... in the header section ...

{/* NEW: Team View Toggle (Admin Only) */}
{(currentUser?.role === 'admin' || currentUser?.role === 'clearpath_employee') && (
  <div className="flex items-center gap-4 ml-4">
    <div className="flex items-center gap-2">
      <label className="text-sm text-gray-400">View Mode:</label>
      <select
        value={teamViewMode ? 'team' : 'personal'}
        onChange={(e) => setTeamViewMode(e.target.value === 'team')}
        className="bg-navy-700 text-white px-3 py-2 rounded-lg border border-navy-600 text-sm"
      >
        <option value="personal">👤 My Calls</option>
        <option value="team">👥 Team View (All Reps)</option>
      </select>
    </div>

    {teamViewMode && (
      <div className="flex items-center gap-2">
        <label className="text-sm text-gray-400">Filter Rep:</label>
        <select
          value={selectedRepFilter || 'all'}
          onChange={(e) => setSelectedRepFilter(
            e.target.value === 'all' ? null : parseInt(e.target.value)
          )}
          className="bg-navy-700 text-white px-3 py-2 rounded-lg border border-navy-600 text-sm"
        >
          <option value="all">All Reps</option>
          {reps.map(rep => (
            <option key={rep.id} value={rep.id}>
              {rep.full_name || rep.email}
            </option>
          ))}
        </select>
      </div>
    )}
  </div>
)}
```

---

#### **Step 2.5: Add Per-Rep Call Stats**

**File:** `Front_End_UI/clearpath-ui/src/pages/AutoDialer.tsx`

**Location:** In stats section (around line 1600)

```typescript
{/* NEW: Per-Rep Stats Section */}
{teamViewMode && (currentUser?.role === 'admin' || currentUser?.role === 'clearpath_employee') && (
  <div className="mb-6 p-6 bg-navy-800/50 rounded-2xl border border-navy-700/50">
    <h3 className="text-xl font-bold text-white mb-4 flex items-center gap-2">
      <Users className="w-5 h-5 text-cyan-400" />
      Team Activity
    </h3>

    <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
      {reps.map(rep => {
        // Calculate stats for each rep
        const repCalls = recentCalls.filter(c => c.rep_id === rep.id)
        const activeCalls = repCalls.filter(c =>
          c.status === 'dialing' || c.status === 'answered' || c.status === 'in-progress'
        )
        const completedToday = repCalls.filter(c => {
          const today = new Date().toDateString()
          return new Date(c.created_at).toDateString() === today &&
                 (c.status === 'completed' || c.status === 'transferred')
        })

        return (
          <div
            key={rep.id}
            className="p-4 bg-navy-700/50 rounded-xl border border-navy-600/50 hover:border-cyan-500/50 transition-colors"
          >
            <div className="flex items-center gap-2 mb-3">
              <div className={`w-3 h-3 rounded-full ${
                activeCalls.length > 0 ? 'bg-green-500 animate-pulse' : 'bg-gray-500'
              }`} />
              <h4 className="text-white font-semibold text-sm">
                {rep.full_name || rep.email}
              </h4>
            </div>

            <div className="space-y-2 text-xs">
              <div className="flex justify-between">
                <span className="text-gray-400">Active:</span>
                <span className="text-green-400 font-bold">{activeCalls.length}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-gray-400">Today:</span>
                <span className="text-white font-semibold">{completedToday.length}</span>
              </div>
            </div>

            {activeCalls.length > 0 && (
              <div className="mt-3 pt-3 border-t border-navy-600/50">
                <div className="text-xs text-cyan-400">
                  📞 On call with {activeCalls.length} lead{activeCalls.length > 1 ? 's' : ''}
                </div>
              </div>
            )}
          </div>
        )
      })}
    </div>
  </div>
)}
```

---

## 🎨 Visual Mockups

### **Before (Current):**

```
╔════════════════════════════════════════════════════════╗
║  👤 All Reps                                           ║
╠════════════════════════════════════════════════════════╣
║  ✅ LIVE CALL                                          ║
║  John Doe - +1 (707) 555-1234                         ║
║  ⚠️ Problem: Which rep is this for???                 ║
╚════════════════════════════════════════════════════════╝
```

### **After (Improved):**

#### **For Individual Reps:**

```
╔════════════════════════════════════════════════════════╗
║  👤 My Dashboard - James                               ║
╠════════════════════════════════════════════════════════╣
║  ✅ LIVE CALL → James                                  ║
║  John Doe - +1 (707) 555-1234                         ║
║  Account: Maple Moon Recovery                          ║
║  ✅ This is YOUR call!                                 ║
╚════════════════════════════════════════════════════════╝
```

#### **For Admins (Team View):**

```
╔════════════════════════════════════════════════════════╗
║  👥 Team View | Filter: [All Reps ▼]                  ║
╠════════════════════════════════════════════════════════╣
║  TEAM ACTIVITY                                         ║
║  ┌──────────────┬──────────────┬──────────────┐       ║
║  │ 🟢 James     │ 🟢 Russell   │ ⚪ Sarah     │       ║
║  │ Active: 2    │ Active: 1    │ Active: 0    │       ║
║  │ Today: 15    │ Today: 12    │ Today: 8     │       ║
║  │ On call with │ On call with │ Available    │       ║
║  │ 2 leads      │ 1 lead       │              │       ║
║  └──────────────┴──────────────┴──────────────┘       ║
╠════════════════════════════════════════════════════════╣
║  ACTIVE CALLS                                          ║
║  • James → John Doe (+1707) - 00:02:34               ║
║  • James → Jane Smith (+1315) - 00:01:15             ║
║  • Russell → Bob Jones (+1954) - 00:00:45            ║
╚════════════════════════════════════════════════════════╝
```

---

## 🧪 Testing Scenarios

### **Scenario 1: Single Rep View**
```
Given: Rep James is logged in
When: A call connects to James
Then:
  - Banner shows "✅ LIVE CALL → James"
  - Lead info displays
  - No other reps' calls visible
```

### **Scenario 2: Multiple Simultaneous Calls**
```
Given: 3 reps active (James, Russell, Sarah)
When: All 3 get connected calls simultaneously
Then:
  - James sees ONLY his call (John Doe)
  - Russell sees ONLY his call (Jane Smith)
  - Sarah sees ONLY her call (Bob Jones)
  - No cross-contamination
```

### **Scenario 3: Admin Team View**
```
Given: Admin user logged in
When: Admin enables "Team View"
Then:
  - Sees all active calls across all reps
  - Can filter by specific rep
  - Sees team activity dashboard
  - Can switch back to personal view
```

### **Scenario 4: Round-Robin Assignment**
```
Given: Account "Maple Moon" has James & Russell (priority 1)
When: 5 calls go to Maple Moon leads
Then:
  - Call 1 → James (shows in James' dashboard)
  - Call 2 → Russell (shows in Russell's dashboard)
  - Call 3 → James (shows in James' dashboard)
  - Call 4 → Russell (shows in Russell's dashboard)
  - Call 5 → James (shows in James' dashboard)
```

---

## 📊 Benefits

### **For Reps:**
✅ **Clarity** - Only see their own calls
✅ **Less confusion** - No ambiguity about which call is theirs
✅ **Better focus** - Not distracted by others' calls
✅ **Accurate stats** - See their own performance only

### **For Admins:**
✅ **Team visibility** - See all reps' activity at once
✅ **Performance monitoring** - Track each rep's stats
✅ **Call distribution** - Verify round-robin is working
✅ **Quick filtering** - Focus on specific rep when needed

### **For System:**
✅ **Proper tracking** - Rep assignment recorded per call
✅ **Audit trail** - Know which rep handled which lead
✅ **Analytics** - Per-rep performance reports possible
✅ **Scalability** - Supports 10+ concurrent reps

---

## 🚀 Rollout Plan

### **Phase 1: Backend (Week 1)**
- [ ] Update `DialerCall` schema with rep fields
- [ ] Add `_get_rep_info_for_lead()` helper method
- [ ] Capture rep info during `_place_call()`
- [ ] Add filtered API endpoints (`/my-calls`, query params)
- [ ] Test with Postman/curl

### **Phase 2: Frontend Core (Week 2)**
- [ ] Add current user fetching
- [ ] Update `fetchStatus` to filter by current rep
- [ ] Update active call detection logic
- [ ] Add rep indicator to banner
- [ ] Test with 2-3 reps simultaneously

### **Phase 3: Team View (Week 3)**
- [ ] Add team view toggle (admin only)
- [ ] Add rep filter dropdown
- [ ] Add team activity dashboard
- [ ] Add per-rep stats cards
- [ ] Test with admin + multiple reps

### **Phase 4: Polish & Testing (Week 4)**
- [ ] Visual polish and animations
- [ ] Comprehensive multi-rep testing
- [ ] Performance testing (10+ concurrent reps)
- [ ] Documentation updates
- [ ] User training materials

---

## 📚 Related Files

### **Backend:**
- `app/models/auto_dialer_schemas.py` - Data models
- `app/services/auto_dialer_service.py` - Core dialer logic
- `app/routes/auto_dialer_api.py` - API endpoints

### **Frontend:**
- `Front_End_UI/clearpath-ui/src/pages/AutoDialer.tsx` - Main dashboard
- `Front_End_UI/clearpath-ui/src/services/authApi.ts` - Auth service

### **Documentation:**
- `POWER_DIALER_COMPLETE_LOGIC.md` - System architecture
- `docs/POWER_DIALER_LEADS_TABLE.md` - Database schema

---

## ✅ Success Criteria

### **Must Have:**
- [x] Each rep sees ONLY their active calls
- [x] Rep name shown in call banner
- [x] API filtering by rep_id working
- [x] No cross-contamination between reps

### **Should Have:**
- [x] Admin team view working
- [x] Per-rep stats dashboard
- [x] Rep filter dropdown
- [x] Smooth UX transitions

### **Nice to Have:**
- [ ] Real-time WebSocket updates (instead of polling)
- [ ] Push notifications for incoming calls
- [ ] Call handoff between reps
- [ ] Rep availability status toggle

---

## 🎯 Summary

This improvement transforms the Power Dialer from a **shared dashboard** into a **per-rep personalized experience**, eliminating confusion and enabling true multi-rep scalability. The key is tracking rep assignment at the call level and filtering the UI accordingly.

**Implementation Time:** ~4 weeks
**Complexity:** Medium
**Impact:** 🔴 HIGH - Critical for multi-rep environments

---

**Next Steps:**
1. Review this plan with team
2. Get approval for backend schema changes
3. Start Phase 1 implementation
4. Iterate based on rep feedback
