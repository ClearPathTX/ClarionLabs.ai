# Age-Based Priority Dialing System with Concurrent Calling

## Overview

This system implements a **priority queue** where **newest leads are always called first**, but each lead follows its **age-appropriate retry cadence**. This ensures hot leads get immediate attention while older leads get progressively fewer attempts.

**NEW:** Each agent can now make **3 simultaneous calls**, dramatically increasing throughput while maintaining priority order.

## Core Principles

```
PRIORITY = NEWEST FIRST (ORDER BY created_at DESC)
CADENCE = AGE-BASED RETRY SCHEDULE
CONCURRENCY = 3 CALLS PER AGENT (24 total concurrent calls across 8 agents)
REP AVAILABILITY = At least 1 rep available to handle calls
```

### Key Rules:
1. **At least one rep must be available** for dialing to occur
2. **New leads arriving mid-campaign jump to #1 priority immediately**
3. Each lead follows its age-bracket cadence (7/3/2 attempts based on age)
4. "Agents" are NOT owners - they're just configuration sets applied by age
5. **Each agent can make 3 concurrent calls** (configurable)
6. Agent 1 (newest leads) fills its 3 slots first, then Agent 2, etc.
7. System processes ALL leads while respecting individual retry schedules
8. **No global rate limit** - all 8 agents can dial simultaneously (24 total)

## Agent Configurations (by Lead Age)

### Agent 1: Day 1 Leads (0-24 hours) - AGGRESSIVE
**Max Attempts:** 7
**Cadence:**
- Attempt 1: Initial call
- Attempt 2: IMMEDIATE callback (0 minutes)
- Attempt 3: +15 minutes
- Attempt 4: +30 minutes
- Attempt 5: +1 hour
- Attempt 6: +4 hours
- Attempt 7: +1 day (24 hours)

**Strategy:** Aggressive same-day calling for hot leads

---

### Agents 2-7: Days 2-7 (24-168 hours) - MODERATE
**Max Attempts:** 3 per day
**Cadence:**
- Attempt 1: Initial call for that day
- Attempt 2: +3 hours
- Attempt 3: +4 hours

**Strategy:** Consistent follow-up for warm leads

---

### Agent 8: Day 8+ (168+ hours) - SPARSE
**Max Attempts:** 2
**Cadence:**
- Attempt 1: Initial call
- Attempt 2: Random 3-12 hours later

**Strategy:** Minimal calling for stale leads, max 2 per day

## Rep Availability Requirement

**Critical:** The dialer will **only make calls when at least one rep is available** to handle transfers.

### How It Works:
- System checks `rep_available` flag before dialing
- If `rep_available = False`, dialer pauses and waits
- When a rep becomes available, dialing resumes immediately
- This prevents leads from being called when no one can take the transfer

### Setting Rep Availability:
```python
# Mark rep as available (dialer will start calling)
dialer.set_rep_available(True)

# Mark rep as unavailable (dialer will pause new calls)
dialer.set_rep_available(False)
```

## Concurrent Calling

### How It Works

**Configuration:** `CONCURRENT_CALLS_PER_AGENT = 3` (in `app/config/agent_cadences.py`)

**Behavior:**
- Agent 1 can have up to 3 active calls simultaneously
- Agent 2 can have up to 3 active calls simultaneously
- ... and so on for all 8 agents
- **Maximum total concurrent calls: 24** (8 agents × 3 calls each)
- **No global rate limit** - assumes reps can handle volume

**Priority Filling:**
1. System checks Agent 1 (newest leads) first
2. If Agent 1 has < 3 active calls, fill available slots with newest leads
3. Once Agent 1 is at capacity (3 calls), move to Agent 2
4. Repeat for all agents in priority order
5. When a call completes, that agent's slot opens up immediately

**Example:**
```
Time T0:
- Agent 1: Calling 3 Day 1 leads (slots full)
- Agent 2: Calling 2 Day 2 leads (1 slot available)
- Agent 3-8: No active calls

Time T1 (Agent 1 call completes):
- Agent 1: Calling 2 Day 1 leads (1 slot available)
- System immediately grabs next Day 1 lead to fill Agent 1's slot
- Agent 1: Calling 3 Day 1 leads (slots full again)
```

## Priority Queue Logic

### Example with 100 Leads

Assume we have 100 leads of varying ages:
- 10 leads from today (0-24h old)
- 30 leads from yesterday (24-48h old)
- 40 leads from 3-7 days ago
- 20 leads from 8+ days ago

**Calling Order (with Concurrent Calling):**
1. **FIRST:** All 10 today's leads (newest → oldest within Day 1)
   - Agent 1 dials **3 at once** (concurrent)
   - As calls complete, immediately grabs next Day 1 lead
   - Each lead gets up to 7 attempts following Day 1 cadence

2. **SECOND:** All 30 yesterday's leads (newest → oldest within Day 2)
   - Agent 2 dials **3 at once** (concurrent)
   - Each gets up to 3 attempts following Day 2 cadence

3. **THIRD:** 40 leads from Days 3-7 (newest → oldest)
   - Agents 3-7 each dial **3 at once** (concurrent)
   - Each gets up to 3 attempts following their day's cadence

4. **LAST:** 20 stale leads from Day 8+ (newest → oldest)
   - Agent 8 dials **3 at once** (concurrent)
   - Each gets up to 2 attempts following stale cadence

**Throughput Improvement:**
- Without concurrency: ~60-100 calls/hour (1 call at a time)
- With 3x concurrency per agent: ~180-300 calls/hour (3 calls at a time per agent)
- With all 8 agents active: Up to **720-1200 calls/hour** (24 simultaneous calls)

### New Lead Arrives Mid-Campaign

**Scenario:** System is calling lead #50 (a 3-day-old lead), then a brand new lead arrives.

**What Happens:**
1. System completes current call to lead #50
2. System checks for next lead: `ORDER BY created_at DESC`
3. **NEW LEAD** is now #1 in queue (newest)
4. System calls new lead immediately
5. Follows Day 1 aggressive cadence for new lead
6. Returns to lead #51 (the 3-day-old lead) after processing new lead

**Result:** Hot leads ALWAYS get priority, but no lead is forgotten.

## Database Schema Changes

### New Index for Priority Queue
```sql
-- Optimized for priority queue queries
CREATE INDEX IF NOT EXISTS idx_power_dialer_priority_queue
ON power_dialer_leads (created_at DESC, dialer_status, attempts)
WHERE dialer_status = 'new' AND (next_retry_at IS NULL OR next_retry_at <= NOW());
```

### Lead Selection Query
```python
# Get next lead with age-based filtering
db_lead = db.query(PowerDialerLead).filter(
    and_(
        PowerDialerLead.dialer_status == 'new',
        or_(
            PowerDialerLead.next_retry_at.is_(None),
            PowerDialerLead.next_retry_at <= now
        ),
        # Dynamic max_attempts based on lead age
        PowerDialerLead.attempts < max_attempts_for_age
    )
).order_by(
    PowerDialerLead.created_at.desc()  # NEWEST FIRST
).first()
```

## Implementation Files

### 1. Configuration File
**File:** `app/config/agent_cadences.py`

Contains all agent configurations in a centralized location:
```python
# Concurrent calling configuration
CONCURRENT_CALLS_PER_AGENT = 3  # Each agent can make 3 simultaneous calls

AGENT_CONFIGS = {
    1: {
        "age_min_hours": 0,
        "age_max_hours": 24,
        "max_attempts": 7,
        "cadence_minutes": [0, 15, 30, 60, 240, 1440],
        "description": "Fresh leads - aggressive same-day calling"
    },
    # ... agents 2-8
}
```

**Usage:**
- Modify `CONCURRENT_CALLS_PER_AGENT` to change concurrency (1-10 recommended)
- Modify `AGENT_CONFIGS` to adjust retry cadences for all agents

### 2. Auto Dialer Service
**File:** `app/services/auto_dialer_service.py`

**Key Methods:**

#### `get_next_leads_from_db(agent_id: int, count: int) -> List[DialerLead]`
**NEW METHOD** for concurrent calling - retrieves multiple leads for an agent:
```python
# Get 3 leads for Agent 1 (Day 1 leads)
leads = self.get_next_leads_from_db(agent_id=1, count=3)

# Returns up to 3 Day 1 leads, newest first
# Filters by age range (0-24 hours for Agent 1)
# Respects max_attempts and retry schedules
```

#### `_dialing_loop()`
**REWRITTEN** for concurrent calling:
```python
# Process agents in priority order (1 = highest priority)
for agent_id in range(1, 9):
    # Check available slots for this agent
    active_for_agent = len(self._agent_active_calls[agent_id])
    available_slots = CONCURRENT_CALLS_PER_AGENT - active_for_agent

    if available_slots > 0:
        # Get leads to fill slots
        leads = self.get_next_leads_from_db(agent_id, count=available_slots)

        # Place calls concurrently
        call_tasks = [asyncio.create_task(self._place_call(lead)) for lead in leads]
        await asyncio.gather(*call_tasks)
```

#### `_get_agent_id_for_age(age_hours: float) -> int`
Determines which agent configuration to use based on lead age.

#### `_get_max_attempts_for_age(age_hours: float) -> int`
Returns max attempts allowed for lead's current age:
- 0-24h: 7 attempts
- 24-168h: 3 attempts
- 168+h: 2 attempts

#### `_get_retry_cadence_for_age(age_hours: float) -> List[int]`
Returns retry schedule in minutes for lead's current age.

#### `get_next_lead_from_db() -> Optional[DialerLead]`
Implements priority queue with age-based filtering:
```python
# Priority: NEWEST FIRST
db_lead = db.query(PowerDialerLead).filter(
    # ... age-based max_attempts filtering
).order_by(
    PowerDialerLead.created_at.desc()  # NEWEST = HIGHEST PRIORITY
).first()
```

#### `_schedule_retry(lead: DialerLead)`
Schedules next retry based on lead's CURRENT age:
```python
# Recalculate age at retry time
lead_age_hours = (now - lead.created_at).total_seconds() / 3600
retry_cadence = self._get_retry_cadence_for_age(lead_age_hours)

# Special case: Day 1, Attempt 2 is IMMEDIATE
if lead_age_hours < 24 and lead.attempts == 1:
    delay_minutes = 0
    retry_at = datetime.utcnow()  # NOW
```

#### `_place_call(lead: DialerLead)`
Enhanced with agent assignment logging:
```python
# Log which agent is handling this call
agent_id = self._get_agent_id_for_age(lead_age_hours)
logger.info(
    f"Agent {agent_id} calling lead {lead.phone_number} "
    f"(age: {lead_age_hours:.1f}h, attempt {lead.attempts + 1}/{max_attempts})"
)
```

### 3. Database Migration
**File:** `migrations/add_dialer_tracking_columns.sql`

Adds optimized index for priority queue queries.

## Testing Scenarios

### Scenario 1: 100 Fresh Leads (All Day 1)
**Expected Behavior:**
- System calls leads in order: newest → oldest
- Each lead gets up to 7 attempts
- Attempt 2 is IMMEDIATE (0 minutes)
- Subsequent retries: 15min, 30min, 1hr, 4hr, 1day
- System processes all 100 leads following Day 1 aggressive cadence

### Scenario 2: Mixed Age Leads
**Setup:**
- 10 leads from today (Day 1)
- 50 leads from yesterday (Day 2)
- 40 leads from 5 days ago (Day 5)

**Expected Behavior:**
1. System prioritizes all 10 Day 1 leads first
2. Each Day 1 lead: up to 7 attempts with aggressive cadence
3. Then processes 50 Day 2 leads
4. Each Day 2 lead: up to 3 attempts with moderate cadence
5. Finally processes 40 Day 5 leads
6. Each Day 5 lead: up to 3 attempts with moderate cadence

### Scenario 3: New Lead Arrives During Campaign
**Setup:**
- System is halfway through 100 older leads
- Brand new lead arrives

**Expected Behavior:**
1. System finishes current call
2. New lead jumps to #1 in queue (newest)
3. System calls new lead immediately
4. Follows Day 1 aggressive cadence for new lead
5. Returns to remaining older leads after new lead processed

### Scenario 4: Lead Ages During Campaign
**Setup:**
- Lead created at 11:00 PM on Day 1
- First attempt at 11:30 PM (still Day 1, gets 7 attempts)
- Retry scheduled for 11:45 PM
- By 12:15 AM next day, lead is now 1.25 hours old (still treated as Day 1)

**Expected Behavior:**
- Lead continues following Day 1 cadence until 24 hours old
- At 24+ hours, switches to Day 2 cadence (3 attempts max)
- If already exhausted Day 1 attempts (7), won't get new Day 2 attempts
- Age is checked dynamically at each retry scheduling

## Monitoring and Logs

### Log Messages to Watch

**Agent Assignment:**
```
Agent 1 calling lead +15551234567 (age: 2.3h, attempt 3/7)
Agent 5 calling lead +15559876543 (age: 110.5h, attempt 2/3)
Agent 8 calling lead +15551111111 (age: 200.0h, attempt 1/2)
```

**Priority Queue Selection:**
```
Selected lead +15551234567 (created: 2026-01-08 10:30:00, age: 2.3h, Agent 1)
Next lead in queue: +15559876543 (created: 2026-01-03 15:20:00, age: 110.5h, Agent 5)
```

**Retry Scheduling:**
```
Lead +15551234567: Scheduling retry in 15 minutes (Day 1, Attempt 3)
Lead +15559876543: Scheduling retry in 180 minutes (Day 5, Attempt 2)
Lead +15551111111: Scheduling random retry in 420 minutes (Stale, Attempt 2)
```

## Configuration Changes

To modify retry cadences or concurrent calling, edit `app/config/agent_cadences.py`:

### Example: Increase Concurrency
```python
# Change from 3 to 5 concurrent calls per agent
CONCURRENT_CALLS_PER_AGENT = 5

# Result: Up to 40 total concurrent calls (8 agents × 5 each)
# Higher throughput but requires more Twilio capacity
```

### Example: Decrease Concurrency (for testing)
```python
# Run with 1 call per agent (sequential calling)
CONCURRENT_CALLS_PER_AGENT = 1

# Result: 8 total concurrent calls (8 agents × 1 each)
# Lower throughput but easier to debug
```

### Example: Make Day 1 More Aggressive
```python
1: {
    "age_min_hours": 0,
    "age_max_hours": 24,
    "max_attempts": 10,  # Increase from 7 to 10
    "cadence_minutes": [0, 5, 10, 15, 30, 60, 120, 240, 480],  # More attempts, shorter delays
    "description": "SUPER aggressive Day 1 calling"
},
```

### Example: Extend Day 2-7 Cadence
```python
2: {
    "age_min_hours": 24,
    "age_max_hours": 48,
    "max_attempts": 5,  # Increase from 3 to 5
    "cadence_minutes": [120, 180, 240, 300],  # Add more retry windows
    "description": "Extended Day 2 follow-up"
},
```

## Performance Considerations

### Database Query Optimization
- Index on `(created_at DESC, dialer_status, attempts)` ensures fast priority sorting
- Partial index with `WHERE` clause reduces index size
- Query uses `LIMIT 1` for single lead selection

### Memory Usage
- Only active leads are loaded into memory
- Completed/exhausted leads are excluded from queries
- Retry scheduling uses database-side timestamps

### Scalability
- System handles 1000+ leads efficiently
- Priority queue ensures fair processing
- Age-based filtering prevents infinite retry loops

## Troubleshooting

### Lead Not Getting Called
**Check:**
1. Is at least one rep available? (`rep_available = True`)
2. Is `dialer_status = 'new'`?
3. Is `next_retry_at` in the past or NULL?
4. Has lead exhausted max attempts for its age?
5. Are there newer leads in the queue?
6. Is the dialer paused? (`is_paused = False`)

### Wrong Agent Assignment
**Check:**
1. Lead's `created_at` timestamp
2. Calculate age: `(NOW - created_at) in hours`
3. Verify agent config in `agent_cadences.py`

### Retry Not Scheduled
**Check:**
1. Lead's current attempt count
2. Max attempts for lead's age
3. Retry cadence for lead's age bracket
4. Database `next_retry_at` field value

## Summary

This age-based priority dialing system with concurrent calling ensures:
- ✅ **Only dials when at least one rep is available**
- ✅ Hot leads get immediate attention (Day 1: 7 attempts)
- ✅ Warm leads get consistent follow-up (Days 2-7: 3 attempts each)
- ✅ Cold leads get minimal attempts (Day 8+: 2 attempts)
- ✅ New leads ALWAYS jump to #1 priority
- ✅ No leads are forgotten or skipped
- ✅ **Each agent makes 3 concurrent calls** (24 total across all agents)
- ✅ **No global rate limit** - full concurrent capacity
- ✅ **3-12x throughput increase** compared to sequential calling
- ✅ System processes all leads efficiently
- ✅ Retry cadences are age-appropriate
- ✅ Easy configuration via `agent_cadences.py`

**Performance:**
- Sequential (old): ~60-100 calls/hour
- Concurrent (new): **180-1200 calls/hour** depending on lead distribution
- Maximum capacity: 24 simultaneous active calls
- Requirement: At least 1 rep available to handle transfers

**Result:** Maximum conversion rate through intelligent priority queuing, age-appropriate persistence, high-throughput concurrent calling, and rep availability protection.
