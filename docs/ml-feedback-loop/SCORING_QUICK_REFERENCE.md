# Outcome Scoring - Quick Reference

## The 4 Metrics (40-30-20-10 Rule)

```
CONVERSIONS (40%) → Primary goal
CPA (30%)         → Efficiency
CTR (20%)         → Quality
CLICKS (10%)      → Traffic
```

---

## Is It POSITIVE?

### ✅ YES - Score > 0 when:
- **Conversions increase >5%** (most important)
- **OR CPA decreases >5%** (lower cost per lead)
- **AND/OR CTR increases >3%** (better quality)
- **AND/OR Clicks increase >5%** (more traffic)

### ❌ NO - Score < 0 when:
- **Conversions decrease >5%** (less important)
- **AND CPA increases >5%** (higher cost per lead)
- **AND CTR decreases >3%** (worse quality)
- **AND Clicks decrease >5%** (less traffic)

### ➖ NEUTRAL - Score = 0 when:
- Changes are too small
- Mixed positive/negative that cancel out
- No data available

---

## Scoring Breakdown

### Each metric contributes:
```
Conversions  change → ±0.40
CPA change           → ±0.30
CTR change           → ±0.20
Clicks change        → ±0.10
                     --------
Maximum Score:       ±1.00
```

---

## Real-World Example

**Your keyword changes:**
- Conversions: +10% ✅ → +0.40
- CPA: -5% ✅ → +0.30
- CTR: +4% ✅ → +0.20
- Clicks: +8% ✅ → +0.10
- **Total: +1.00 = POSITIVE** 🎉

**Another change:**
- Conversions: -8% ❌ → -0.40
- CPA: +12% ❌ → -0.30
- CTR: -2% (no change) → 0
- Clicks: -3% (no change) → 0
- **Total: -0.70 = NEGATIVE** ⚠️

**Mixed results:**
- Conversions: -12% ❌ → -0.40
- CPA: -20% ✅ → +0.30
- CTR: +10% ✅ → +0.20
- Clicks: +15% ✅ → +0.10
- **Total: +0.20 = POSITIVE** ✅ (Efficiency gains matter!)

---

## Key Takeaways

1. **Conversions are weighted heaviest** (40%)
   - More leads/conversions = primary goal

2. **Efficiency matters** (30%)
   - CPA improvements recognized even if volume flat

3. **Quality is important** (20%)
   - CTR improvements signal better ads

4. **Traffic is secondary** (10%)
   - Clicks matter but conversions matter more

5. **Thresholds vary**
   - Conversions/Clicks: ±5%
   - CPA: ±5%
   - CTR: ±3% (lower threshold)

---

## Works for ALL Change Types
- AD changes ✅
- Keyword changes ✅
- Budget changes ✅
- Asset changes ✅
- Campaign changes ✅
- Everything else ✅

---

## Files & References

- **Configuration:** `app/config/change_type_rules.py`
- **Implementation:** `app/routes/change_history_api.py`
- **Tests:** `test_new_scoring.py`
- **Details:** `OUTCOME_SCORING_IMPLEMENTATION.md`

---

**Current Status:** ✅ LIVE & TESTED
