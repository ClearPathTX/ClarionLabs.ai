# Tiered Learning System Plan

## Overview

Add three learning tiers to Clarion's ML feedback loops so that each organization benefits from its own historical patterns while Clarion continuously improves for everyone through aggregated cross-org learnings.

**Status**: Planned (deferred from multi-tenant migration — see [MULTI_TENANT_DATABASE_ARCHITECTURE.md](MULTI_TENANT_DATABASE_ARCHITECTURE.md))

**Depends on**: Multi-tenant architecture (migrations 032-042) — COMPLETE

---

## Problem

All learnings are currently **global only**. The `search_term_learnings` and `ml_change_learnings` tables have no tier/org/industry columns. Every organization gets identical learning adjustments regardless of their own data history.

This means:
- A new org benefits from all historical patterns (good)
- But an org with 2 years of data gets the same adjustments as a brand-new org (bad)
- Industry-specific patterns (e.g., addiction treatment vs legal services) are diluted into one global pool (bad)

---

## Solution: Three Learning Tiers

| Tier | Weight | Scope | Privacy |
|------|--------|-------|---------|
| **Account** | 50% | Org's own measured recommendations | Private — never shared with other orgs |
| **Industry** | 30% | Aggregated stats across orgs in same vertical | Statistical aggregates only — no raw data |
| **Global** | 20% | Aggregated stats across ALL orgs | Statistical aggregates only — no raw data |

**Privacy model**: Learnings contain only statistical aggregates (`success_rate`, `avg_accuracy`, `confidence`, `measured_count`, `avg_impact`). No org can reverse-engineer another org's campaign data from "pattern X has 72% success rate globally."

**Weight redistribution**: When tiers are missing, weights normalize proportionally among available tiers:
- New org, no account or industry data → global gets 100%
- Account + global only (unique industry) → 71% account / 29% global
- Industry + global only (new org) → 60% industry / 40% global
- All three tiers → 50% / 30% / 20%

---

## Affected Systems

### 1. Search Term Learning System
- **Extraction**: `app/workers/search_term_learning_tasks.py` — extracts patterns from measured recommendations
- **Application**: `app/ml/search_term_optimizer.py` — applies learned adjustments during scoring
- **Calling code**: `app/workers/search_term_tasks.py` — creates optimizer per campaign
- **Storage**: `search_term_learnings` table (migration 014, ~140 rows currently)

### 2. Change Learning System
- **Extraction**: `app/workers/change_learning_tasks.py` — extracts patterns from successful Google Ads changes
- **Application**: `app/ml/feedback_driven_training.py` — uses learnings for sample weighting and feature importance during model retraining
- **Storage**: `ml_change_learnings` table (migration 013)

---

## Implementation Steps

### Step 1: Migration `043_add_tiered_learning.py`

Add three columns to **both** learning tables:

```sql
-- search_term_learnings
ALTER TABLE search_term_learnings
  ADD COLUMN learning_tier VARCHAR(20) NOT NULL DEFAULT 'global',
  ADD COLUMN organization_id VARCHAR(36) NOT NULL DEFAULT '__global__',
  ADD COLUMN industry VARCHAR(50) NOT NULL DEFAULT '__all__';

-- ml_change_learnings
ALTER TABLE ml_change_learnings
  ADD COLUMN learning_tier VARCHAR(20) NOT NULL DEFAULT 'global',
  ADD COLUMN organization_id VARCHAR(36) NOT NULL DEFAULT '__global__',
  ADD COLUMN industry VARCHAR(50) NOT NULL DEFAULT '__all__';
```

**Backfill existing rows** (defaults handle this, but explicit UPDATE for safety):
```sql
UPDATE search_term_learnings SET learning_tier='global', organization_id='__global__', industry='__all__';
UPDATE ml_change_learnings SET learning_tier='global', organization_id='__global__', industry='__all__';
```

**Replace unique constraints**:
- Drop old `UNIQUE(pattern)` on both tables
- Create new `UNIQUE(pattern, learning_tier, organization_id, industry)` on both tables
- This allows the same pattern to exist at global, industry, and account tiers simultaneously

**Sentinel values (`__global__`, `__all__`) instead of NULLs**: PostgreSQL treats `NULL != NULL` in unique constraints, which would allow unlimited duplicate rows. Sentinel values make `ON CONFLICT` upserts work cleanly.

**Add partial indexes** for fast tier-specific queries:
```sql
-- search_term_learnings
CREATE INDEX ix_stl_global ON search_term_learnings (confidence DESC, pattern) WHERE learning_tier = 'global';
CREATE INDEX ix_stl_industry ON search_term_learnings (industry, confidence DESC) WHERE learning_tier = 'industry';
CREATE INDEX ix_stl_account ON search_term_learnings (organization_id, confidence DESC) WHERE learning_tier = 'account';

-- ml_change_learnings
CREATE INDEX ix_mcl_global ON ml_change_learnings (confidence DESC, pattern) WHERE learning_tier = 'global';
CREATE INDEX ix_mcl_industry ON ml_change_learnings (industry, confidence DESC) WHERE learning_tier = 'industry';
CREATE INDEX ix_mcl_account ON ml_change_learnings (organization_id, confidence DESC) WHERE learning_tier = 'account';
```

**RLS**: Neither learning table should be RLS-protected. They contain only statistical aggregates and are accessed exclusively via `get_unscoped_session()`.

**Idempotency**: Check for existing columns/indexes before creating (standard project pattern).

---

### Step 2: Search Term Learning Extraction (`search_term_learning_tasks.py`)

Refactor `extract_search_term_learnings()` from a single global pass into three passes. All use `get_unscoped_session()`.

**Current flow** (lines 20-203):
1. Query `search_term_keyword_recommendations` WHERE measured in past 30 days
2. Group by pattern key (search_term + confidence_level + impact_range)
3. Calculate success_rate, avg_accuracy, confidence, avg_impact
4. UPSERT into `search_term_learnings` ON CONFLICT (pattern)

**New flow**:

1. **Extract a reusable helper** `_build_and_upsert_patterns(db, measured_recs, tier, organization_id, industry)` from the current loop (lines 80-165). Same grouping and metric calculation logic, just parameterized.

2. **Fetch measured recs with org context** by JOINing to `organizations`:
```sql
SELECT r.id, r.campaign_id, r.search_term, r.opportunity_score,
       r.confidence, r.estimated_monthly_impact, r.actual_impact,
       r.measured_date, r.organization_id, o.industry
FROM search_term_keyword_recommendations r
JOIN organizations o ON r.organization_id = o.id
WHERE r.measured_date IS NOT NULL
  AND r.measured_date >= :thirty_days_ago
  AND r.actual_impact IS NOT NULL
```

3. **Three passes**:
   - **Global**: All recs → `_build_and_upsert_patterns(db, all_recs, 'global', '__global__', '__all__')`
   - **Industry**: Group by industry, skip if < 3 recs → `_build_and_upsert_patterns(db, ind_recs, 'industry', '__global__', industry_value)`
   - **Account**: Group by org_id, skip if < 2 recs → `_build_and_upsert_patterns(db, org_recs, 'account', org_id, '__all__')`

4. **Update ON CONFLICT** from `ON CONFLICT (pattern)` to `ON CONFLICT (pattern, learning_tier, organization_id, industry)`

5. **Update `get_scoring_adjustments()` task** (line 206): Add `organization_id` and `industry` params, query with tier-aware WHERE clause.

6. **Update `analyze_search_term_success_rate()` task** (line 284): Group by `learning_tier` in aggregation.

**Minimum sample thresholds**:
- Global: No minimum (all data, same as today)
- Industry: 3 measured recommendations (too few → unreliable aggregates)
- Account: 2 measured recommendations (own data is more relevant; confidence scoring already penalizes small samples)

---

### Step 3: Search Term Optimizer (`search_term_optimizer.py`)

**Add `organization_id` and `industry` to `__init__`** (line 31):
```python
def __init__(self, db: Session, lookback_days: int = 30,
             organization_id: str = None, industry: str = None):
    self.organization_id = organization_id
    self.industry = industry
```

**Refactor `_apply_learning_adjustments()`** (lines 410-504):

Define tier weights as module-level constants:
```python
LEARNING_TIER_WEIGHTS = {
    'account': 0.50,
    'industry': 0.30,
    'global': 0.20,
}
```

New approach:
1. Query all applicable tiers in one query:
```sql
SELECT pattern, success_rate, avg_accuracy, confidence, learning_tier
FROM search_term_learnings
WHERE confidence >= 50
AND (
    (learning_tier = 'global' AND organization_id = '__global__')
    OR (learning_tier = 'industry' AND industry = :industry)
    OR (learning_tier = 'account' AND organization_id = :org_id)
)
ORDER BY learning_tier, confidence DESC
```

2. Organize into `learnings_by_tier = {'global': {}, 'industry': {}, 'account': {}}`

3. For each search term, find best match per tier via substring match (same as current logic), then blend:
```python
available_weight = sum(TIER_WEIGHTS[t] for t in matched_tiers)
for tier, learning in matched_tiers.items():
    normalized_weight = TIER_WEIGHTS[tier] / available_weight
    blended_accuracy += accuracy * normalized_weight
    blended_confidence_boost += conf_boost * normalized_weight
```

**Fallback behavior**:
- New org, no learnings at all → `if not matched_tiers: continue` (base scores, same as today)
- Only global → 100% global weight
- Account + global → 71%/29%
- All three → 50%/30%/20%

---

### Step 4: Optimizer Calling Code (`search_term_tasks.py`)

Both `optimize_search_terms_historical()` and `optimize_search_terms_weekly()` create `SearchTermKeywordOptimizer` per campaign.

**Note**: Current calling code passes `campaign_id=` to the constructor, but `__init__` only accepts `db` and `lookback_days`. This is an existing mismatch to fix.

**Changes**:
1. Resolve org context for each campaign:
```sql
SELECT cp.organization_id, o.industry
FROM campaign_performance cp
JOIN organizations o ON cp.organization_id = o.id
WHERE cp.campaign_id = :campaign_id
LIMIT 1
```

2. Pass to optimizer:
```python
optimizer = SearchTermKeywordOptimizer(
    db=marketing_db,
    lookback_days=30,
    organization_id=org_id,
    industry=industry
)
```

---

### Step 5: Change Learning Extraction (`change_learning_tasks.py`)

Same three-pass pattern as search term learnings.

**Changes to `extract_change_learnings()`**:

1. **Add org context** to the change event query — `google_ads_change_events` already has `organization_id`. JOIN to `organizations` for `industry`.

2. **Refactor `analyze_positive_changes()`** — currently accepts a flat list and returns patterns. Need to make it accept tier parameters or run it three times with filtered inputs.

3. **Update `store_learnings()`** — include `learning_tier`, `organization_id`, `industry` in insert/update. Change the check query from `WHERE pattern = :pattern` to `WHERE pattern = :pattern AND learning_tier = :tier AND organization_id = :org_id AND industry = :industry`.

4. **Three passes**:
   - Global: All positive changes → tier='global'
   - Industry: Grouped by org's industry, min 3 changes → tier='industry'
   - Account: Per org, min 2 changes → tier='account'

5. **Update `analyze_recommendation_success_rate()`** to group by `learning_tier`.

---

### Step 6: Feedback-Driven Training (`feedback_driven_training.py`)

**Update `calculate_sample_weights()`** (line 27):
- Add `organization_id: str = None` and `industry: str = None` params
- Query `ml_change_learnings` with tier-aware WHERE clause (same pattern as optimizer)
- Blend weights across tiers using 50/30/20 weighting

**Update `boost_feature_importance()`** (line 104):
- Add `organization_id` and `industry` params
- Query with tier-aware filtering

**Update callers** (`retrain_call_prediction_with_feedback`, `retrain_lead_prediction_with_feedback`):
- For now, pass `organization_id=None` to maintain current global behavior (retraining is cross-org by design)
- Future: when per-org models are needed, pass org context

---

### Step 7: Tests (`tests/test_search_term_loop.py`)

**Schema tests**:
- `learning_tier`, `organization_id`, `industry` columns exist on both tables
- Composite unique constraint: same pattern + different tiers = allowed
- Same pattern + same tier + same org = conflict (upsert)

**Extraction tests**:
- Global extraction preserves existing behavior (~140 patterns)
- Industry extraction groups correctly, respects min-3 threshold
- Account extraction per org, respects min-2 threshold
- Same pattern appears at all three tiers simultaneously

**Blending tests**:
- All three tiers present → 50/30/20 blend verified numerically
- Only global → 100% global
- Account + global only → 71/29
- No learnings → base scores unchanged

**Privacy test**:
- Create learnings for Org A at account tier
- Run optimizer for Org B
- Verify Org A's account learnings are NOT applied to Org B

---

## Data Flow Diagram (After Implementation)

```
STAGE 1: MEASURE (Daily 6:00 AM UTC)
─────────────────────────────────────────
Recommendations get measured_date + actual_impact
(No changes needed — already has organization_id)

STAGE 2: LEARN (Daily 6:30 AM UTC)
─────────────────────────────────────────
extract_search_term_learnings()
  │
  ├─ GLOBAL PASS: all measured recs → search_term_learnings (tier='global')
  ├─ INDUSTRY PASS: grouped by org.industry → search_term_learnings (tier='industry', industry=X)
  └─ ACCOUNT PASS: grouped by org_id → search_term_learnings (tier='account', org_id=X)

extract_change_learnings()
  │
  ├─ GLOBAL PASS: all positive changes → ml_change_learnings (tier='global')
  ├─ INDUSTRY PASS: grouped by org.industry → ml_change_learnings (tier='industry', industry=X)
  └─ ACCOUNT PASS: grouped by org_id → ml_change_learnings (tier='account', org_id=X)

STAGE 3: APPLY (Real-time during scoring / Weekly during retraining)
─────────────────────────────────────────
SearchTermKeywordOptimizer._apply_learning_adjustments(org_id, industry)
  │
  ├─ Query account learnings for this org (weight: 50%)
  ├─ Query industry learnings for this vertical (weight: 30%)
  ├─ Query global learnings (weight: 20%)
  └─ Blend with normalized weights → adjusted scores

feedback_driven_training.calculate_sample_weights(org_id, industry)
  │
  ├─ Same tier-aware query and blending
  └─ Weighted samples for model retraining

STAGE 4: FEEDBACK LOOP CLOSES
─────────────────────────────────────────
Adjusted recommendations → implemented → measured → feeds back to Stage 2
(More org data → better account-tier learnings → better future scores)
```

---

## Files Summary

| File | Change Type | Description |
|------|-------------|-------------|
| `alembic/versions/043_add_tiered_learning.py` | NEW | Migration: tier columns + composite unique + partial indexes |
| `app/workers/search_term_learning_tasks.py` | MODIFY | Three-pass extraction, tier-aware upsert |
| `app/ml/search_term_optimizer.py` | MODIFY | Tier-aware blending in `_apply_learning_adjustments()` |
| `app/workers/search_term_tasks.py` | MODIFY | Pass org_id + industry to optimizer |
| `app/workers/change_learning_tasks.py` | MODIFY | Three-pass extraction for change learnings |
| `app/ml/feedback_driven_training.py` | MODIFY | Tier-aware sample weighting and feature importance |
| `tests/test_search_term_loop.py` | MODIFY | Add tiered learning test cases |

---

## Open Questions

1. **Weight tuning**: 50/30/20 is the starting point. Should weights be configurable per-org in `organizations.settings` JSONB, or keep as code constants initially?
2. **Industry taxonomy**: Current `industry` values are freeform strings (`addiction_treatment`, `mental_health`, `healthcare`, `legal_services`). Should we standardize with an enum or keep flexible?
3. **Retraining scope**: Should model retraining (`feedback_driven_training.py`) eventually support per-org models, or stay global with tier-weighted sample weighting?
