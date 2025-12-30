# Ad Group Cost Categorization Logic

## Overview

This document describes the ad group cost categorization logic that was implemented to automatically categorize ad groups when recommendations are given.

## Categorization Rules

When a recommendation is created, the system automatically categorizes the ad group based on cost thresholds:

```
IF cost <= $500      → "Good Lead Cost"
ELSE IF cost <= $2,500   → "Good VOB Cost"
ELSE IF cost <= $10,000  → "Good Admit Cost"
ELSE                      → "Too Expensive"
```

## Implementation Details

### Files Created

1. **`app/utils/ad_group_categorizer.py`** - Core categorization logic
   - `AdGroupCostCategorizer` class with static methods
   - `categorize_recommendation_cost()` helper function
   - Support for extracting cost from various metric types

2. **`alembic/versions/005_add_cost_category_to_recommendations.py`** - Database migration
   - Adds `cost_category` column to `recommendation_feedback` table
   - Creates index on `cost_category` for fast filtering

3. **`test_ad_group_categorizer.py`** - Comprehensive test suite
   - 40+ test cases covering all scenarios
   - Edge case testing
   - All tests passing ✓

### Files Modified

1. **`app/models/recommendation_feedback.py`**
   - Added `cost_category` field to SQLAlchemy model
   - Indexed for efficient queries

2. **`app/routes/recommendation_feedback_api.py`**
   - Added import for categorization logic
   - Updated `create_recommendation()` endpoint to categorize cost
   - Added `cost_category` to `RecommendationResponse` Pydantic model
   - Updated logging to include cost_category

3. **`app/routes/call_analysis_api.py`**
   - Added import for categorization logic
   - Integrated categorization into recommendation parsing (lines 722-726)
   - Cost category included in recommendations_saved list
   - Updated logging with cost_category info

## API Integration

### When Creating Recommendations

The cost categorization happens automatically in two places:

#### 1. Chat Analysis Endpoint (`/call-analysis/chat`)
- When Claude AI generates recommendations
- Cost category is determined and stored
- Returned in the recommendations_saved list

```python
cost_category = categorize_recommendation_cost(
    recommendation_data=None,
    ad_group_name=target_campaign_name
)

recommendation = RecommendationFeedback(
    # ... other fields ...
    cost_category=cost_category
)
```

#### 2. Manual Creation Endpoint (`/recommendations/feedback`)
- When manually creating recommendations via API
- Cost extracted from recommendation_data if available
- Falls back to provided cost_value parameter

### API Responses

All recommendation endpoints now include `cost_category`:

```json
{
  "id": 123,
  "campaign_name": "Addiction Treatment",
  "recommendation_type": "Scale Campaign",
  "recommendation_text": "Scale up this high-performing ad group",
  "cost_category": "Good Lead Cost",
  "confidence_score": 0.85,
  "feedback_status": "pending"
}
```

## Usage

### In Python Code

```python
from app.utils.ad_group_categorizer import (
    AdGroupCostCategorizer,
    categorize_recommendation_cost
)

# Option 1: Direct categorization by cost
category = AdGroupCostCategorizer.categorize_by_cost(300)
# Result: "Good Lead Cost"

# Option 2: Get detailed information
details = AdGroupCostCategorizer.get_category_with_details(1500)
# Result: {
#     "category": "Good VOB Cost",
#     "is_good": True,
#     "threshold_met": "vob",
#     "below_best": 1000.0,
#     "cost": 1500
# }

# Option 3: Categorize full ad group
result = AdGroupCostCategorizer.categorize_ad_group(
    ad_group_name="Addiction Treatment - Local",
    cost=500,
    cost_per_lead=25,
    cost_per_conversion=50
)
# Uses first available metric in priority order

# Option 4: Extract from recommendation data
category = categorize_recommendation_cost(
    recommendation_data={"cost": 5000, "keyword": "rehab"},
    ad_group_name="My Campaign"
)
```

## Cost Threshold Meanings

| Category | Threshold | Meaning |
|----------|-----------|---------|
| **Good Lead Cost** | ≤ $500 | Excellent cost per lead - most efficient |
| **Good VOB Cost** | ≤ $2,500 | Good cost for VOB (verification of benefits) |
| **Good Admit Cost** | ≤ $10,000 | Acceptable cost per admission/conversion |
| **Too Expensive** | > $10,000 | Cost exceeds reasonable thresholds |

## Metric Priority

When categorizing, the system tries metrics in this order:

1. **total_cost** - Total spend on the ad group
2. **cost_per_lead** - Cost to generate one lead
3. **cost_per_conversion** - Cost to generate one conversion
4. **cpc/cpl** - Alternative cost metric names

The first available metric is used for categorization.

## Database

### Migration

Run the migration to add the cost_category column:

```bash
alembic upgrade head
```

This creates:
- `cost_category` VARCHAR(50) column
- Index on `cost_category` for fast filtering

### Querying

```python
# Get all good cost recommendations
good_recs = db.query(RecommendationFeedback).filter(
    RecommendationFeedback.cost_category.in_([
        "Good Lead Cost",
        "Good VOB Cost",
        "Good Admit Cost"
    ])
).all()

# Get expensive recommendations
expensive = db.query(RecommendationFeedback).filter(
    RecommendationFeedback.cost_category == "Too Expensive"
).all()

# Group by cost category
from sqlalchemy import func
stats = db.query(
    RecommendationFeedback.cost_category,
    func.count(RecommendationFeedback.id)
).group_by(RecommendationFeedback.cost_category).all()
```

## Frontend Integration

The frontend now receives cost_category in all recommendation endpoints:

```javascript
// GET /recommendations/feedback
[
  {
    id: 1,
    recommendation_type: "Scale Campaign",
    cost_category: "Good Lead Cost",
    confidence_score: 0.85,
    // ... other fields
  }
]
```

Can be used to:
- Display cost category badge
- Filter recommendations by cost efficiency
- Prioritize "Good" vs "Too Expensive" recommendations
- Show cost-based insights

## Testing

Comprehensive test suite included in `test_ad_group_categorizer.py`:

```bash
python3 test_ad_group_categorizer.py
```

Tests cover:
- Basic categorization at all thresholds
- Boundary conditions (exact thresholds, just above/below)
- Multiple metric types
- Full ad group categorization
- Cost extraction from recommendation data
- Edge cases (zero, negative costs)

**Result: 40+ tests, all passing ✓**

## Logging

All categorization operations are logged:

```
Created recommendation {id} for user {user_id}, campaign {campaign_id}, cost_category=Good Lead Cost
Could not categorize cost for ad group: Campaign Name (when no cost data available)
```

## Future Enhancements

Potential improvements:

1. **Dynamic Thresholds** - Allow thresholds to be configured per user/campaign
2. **Historical Baselines** - Compare cost to user's historical average
3. **Industry Benchmarks** - Compare to industry standards
4. **Recommendation Boost** - Higher confidence for "good" cost categories
5. **Cost Trend Analysis** - Track cost category changes over time
6. **Alert Generation** - Auto-alert when recommendation moves to "Too Expensive"

## Performance Considerations

- `cost_category` is indexed for fast filtering
- Categorization is O(1) - simple if/else logic
- No database calls required during categorization
- Minimal performance impact on recommendation creation

## Backward Compatibility

- Existing recommendations without cost_category will have NULL value
- API responses handle nullable cost_category gracefully
- No breaking changes to existing endpoints
- New column is optional (nullable=True)
