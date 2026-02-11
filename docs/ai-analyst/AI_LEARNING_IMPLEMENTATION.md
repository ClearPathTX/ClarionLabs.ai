# AI Learning Implementation Plan

## Overview
This document tracks the implementation of AI learning capabilities for ClearPath ML Analytics. The goal is to make Claude smarter by learning from change outcomes.

---

## Current Status

| Component | Status | Notes |
|-----------|--------|-------|
| `change_events` table | ✅ Exists | Already syncing from Google Ads Change History API |
| SQLAlchemy `ChangeEvent` model | ✅ Done | Maps to existing table in `sqlalchemy_models.py` |
| Migration 009 (ML columns) | ✅ Ready | Adds 10 new columns for ML learning |
| Background job (measure impact) | ❌ TODO | Needs to be built |
| Claude learning from patterns | ❌ TODO | Needs to be built |

---

## Completed Work

### 1. SQLAlchemy Model (`ChangeEvent`)
**File:** `app/models/sqlalchemy_models.py` (lines 759-816)

Maps to existing `change_events` table with new ML columns:
- `campaign_id`, `campaign_name` - for easier querying
- `ad_group_id`, `ad_group_name` - for easier querying
- `recommendation_feedback_id` - links to AI recommendations
- `performance_before` (JSONB) - metrics 7 days before change
- `performance_after` (JSONB) - metrics 7 days after change
- `impact_measured` (Boolean) - has outcome been calculated?
- `impact_score` (Float) - -1 to +1 score
- `updated_at` - timestamp

### 2. Alembic Migration 009
**File:** `alembic/versions/009_add_change_events_table.py`

Adds new ML columns to existing `change_events` table:
- 10 new columns
- Foreign key to `recommendation_feedback`
- 6 new indexes for ML queries

**To apply:** `alembic upgrade head`

---

## TODO: Remaining Work

### 3. Background Job - Measure Change Impact
**Purpose:** Automatically calculate `impact_score` for changes 7+ days old

**What it does:**
1. Query changes where `impact_measured = false` AND `change_date_time < 7 days ago`
2. For each change:
   - Get performance metrics 7 days before change
   - Get performance metrics 7 days after change
   - Calculate `impact_score` (-1 to +1)
   - Store in `performance_before`, `performance_after`, `impact_score`
   - Set `impact_measured = true`

**Where to build:** `app/workers/change_impact_tasks.py` (new file)

**Schedule:** Run daily via Celery beat

**Logic already exists in:** `app/routes/change_history_api.py`
- `get_performance_comparison()` - lines 352-419
- `calculate_outcome_score()` - lines 422-464
- `measure_change_impact()` endpoint - lines 477-666

### 4. Claude Learning - Dynamic Prompt Enhancement
**Purpose:** Inject successful/failed patterns into Claude's system prompt

**What it does:**
1. Query `change_events` where `impact_measured = true`
2. Aggregate by `change_resource_type` + `operation`
3. Calculate success rates per pattern
4. Build dynamic prompt section like:
   ```
   ## LEARNED FROM PAST CHANGES:
   ✅ WHAT WORKED:
   - Pausing keywords with >$500 spend, 0 conversions → 78% success
   - Budget increases on campaigns with CTR > 2% → 72% success

   ❌ WHAT DIDN'T WORK:
   - Broad match expansion → 35% success (avoid)
   - Budget increases > 50% → 40% success (be cautious)
   ```
5. Inject into `MARKETING_ANALYST_SYSTEM_PROMPT`

**Where to build:**
- `app/llm/learning.py` (new file) - query patterns
- Update `app/llm/prompts.py` - dynamic prompt builder

---

## Implementation Order

1. **Apply migration 009** to AWS database
2. **Build background job** to measure impact on existing changes
3. **Build Claude learning** to use measured outcomes
4. **Test end-to-end** - make a change, wait 7 days, verify learning

---

## Database Schema After Migration

```
change_events
├── id (PK)
├── resource_name
├── customer_id
├── change_date_time
├── user_email
├── client_type
├── change_resource_type
├── change_resource_name
├── operation
├── changes (JSONB)
├── created_at
├── campaign_id          ← NEW
├── campaign_name        ← NEW
├── ad_group_id          ← NEW
├── ad_group_name        ← NEW
├── recommendation_feedback_id (FK) ← NEW
├── performance_before (JSONB)      ← NEW
├── performance_after (JSONB)       ← NEW
├── impact_measured      ← NEW
├── impact_score         ← NEW
└── updated_at           ← NEW
```

---

## Key Files

| File | Purpose |
|------|---------|
| `app/models/sqlalchemy_models.py` | `ChangeEvent` model |
| `alembic/versions/009_add_change_events_table.py` | Migration |
| `app/routes/change_history_api.py` | Existing API (has impact measurement logic) |
| `app/workers/change_impact_tasks.py` | TODO: Background job |
| `app/llm/learning.py` | TODO: Pattern analysis |
| `app/llm/prompts.py` | System prompts (to be enhanced) |

---

## References

- Existing impact measurement: `change_history_api.py:477-666`
- Outcome calculation logic: `change_history_api.py:422-464`
- Performance comparison: `change_history_api.py:352-419`

---

*Last Updated: 2025-12-12*
