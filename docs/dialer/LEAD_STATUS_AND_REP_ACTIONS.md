# Lead Status Tracking & Rep Actions

## Current Features (Already Built!)

### Lead Status Symbols

Your system already tracks **8 different lead statuses**:

| Status | Symbol/Badge | Meaning | Color |
|--------|--------------|---------|-------|
| **PENDING** | 🟡 Pending | Waiting to be called | Yellow |
| **IN_PROGRESS** | 🔵 Calling | Currently being dialed | Blue |
| **ANSWERED** | 🟢 Answered | Human picked up | Green |
| **VOICEMAIL** | 📭 Voicemail | Left voicemail/detected | Gray |
| **NO_ANSWER** | ⚪ No Answer | Rang but no pickup | White |
| **CONTACTED** | ✅ Contacted | Successfully spoke (DNC) | Green |
| **BLOCKED** | 🚫 Blocked | Manually blocked/opted out | Red |
| **FAILED** | ❌ Failed | Invalid number/error | Red |
| **SCHEDULED** | 🕒 Scheduled | Waiting for retry | Orange |

### Lead Data Structure

Each lead stores complete status information:

```typescript
{
  id: "lead_123",
  phone_number: "+18162041318",
  name: "John Doe",
  status: "pending",           // Current status
  attempts: 2,                  // How many times called
  max_attempts: 6,              // Maximum attempts allowed
  last_attempt: "2026-01-08T09:00:00Z",
  last_outcome: "no_answer",    // What happened on last call
  next_retry_at: "2026-01-08T09:15:00Z",
  blocked_at: null,             // When blocked (if applicable)
  blocked_reason: null,         // Why blocked: "contacted", "manual", "opt-out"
  created_at: "2026-01-08T08:00:00Z"
}
```

---

## Rep Action Buttons (API Already Exists!)

### 1. Block Lead (Do Not Contact)

**API Endpoint:**
```http
POST /api/v1/auto-dialer/block
Content-Type: application/json

{
  "lead_id": "lead_123",
  "reason": "manual"
}
```

**Reasons:**
- `"manual"` - Rep manually blocks (e.g., "not interested")
- `"opt-out"` - Lead requested to be removed
- `"contacted"` - Auto-blocked after 30s+ conversation

**What happens:**
1. Lead status → `BLOCKED`
2. Removed from call queue
3. Added to DNC list
4. Never called again
5. `blocked_at` timestamp recorded
6. `blocked_reason` saved

### 2. Unblock Lead

**API Endpoint:**
```http
DELETE /api/v1/auto-dialer/block/{phone_number}
```

**Example:**
```http
DELETE /api/v1/auto-dialer/block/+18162041318
```

**What happens:**
1. Removes from DNC list
2. Lead can be added back to queue
3. Can be called again

### 3. Get All Blocked Numbers

**API Endpoint:**
```http
GET /api/v1/auto-dialer/blocked
```

**Response:**
```json
{
  "count": 150,
  "blocked_numbers": [
    {
      "phone_number": "+18162041318",
      "reason": "manual",
      "blocked_at": "2026-01-08T10:30:00Z"
    },
    {
      "phone_number": "+13105551234",
      "reason": "contacted",
      "blocked_at": "2026-01-08T09:15:00Z"
    }
  ]
}
```

---

## Frontend UI Components Needed

### Current State
The AutoDialer.tsx has:
- ✅ Status polling (every 3 seconds)
- ✅ Call status icons
- ✅ Status badges with colors
- ❌ Lead list view (may need enhancement)
- ❌ Block/DNC buttons (need to be added)

### Recommended UI Additions

#### 1. Lead List View with Status Badges

Add to `AutoDialer.tsx`:

```tsx
{/* Lead List Section */}
<div className="bg-white rounded-lg shadow p-6">
  <h3 className="text-lg font-semibold mb-4">Current Leads</h3>
  <div className="space-y-2">
    {leads.map(lead => (
      <div key={lead.id} className="flex items-center justify-between p-3 border rounded hover:bg-gray-50">
        {/* Lead Info */}
        <div className="flex-1">
          <div className="font-medium">{lead.name || 'Unknown'}</div>
          <div className="text-sm text-gray-500">{lead.phone_number}</div>
          <div className="text-xs text-gray-400">
            Attempts: {lead.attempts}/{lead.max_attempts}
          </div>
        </div>

        {/* Status Badge */}
        <div className="mx-4">
          {getLeadStatusBadge(lead.status, lead.last_outcome)}
        </div>

        {/* Action Buttons */}
        <div className="flex gap-2">
          {/* Block Button */}
          {lead.status !== 'blocked' && lead.status !== 'contacted' && (
            <button
              onClick={() => blockLead(lead.id, 'manual')}
              className="px-3 py-1 text-sm bg-red-500 text-white rounded hover:bg-red-600"
              title="Block / Do Not Contact"
            >
              🚫 Block
            </button>
          )}

          {/* Opt-Out Button */}
          {lead.status !== 'blocked' && lead.status !== 'contacted' && (
            <button
              onClick={() => blockLead(lead.id, 'opt-out')}
              className="px-3 py-1 text-sm bg-orange-500 text-white rounded hover:bg-orange-600"
              title="Customer Requested Opt-Out"
            >
              ⛔ Opt Out
            </button>
          )}

          {/* Unblock Button (if blocked) */}
          {(lead.status === 'blocked' || lead.status === 'contacted') && (
            <button
              onClick={() => unblockLead(lead.phone_number)}
              className="px-3 py-1 text-sm bg-green-500 text-white rounded hover:bg-green-600"
              title="Remove from DNC List"
            >
              ✅ Unblock
            </button>
          )}
        </div>
      </div>
    ))}
  </div>
</div>
```

#### 2. Status Badge Helper Function

```tsx
const getLeadStatusBadge = (status: string, lastOutcome?: string) => {
  const badges = {
    pending: { icon: '🟡', text: 'Pending', color: 'bg-yellow-100 text-yellow-800' },
    in_progress: { icon: '🔵', text: 'Calling', color: 'bg-blue-100 text-blue-800' },
    scheduled: { icon: '🕒', text: 'Scheduled', color: 'bg-orange-100 text-orange-800' },
    contacted: { icon: '✅', text: 'Contacted', color: 'bg-green-100 text-green-800' },
    blocked: { icon: '🚫', text: 'Blocked', color: 'bg-red-100 text-red-800' },
    failed: { icon: '❌', text: 'Failed', color: 'bg-red-100 text-red-800' },
    completed: { icon: '✔️', text: 'Complete', color: 'bg-gray-100 text-gray-800' }
  }

  // Show last outcome if available
  if (lastOutcome) {
    const outcomes = {
      voicemail: { icon: '📭', text: 'Voicemail', color: 'bg-gray-100 text-gray-600' },
      no_answer: { icon: '⚪', text: 'No Answer', color: 'bg-gray-100 text-gray-600' },
      answered: { icon: '🟢', text: 'Answered', color: 'bg-green-100 text-green-800' },
      busy: { icon: '📵', text: 'Busy', color: 'bg-yellow-100 text-yellow-800' }
    }
    if (outcomes[lastOutcome]) {
      const badge = outcomes[lastOutcome]
      return (
        <span className={`px-2 py-1 text-xs font-medium rounded ${badge.color}`}>
          {badge.icon} {badge.text}
        </span>
      )
    }
  }

  const badge = badges[status] || badges.pending
  return (
    <span className={`px-2 py-1 text-xs font-medium rounded ${badge.color}`}>
      {badge.icon} {badge.text}
    </span>
  )
}
```

#### 3. Block/Unblock API Functions

```tsx
const blockLead = async (leadId: string, reason: 'manual' | 'opt-out') => {
  try {
    const response = await fetch(`${API_BASE_URL}/auto-dialer/block`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ lead_id: leadId, reason })
    })

    if (response.ok) {
      toast.success(`Lead blocked (${reason})`)
      fetchLeads() // Refresh lead list
    } else {
      toast.error('Failed to block lead')
    }
  } catch (error) {
    console.error('Error blocking lead:', error)
    toast.error('Error blocking lead')
  }
}

const unblockLead = async (phoneNumber: string) => {
  try {
    const response = await fetch(`${API_BASE_URL}/auto-dialer/block/${encodeURIComponent(phoneNumber)}`, {
      method: 'DELETE'
    })

    if (response.ok) {
      toast.success('Lead unblocked')
      fetchLeads() // Refresh lead list
    } else {
      toast.error('Failed to unblock lead')
    }
  } catch (error) {
    console.error('Error unblocking lead:', error)
    toast.error('Error unblocking lead')
  }
}
```

#### 4. Quick Action Panel During Call

When a call is active, show quick action buttons:

```tsx
{currentCall && currentCall.status === 'answered' && (
  <div className="bg-white rounded-lg shadow p-4 border-2 border-green-500">
    <h3 className="font-semibold mb-2">Call in Progress</h3>
    <div className="text-sm mb-4">
      <div>Lead: {currentCall.lead_name}</div>
      <div>Phone: {currentCall.to_number}</div>
      <div>Duration: {callDuration}s</div>
    </div>

    <div className="flex gap-2">
      {/* Mark as Interested */}
      <button
        onClick={() => addLeadNote(currentCall.lead_id, 'Interested')}
        className="flex-1 px-3 py-2 bg-green-500 text-white rounded hover:bg-green-600"
      >
        ✅ Interested
      </button>

      {/* Mark as Not Interested */}
      <button
        onClick={() => {
          blockLead(currentCall.lead_id, 'manual')
          addLeadNote(currentCall.lead_id, 'Not interested')
        }}
        className="flex-1 px-3 py-2 bg-red-500 text-white rounded hover:bg-red-600"
      >
        ❌ Not Interested
      </button>

      {/* Opt-Out */}
      <button
        onClick={() => blockLead(currentCall.lead_id, 'opt-out')}
        className="flex-1 px-3 py-2 bg-orange-500 text-white rounded hover:bg-orange-600"
      >
        ⛔ Opt Out
      </button>
    </div>
  </div>
)}
```

---

## Auto-Block Feature (Already Implemented!)

### Automatic DNC on 30+ Second Calls

The system **automatically blocks** leads after successful conversations:

```python
# In auto_dialer_service.py line 654-661
if duration and duration >= 30 and self._config.auto_dnc_on_contact:
    # DNC: Mark lead as contacted, add to blocked list
    if lead:
        lead.status = LeadStatus.CONTACTED
        lead.blocked_at = datetime.utcnow()
        lead.blocked_reason = "contacted"
        self._blocked_numbers[lead.phone_number] = "contacted"
        logger.info(f"DNC: Lead {lead.phone_number} marked as CONTACTED after {duration}s call")
```

**Logic:**
- Call duration >= 30 seconds = successful conversation
- Lead automatically marked as `CONTACTED`
- Added to DNC list
- Never called again
- No rep action needed!

**Configuration:**
```python
# In auto_dialer_schemas.py
auto_dnc_on_contact: bool = True  # Enable auto-blocking
```

---

## Summary

### ✅ Already Built (Backend)
- Complete lead status tracking (8 statuses)
- Block/unblock API endpoints
- DNC list management
- Auto-block on 30s+ calls
- Block reasons (manual, opt-out, contacted)
- Timestamp tracking

### ❌ Needs Frontend Work
- Lead list view with status badges
- "Block" / "Do Not Contact" buttons
- "Opt-Out" button
- "Unblock" button (for mistakes)
- Quick action panel during calls
- Visual status indicators

### Recommended Next Steps

1. **Add lead list view** to AutoDialer.tsx (see code above)
2. **Add block/unblock buttons** for rep control
3. **Add status badges** with color coding
4. **Add quick actions** during active calls
5. **Add DNC list view** (separate tab or modal)

The backend is fully ready - you just need to wire up the frontend UI!

---

**Status:** Backend ✅ Complete | Frontend ⚠️ Needs UI Enhancement
