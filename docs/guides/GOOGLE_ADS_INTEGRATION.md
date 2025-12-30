# Google Ads API Integration

## Overview

The system now automatically checks Google Ads to prevent duplicate recommendations. When you ask the AI to pause a keyword or adjust bids, it first checks whether that action has already been taken in Google Ads, preventing redundant recommendations.

## What This Solves

**Before**: System could recommend pausing a keyword that was already paused in Google Ads, leading to wasted analyst time.

**After**: System checks Google Ads first, knows keyword is already paused, and doesn't make the redundant recommendation.

## How It Works

### 1. Keyword Status Checking

When a "Pause Keyword" recommendation is being considered:

```
User asks: "What keywords in Wellness Haven are underperforming?"
↓
AI generates recommendation: "Pause 'addiction treatment local'"
↓
System checks Google Ads: Is this keyword paused?
↓
If YES: Marks as conflict → Shows warning → Doesn't recommend
If NO: Allows recommendation to proceed
```

### 2. Bid Adjustment Validation

When a "Bid Adjustment" recommendation is being considered:

```
User asks: "Should we adjust bids?"
↓
AI generates recommendation: "Increase bid for 'drug rehab centers'"
↓
System checks Google Ads: Does this keyword exist?
↓
If NO: Marks as conflict → Shows warning
If YES: Allows recommendation to proceed
```

### 3. Integration with Conflict Detection

Google Ads status checks are integrated into the existing conflict detection system:

- **30-day lookback**: Prevents recommending same action twice within 30 days
- **Google Ads real-time**: Prevents recommending paused keywords or non-existent keywords
- **Combined severity**: Higher severity if keyword paused in Google Ads (recent action)

## Configuration

### Environment Variables

Add these to your `.env` file to enable Google Ads integration:

```bash
# Google Ads API Credentials
GOOGLE_ADS_DEVELOPER_TOKEN=your_developer_token_here
GOOGLE_ADS_CLIENT_ID=your_client_id_here
GOOGLE_ADS_CLIENT_SECRET=your_client_secret_here
GOOGLE_ADS_REFRESH_TOKEN=your_refresh_token_here
GOOGLE_ADS_CUSTOMER_ID=1234567890  # Your Google Ads customer ID (without hyphens)
GOOGLE_ADS_LOGIN_CUSTOMER_ID=0987654321  # Optional: MCC account ID if using manager account
```

### Getting Google Ads Credentials

1. **Create OAuth 2.0 Credentials**:
   - Go to [Google Cloud Console](https://console.cloud.google.com/)
   - Create a new project
   - Enable Google Ads API
   - Create OAuth 2.0 credentials (Desktop app)
   - Download client ID and secret

2. **Generate Refresh Token**:
   ```bash
   # Use Google's OAuth 2.0 playground or OAuth library to generate refresh token
   # See: https://developers.google.com/google-ads/api/docs/oauth/overview
   ```

3. **Get Developer Token**:
   - Go to [Google Ads API Dashboard](https://ads.google.com/aw/apicenter)
   - Request a developer token (requires Google Ads account)

4. **Get Customer ID**:
   - In Google Ads interface: Click account name → Account settings
   - Customer ID is shown at the top (e.g., 123-456-7890)
   - Remove hyphens for use in API: 1234567890

## API Usage

### GoogleAdsService Methods

```python
from app.services.google_ads_service import GoogleAdsService

# Check if keyword is paused
is_paused = GoogleAdsService.is_keyword_paused("addiction treatment")
# Returns: True, False, or None (if not found/error)

# Get full keyword status
status = GoogleAdsService.get_keyword_status("addiction treatment")
# Returns: {
#   "found": True,
#   "keyword_text": "addiction treatment",
#   "status": "enabled",  # or "paused" or "removed"
#   "bid_dollars": 2.50,
#   "ad_group_id": 12345,
#   "ad_group_name": "Addiction Treatment - Local",
#   "quality_score": 8
# }

# Validate pause recommendation
validation = GoogleAdsService.validate_pause_recommendation("addiction treatment")
# Returns: {
#   "valid": False,  # Don't pause if already paused
#   "reason": "Keyword is already paused in Google Ads",
#   "current_status": "paused"
# }

# Validate bid adjustment recommendation
validation = GoogleAdsService.validate_bid_adjustment_recommendation("addiction treatment")
# Returns: {
#   "valid": True,
#   "reason": "Keyword found and enabled",
#   "current_bid": 2.50,
#   "current_status": "enabled"
# }

# Get all keywords in an ad group
keywords = GoogleAdsService.get_ad_group_keywords(12345)
# Returns: [
#   {"keyword_text": "addiction treatment", "status": "enabled", "bid_dollars": 2.50},
#   {"keyword_text": "drug rehab", "status": "paused", "bid_dollars": 1.50}
# ]
```

### Conflict Detection with Google Ads

```python
from app.utils.recommendation_conflict_checker import RecommendationConflictChecker

# Check conflicts (includes Google Ads status)
result = RecommendationConflictChecker.check_conflicts(
    db=db_session,
    user_id=user_id,
    campaign_id=campaign_id,
    recommendation_type='Pause Keyword',
    recommendation_text='Pause [addiction treatment]',
    recommendation_data=None,
    check_google_ads=True  # Enable Google Ads checking
)

# Returns: {
#   "has_conflict": True,
#   "conflicts": [
#     {
#       "type": "Google Ads Status",
#       "text": "These keywords are already paused in Google Ads: addiction treatment",
#       "status": "active",
#       "days_ago": 0,
#       "source": "google_ads"  # Identifies as Google Ads conflict
#     }
#   ],
#   "severity": "high",  # Google Ads conflicts are high severity
#   "message": "Keyword 'addiction treatment' is already paused in Google Ads",
#   "google_ads_conflict": {
#     "has_conflict": True,
#     "keywords": ["addiction treatment"],
#     "message": "These keywords are already paused in Google Ads: addiction treatment"
#   }
# }
```

## API Response Format

### Chat Analysis Endpoint Response

When asking about recommendations, the response now includes Google Ads conflict information:

```json
{
  "status": "success",
  "message": "Analysis complete",
  "recommendations_saved": [
    {
      "type": "Pause Keyword",
      "text": "Pause 'addiction treatment' - high cost per lead",
      "confidence": 0.85,
      "cost_category": "Too Expensive",
      "has_conflict": true,
      "conflict_severity": "high",
      "conflict_message": "Keyword 'addiction treatment' is already paused in Google Ads"
    }
  ],
  "conflict_summary": {
    "total_conflicts": 1,
    "by_severity": {
      "high": 1,
      "medium": 0,
      "low": 0,
      "none": 2
    },
    "by_source": {
      "google_ads": 1,
      "recent_recommendations": 0
    },
    "conflicts_detail": [
      {
        "recommendation_type": "Pause Keyword",
        "has_conflict": true,
        "conflict_source": "google_ads",
        "conflict_message": "Keyword 'addiction treatment' is already paused in Google Ads"
      }
    ]
  }
}
```

## Behavior

### When Google Ads Client Is Configured

✅ Checks Google Ads on every pause keyword recommendation
✅ Checks keyword existence on every bid adjustment recommendation
✅ Combines with database conflict checking for comprehensive analysis
✅ Sets high severity for keywords already paused in Google Ads
✅ Returns detailed conflict information to user

### When Google Ads Client Is NOT Configured

✅ System continues to work normally
✅ Only checks database for recent recommendations (30-day lookback)
✅ Logs warning that Google Ads not configured
✅ Recommendation still proceeds (no blocking)

### Error Handling

If Google Ads API call fails:
- Gracefully falls back to database checking only
- Logs error for debugging
- Continues recommendation process
- Does not block recommendation

## Files

| File | Purpose |
|------|---------|
| `app/integrations/google_ads_client.py` | Core Google Ads API client with authentication |
| `app/services/google_ads_service.py` | High-level service layer for validation |
| `app/utils/recommendation_conflict_checker.py` | Enhanced with Google Ads status checking |
| `test_google_ads_integration.py` | 24 comprehensive tests (all passing) |

## Testing

Run the test suite:

```bash
python3 test_google_ads_integration.py
```

**Test Results:**
- ✓ GoogleAdsService initialization and authentication
- ✓ Keyword pause status checking
- ✓ Keyword status retrieval (bid, ad group, quality score, etc.)
- ✓ Pause recommendation validation
- ✓ Bid adjustment recommendation validation
- ✓ Ad group keywords fetching
- ✓ Integration with conflict detection
- ✓ Error handling and graceful degradation
- ✓ Multiple keywords handling
- ✓ Google Ads check enable/disable

**Total: 24 tests, all passing ✓**

## Examples

### Example 1: Preventing Duplicate Pause Recommendation

**User Question:**
```
"What keywords in the Addiction Treatment campaign are underperforming?"
```

**System Process:**
1. User submits question to `/call-analysis/chat`
2. AI generates recommendation: "Pause 'addiction treatment - local'"
3. Conflict checker extracts keyword: ["addiction treatment - local"]
4. Checks database: No recent "Pause Keyword" recommendations in 30 days
5. Checks Google Ads: Calls `is_keyword_paused("addiction treatment - local")`
6. Google Ads returns: True (already paused)
7. Conflict detected: Marks as "Google Ads Status" conflict with severity "high"
8. Response includes conflict warning

**User Sees:**
```
Recommendation: Pause 'addiction treatment - local'
⚠️ Conflict Detected (HIGH SEVERITY)
This keyword is already paused in Google Ads
```

### Example 2: Validating Bid Adjustment

**User Question:**
```
"Should we increase bids on any high-performing keywords?"
```

**System Process:**
1. AI generates recommendation: "Increase bid for 'drug rehab centers'"
2. Conflict checker extracts keyword: ["drug rehab centers"]
3. Checks database: No recent "Bid Adjustment" recommendations
4. Checks Google Ads: Calls `get_keyword_status("drug rehab centers")`
5. Google Ads returns: {found: true, status: "enabled", bid_dollars: 1.50}
6. No conflict: Keyword exists and is active
7. Recommendation proceeds

**User Sees:**
```
Recommendation: Increase bid for 'drug rehab centers'
✓ No conflicts detected
Current bid in Google Ads: $1.50
Suggested new bid: $2.00
```

### Example 3: When Google Ads Not Configured

**Scenario:**
Developer hasn't set up Google Ads credentials yet.

**System Behavior:**
- Logs: "Google Ads client not configured, skipping pause check"
- Continues to check database conflicts (30-day lookback)
- Recommendations proceed normally
- No error to user

**Status Messages in Logs:**
```
2025-11-28 10:30:15 | WARNING | Google Ads client not configured, skipping pause check
2025-11-28 10:30:16 | INFO | Checking recent recommendations for campaign 123...
2025-11-28 10:30:17 | INFO | No conflicts found in recent history
```

## Performance Impact

- **Keyword Status Check**: ~200-500ms per keyword (Google Ads API call)
- **Multiple Keywords**: Checked sequentially, ~200-500ms per keyword
- **Caching**: Could add Redis caching to reduce API calls
- **Async Processing**: Could move to background job for slower check

Current approach is synchronous for accuracy, but can be optimized if latency becomes issue.

## Troubleshooting

### "Google Ads client not configured" Warning

**Issue**: System is not connecting to Google Ads API

**Solutions**:
1. Check `.env` file has all required variables:
   - GOOGLE_ADS_DEVELOPER_TOKEN
   - GOOGLE_ADS_CLIENT_ID
   - GOOGLE_ADS_CLIENT_SECRET
   - GOOGLE_ADS_REFRESH_TOKEN
   - GOOGLE_ADS_CUSTOMER_ID

2. Verify credentials are correct:
   ```python
   from app.services.google_ads_service import GoogleAdsService
   status = GoogleAdsService.get_keyword_status("test keyword")
   # If returns None, check logs for specific error
   ```

3. Check logs for OAuth errors:
   ```bash
   docker logs clearpath-backend | grep "Google Ads"
   ```

### "Keyword not found" When It Should Exist

**Possible Causes**:
1. Keyword text doesn't match exactly (case-sensitive, punctuation, spacing)
2. Keyword belongs to different customer ID
3. Keyword was removed in Google Ads
4. Permission issues with OAuth token

**Debug**:
```python
from app.services.google_ads_service import GoogleAdsService
status = GoogleAdsService.get_keyword_status("exact keyword text")
print(status)  # Check returned status
```

### API Rate Limiting

**Issue**: Too many Google Ads API calls causing rate limit errors

**Solution**: Implement caching or batch operations
```python
# Future enhancement: Add Redis caching
# from app.cache.google_ads_cache import get_cached_keyword_status
# status = get_cached_keyword_status(keyword, ttl=3600)
```

## Future Enhancements

1. **Caching**: Add Redis cache to reduce API calls
   - Cache keyword status for 1-24 hours
   - Significant performance improvement

2. **Batch Operations**: Check multiple keywords in parallel
   - Async processing
   - Better for large ad groups

3. **Sync Service**: Background job to sync Google Ads data
   - Periodically update keyword status
   - Build local database of keyword info
   - Reduce real-time API calls

4. **Metrics Integration**: Pull performance metrics from Google Ads
   - Historical performance data
   - Quality score tracking
   - Bid history

5. **Automation**: Auto-implement recommendations in Google Ads
   - Instead of just warning, automatically pause/adjust
   - Two-stage approval: AI recommends, user confirms, system implements

## Support

For issues or questions:
1. Check logs: `docker logs clearpath-backend | grep -i "google"`
2. Review test suite: `test_google_ads_integration.py`
3. Check configuration: Verify all env vars are set
4. See GoogleAdsService docstrings: `app/services/google_ads_service.py`

---

**Status:** ✓ Complete and tested
**Tests:** 24 passing
**Integration:** Fully integrated with conflict detection system
**Date:** 2025-11-28
**Version:** 1.0
