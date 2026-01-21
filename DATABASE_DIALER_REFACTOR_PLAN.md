# Database-First Power Dialer Refactor Plan

## Overview

Rebuild the Auto Dialer to use `power_dialer_leads` table as the **single source of truth** for all lead data. No more in-memory storage.

---

## Current Architecture (WRONG - To Be Removed)

```python
# In-memory storage (DELETE THIS)
self._lead_queue = deque()           # ❌ Remove
self._lead_lookup = {}               # ❌ Remove
self._scheduled_leads = []           # ❌ Remove
self._blocked_numbers = {}           # ❌ Remove
self._call_history = []              # ❌ Remove

# Manual lead addition via API (DELETE THIS)
POST /api/v1/auto-dialer/leads       # ❌ Remove or repurpose
```

---

## New Architecture (CORRECT)

```
Meta Ads → Google Sheets → Zapier → power_dialer_leads table
                                            ↓
                                    Auto Dialer Service
                                    (reads/updates DB)
                                            ↓
                                    Twilio Calls
                                            ↓
                                    Update DB Status
```

---

## Database Schema Mapping

### power_dialer_leads Table → Auto Dialer

| Database Column | Auto Dialer Use | Notes |
|----------------|-----------------|-------|
| `id` | Lead identifier | Primary key |
| `phone_number` | Call target | E.164 format: +1XXXXXXXXXX |
| `full_name` | Display name | |
| `state` | Local presence | Used for state-based matching |
| `facility_name` | Account routing | Determines which rep to transfer to |
| `dialer_status` | **Queue filter** | Main status field |
| `meta_lead_status` | Meta tracking | Ignore for dialing logic |
| `form_responses` | Lead context | Display to rep during call |
| `created_time` | Priority sorting | Older leads called first |
| `is_duplicate` | Skip logic | Don't call duplicates |

### Status Flow

| Database Status | Dialer Action | Next Status |
|----------------|---------------|-------------|
| `new` | Mark as queued | `queued` |
| `queued` | Start calling | `calling` |
| `calling` | Place Twilio call | Wait for outcome |
| `calling` → Human answers | Play message, transfer | `connected` |
| `calling` → Voicemail | Hang up, schedule retry | `voicemail` |
| `calling` → No answer | Schedule retry | `no_answer` |
| `calling` → Failed | Mark bad number | `bad_number` |
| `connected` → 30s+ call | Auto-block (DNC) | `do_not_call` |
| `voicemail` → Retry #6 | Give up | `do_not_call` |
| `no_answer` → Retry #6 | Give up | `do_not_call` |
| Any → Rep blocks | Manual DNC | `do_not_call` |
| `connected` → Rep converts | Success! | `converted` |

---

## Code Changes Required

### 1. Database Connection Setup

**Add to `auto_dialer_service.py`:**

```python
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update
from app.models.sqlalchemy_models import PowerDialerLead
from app.database import get_session

class AutoDialerService:
    def __init__(self, db: AsyncSession):
        self.db = db  # Database session

        # Remove all in-memory storage
        # self._lead_queue = deque()  # ❌ DELETE
        # self._lead_lookup = {}       # ❌ DELETE
        # self._scheduled_leads = []   # ❌ DELETE

        # Keep only active call tracking
        self._active_calls: Dict[str, DialerCall] = {}  # ✅ Keep
        self._config = DialerConfig()
        self._state = DialerState()
```

### 2. Get Next Lead (Database Query)

**Replace `get_next_lead()` method:**

```python
# OLD (DELETE)
def get_next_lead(self) -> Optional[DialerLead]:
    if self._lead_queue:
        return self._lead_queue.popleft()
    return None

# NEW (USE THIS)
async def get_next_lead(self) -> Optional[PowerDialerLead]:
    """
    Get next lead from database.
    Priority:
    1. Leads with status 'queued' (already in queue)
    2. Leads with status 'new' (fresh leads)
    3. Retry leads (voicemail/no_answer with retry_after < now)
    """
    # Check for queued leads first
    result = await self.db.execute(
        select(PowerDialerLead)
        .where(PowerDialerLead.dialer_status == 'queued')
        .where(PowerDialerLead.is_duplicate == False)
        .order_by(PowerDialerLead.created_time.asc())
        .limit(1)
    )
    lead = result.scalar_one_or_none()
    if lead:
        return lead

    # Check for new leads
    result = await self.db.execute(
        select(PowerDialerLead)
        .where(PowerDialerLead.dialer_status == 'new')
        .where(PowerDialerLead.is_duplicate == False)
        .order_by(PowerDialerLead.created_time.asc())
        .limit(1)
    )
    lead = result.scalar_one_or_none()
    if lead:
        # Mark as queued
        lead.dialer_status = 'queued'
        await self.db.commit()
        return lead

    # Check for retry leads (if you add retry_after column)
    # TODO: Add retry logic

    return None
```

### 3. Update Lead Status (Database Write)

**Add helper method:**

```python
async def _update_lead_status(
    self,
    lead_id: int,
    status: str,
    attempts: int = None
):
    """Update lead status in database."""
    stmt = (
        update(PowerDialerLead)
        .where(PowerDialerLead.id == lead_id)
        .values(
            dialer_status=status,
            updated_at=datetime.utcnow()
        )
    )

    if attempts is not None:
        stmt = stmt.values(attempts=attempts)

    await self.db.execute(stmt)
    await self.db.commit()

    logger.info(f"Updated lead {lead_id} status: {status}")
```

### 4. Place Call (Update Database)

**Modify `_place_call()` method:**

```python
async def _place_call(self, lead: PowerDialerLead):
    """Place call to lead and update database."""

    # Update status to 'calling'
    await self._update_lead_status(lead.id, 'calling')

    # Select from number (state-based matching)
    from_number = self._select_from_number_db(lead)

    # Place Twilio call (keep existing logic)
    try:
        call = client.calls.create(
            to=lead.phone_number,
            from_=from_number,
            url=f"{webhook_base}/api/v1/auto-dialer/call-answered",
            status_callback=f"{webhook_base}/api/v1/auto-dialer/webhook/status",
            machine_detection='Enable',
            # ... existing Twilio params
        )

        # Track active call
        call_record = DialerCall(
            id=call.sid,
            lead_id=str(lead.id),  # Use DB ID
            call_sid=call.sid,
            from_number=from_number,
            to_number=lead.phone_number,
            status=CallOutcome.DIALING,
            created_at=datetime.utcnow()
        )

        self._active_calls[call.sid] = call_record
        logger.info(f"Placed call to {lead.phone_number} (lead_id: {lead.id})")

        return call_record

    except Exception as e:
        logger.error(f"Failed to place call: {e}")
        await self._update_lead_status(lead.id, 'bad_number')
        return None

def _select_from_number_db(self, lead: PowerDialerLead) -> str:
    """Select from number based on lead's state."""
    # Use existing state-based matching logic
    # Extract area code from lead.phone_number
    # Use area_code_to_state_mapping
    # Return matched number
    pass  # Use existing _select_from_number logic
```

### 5. Handle Call Outcomes (Update Database)

**Modify `handle_call_status()` webhook:**

```python
async def handle_call_status(self, call_sid: str, status: str, duration: int = None):
    """Handle Twilio webhook - update database."""

    if call_sid not in self._active_calls:
        return

    call = self._active_calls[call_sid]
    lead_id = int(call.lead_id)

    if status == "completed":
        # Check if human conversation (30s+ = success)
        if duration and duration >= 30:
            await self._update_lead_status(lead_id, 'connected')

            # Auto-DNC after successful contact
            if self._config.auto_dnc_on_contact:
                await self._update_lead_status(lead_id, 'do_not_call')
                logger.info(f"Lead {lead_id} auto-blocked after {duration}s call")
        else:
            # Short call = hung up quickly, schedule retry
            await self._schedule_retry_db(lead_id)

    elif status == "no-answer":
        await self._update_lead_status(lead_id, 'no_answer')
        await self._schedule_retry_db(lead_id)

    elif status == "failed":
        await self._update_lead_status(lead_id, 'bad_number')

    # Clean up active call
    del self._active_calls[call_sid]

async def _schedule_retry_db(self, lead_id: int):
    """Schedule retry by updating database status."""
    # Get current lead
    result = await self.db.execute(
        select(PowerDialerLead).where(PowerDialerLead.id == lead_id)
    )
    lead = result.scalar_one()

    attempts = (lead.attempts or 0) + 1

    # Check max attempts
    if attempts >= 6:
        await self._update_lead_status(lead_id, 'do_not_call', attempts)
        logger.info(f"Lead {lead_id} reached max attempts")
        return

    # Schedule retry based on attempts
    if attempts == 1:
        # Immediate retry
        await self._update_lead_status(lead_id, 'queued', attempts)
        logger.info(f"Lead {lead_id} scheduled for IMMEDIATE retry")
    else:
        # Use retry cadence
        retry_delays = [15, 60, 240, 1440, 2880]  # minutes
        delay = retry_delays[attempts - 2]

        # TODO: Add retry_after column to track scheduled retry time
        await self._update_lead_status(lead_id, 'no_answer', attempts)
        logger.info(f"Lead {lead_id} scheduled for retry in {delay} min")
```

### 6. AMD (Answering Machine Detection)

**Modify `handle_amd_result()`:**

```python
async def handle_amd_result(self, call_sid: str, amd_status: str, answered_by: str):
    """Handle AMD result - update database if voicemail."""

    if call_sid not in self._active_calls:
        return

    call = self._active_calls[call_sid]
    lead_id = int(call.lead_id)

    if answered_by in ["machine_start", "machine_end_beep"]:
        # Voicemail detected - hang up and schedule retry
        await self._update_lead_status(lead_id, 'voicemail')
        await self._schedule_retry_db(lead_id)

        # Hang up the call
        try:
            client = self._get_twilio_client()
            client.calls(call_sid).update(status="completed")
            logger.info(f"Hung up on voicemail: {call_sid}")
        except Exception as e:
            logger.error(f"Failed to hang up: {e}")
```

### 7. Block Lead (DNC)

**Modify `block_lead()` method:**

```python
async def block_lead(self, lead_id: int, reason: str = "manual") -> bool:
    """
    Block a lead - update database to 'do_not_call' status.

    Reasons: "manual", "opt-out", "contacted"
    """
    try:
        await self._update_lead_status(lead_id, 'do_not_call')

        # Optional: Add blocked_by field if you want to track who blocked
        # await self.db.execute(
        #     update(PowerDialerLead)
        #     .where(PowerDialerLead.id == lead_id)
        #     .values(blocked_reason=reason, blocked_at=datetime.utcnow())
        # )

        logger.info(f"Blocked lead {lead_id} (reason: {reason})")
        return True

    except Exception as e:
        logger.error(f"Failed to block lead: {e}")
        return False

async def unblock_lead(self, lead_id: int) -> bool:
    """Unblock a lead - change status from do_not_call to new."""
    try:
        await self._update_lead_status(lead_id, 'new')
        logger.info(f"Unblocked lead {lead_id}")
        return True
    except Exception as e:
        logger.error(f"Failed to unblock lead: {e}")
        return False
```

### 8. Get Queue (Database Query)

**Add method for UI to fetch queue:**

```python
async def get_queue(self, limit: int = 100) -> List[PowerDialerLead]:
    """Get leads currently in queue for UI display."""
    result = await self.db.execute(
        select(PowerDialerLead)
        .where(PowerDialerLead.dialer_status.in_(['new', 'queued', 'calling']))
        .where(PowerDialerLead.is_duplicate == False)
        .order_by(PowerDialerLead.created_time.asc())
        .limit(limit)
    )
    return result.scalars().all()

async def get_stats(self) -> Dict:
    """Get dialer statistics from database."""
    from sqlalchemy import func

    # Count by status
    result = await self.db.execute(
        select(
            PowerDialerLead.dialer_status,
            func.count(PowerDialerLead.id)
        )
        .group_by(PowerDialerLead.dialer_status)
    )

    stats = dict(result.all())

    return {
        "total_leads": sum(stats.values()),
        "new": stats.get('new', 0),
        "queued": stats.get('queued', 0),
        "calling": stats.get('calling', 0),
        "connected": stats.get('connected', 0),
        "converted": stats.get('converted', 0),
        "do_not_call": stats.get('do_not_call', 0),
        "active_calls": len(self._active_calls),
    }
```

---

## API Route Changes

### Update Auto Dialer API Routes

**File: `app/routes/auto_dialer_api.py`**

```python
# REMOVE these endpoints (no longer needed)
@router.post("/leads")  # ❌ Remove - leads come from Meta Ads only
async def add_lead():
    pass

@router.delete("/leads")  # ❌ Remove - use block instead
async def clear_queue():
    pass

# UPDATE these endpoints
@router.get("/queue")
async def get_queue(db: AsyncSession = Depends(get_session)):
    """Get current lead queue from database."""
    service = get_auto_dialer_service(db)
    leads = await service.get_queue()
    return leads

@router.get("/status")
async def get_status(db: AsyncSession = Depends(get_session)):
    """Get dialer status and stats from database."""
    service = get_auto_dialer_service(db)
    stats = await service.get_stats()
    return {
        "status": service._state.status,
        "is_paused": service._state.is_paused,
        "active_calls": service._state.active_calls,
        **stats
    }

@router.post("/block")
async def block_lead(
    request: BlockLeadRequest,
    db: AsyncSession = Depends(get_session)
):
    """Block a lead - mark as do_not_call."""
    service = get_auto_dialer_service(db)
    success = await service.block_lead(request.lead_id, request.reason)
    return {"success": success}
```

---

## Database Schema Additions (Optional but Recommended)

Add these columns to `power_dialer_leads` table for better tracking:

```sql
-- Add retry tracking
ALTER TABLE power_dialer_leads
ADD COLUMN attempts INTEGER DEFAULT 0,
ADD COLUMN last_call_at TIMESTAMPTZ,
ADD COLUMN retry_after TIMESTAMPTZ,
ADD COLUMN blocked_reason VARCHAR(50);

-- Index for retry queries
CREATE INDEX ix_power_dialer_leads_retry
ON power_dialer_leads(dialer_status, retry_after)
WHERE dialer_status IN ('no_answer', 'voicemail');
```

**Migration file: `migrations/0XX_add_dialer_tracking_columns.sql`**

---

## Testing Plan

### 1. Test Lead Ingestion
```bash
# Simulate Zapier webhook
curl -X POST http://localhost:8000/api/v1/power-dialer-leads/webhook \
  -H "Content-Type: application/json" \
  -d '{
    "phone_number": "+14423321412",
    "full_name": "Test Lead",
    "state": "CA",
    "facility_name": "Forward Recovery MH"
  }'

# Verify in database
psql -d clarion_postgres -c "SELECT * FROM power_dialer_leads WHERE phone_number = '+14423321412';"
```

### 2. Test Dialer Start
```bash
# Start dialer
curl -X POST http://localhost:8000/api/v1/auto-dialer/start

# Check database status changed from 'new' to 'queued'
psql -d clarion_postgres -c "SELECT id, phone_number, dialer_status FROM power_dialer_leads;"
```

### 3. Test Call Flow
- Place call → status should be 'calling'
- Human answers → status should be 'connected'
- Call ends → if 30s+, status should be 'do_not_call'

### 4. Test Retry Logic
- No answer → status should be 'no_answer', attempts should increment
- Immediate retry → status back to 'queued'
- After 6 attempts → status should be 'do_not_call'

---

## Migration Strategy

### Phase 1: Add Database Layer (This Week)
- ✅ Keep existing in-memory logic
- ✅ Add database read/write alongside
- ✅ Test both systems running in parallel

### Phase 2: Switch to Database (Next Week)
- ✅ Remove in-memory storage
- ✅ Use database as primary source
- ✅ Update all API routes

### Phase 3: Optimize (Following Week)
- ✅ Add database indexes
- ✅ Add retry_after column
- ✅ Add connection pooling
- ✅ Add caching if needed

---

## Benefits of Database-First Approach

✅ **Persistence** - Leads survive server restarts
✅ **Scalability** - Multiple dialer instances can share queue
✅ **Auditability** - Complete history in database
✅ **Reporting** - SQL queries for analytics
✅ **Integration** - Other systems can access lead data
✅ **Backup** - Database backups = lead backups
✅ **Debugging** - Can inspect/modify leads directly in DB

---

## Summary

**Key Changes:**
1. Remove all in-memory lead storage
2. Query database for next lead
3. Update database after each call
4. Track status in `dialer_status` column
5. Use database for DNC/blocking
6. Query database for UI display

**Files to Modify:**
- `app/services/auto_dialer_service.py` - Main refactor
- `app/routes/auto_dialer_api.py` - Update endpoints
- `app/models/sqlalchemy_models.py` - Already has PowerDialerLead model
- `migrations/` - Add tracking columns

**Result:**
Single source of truth → `power_dialer_leads` table
Everything else reads from and writes to this table.

---

**Next Step:** Implement Phase 1 - Add database layer while keeping existing logic as fallback.
