# Phase 5: REST API Reference

## Overview

Phase 5 provides REST API endpoints for programmatic access to the keyword recommendation system. The APIs are designed to be consumed by the AI Analyst and other downstream systems.

**Base URL**: `/search-terms`
**Authentication**: API Key (via `X-API-Key` header)
**Response Format**: JSON

---

## Endpoints

### 1. Get Keyword Opportunities

Fetch search terms recommended as new keywords.

```
GET /search-terms/keyword-opportunities
```

**Query Parameters**:
- `campaign_id` (optional, int) - Filter by campaign ID
- `min_score` (optional, float, default 0) - Minimum opportunity score (0-100)
- `max_score` (optional, float, default 100) - Maximum opportunity score (0-100)
- `min_confidence` (optional, float, default 0) - Minimum confidence threshold (0-100)
- `status` (optional, string) - Filter by status: pending, implemented, rejected, archived, measured
- `limit` (optional, int, default 50, max 500) - Results per page
- `offset` (optional, int, default 0) - Pagination offset
- `sort_by` (optional, string, default "opportunity_score") - Sort by: opportunity_score, confidence, estimated_monthly_impact, created_at

**Response**:
```json
{
  "total_count": 1250,
  "count": 50,
  "offset": 0,
  "limit": 50,
  "recommendations": [
    {
      "id": 1,
      "campaign_id": 123,
      "campaign_name": "Search | Rehab Services",
      "search_term": "treatment programs",
      "opportunity_score": 88.5,
      "confidence": 92.0,
      "conversions": 45,
      "cost": 3200.50,
      "ctr": 3.2,
      "cpa": 71.12,
      "volume": 1200,
      "recommended_match_type": "phrase",
      "estimated_monthly_impact": 2340.50,
      "status": "pending",
      "created_at": "2025-12-01T10:30:00",
      "implemented_date": null,
      "measured_date": null,
      "actual_impact": null,
      "user_notes": null
    }
  ]
}
```

**Examples**:

Top 10 high-confidence keyword opportunities:
```
GET /search-terms/keyword-opportunities?min_score=80&min_confidence=85&limit=10&sort_by=opportunity_score
```

All pending keywords for a specific campaign:
```
GET /search-terms/keyword-opportunities?campaign_id=123&status=pending
```

Keywords sorted by estimated impact:
```
GET /search-terms/keyword-opportunities?sort_by=estimated_monthly_impact&limit=20
```

---

### 2. Get Keyword Opportunity Details

Get detailed information about a specific keyword recommendation.

```
GET /search-terms/keyword-opportunities/{recommendation_id}
```

**Response**:
```json
{
  "id": 1,
  "campaign_id": 123,
  "campaign_name": "Search | Rehab Services",
  "search_term": "treatment programs",
  "opportunity_score": 88.5,
  "confidence": 92.0,
  "conversions": 45,
  "cost": 3200.50,
  "ctr": 3.2,
  "cpa": 71.12,
  "volume": 1200,
  "recommended_match_type": "phrase",
  "estimated_monthly_impact": 2340.50,
  "status": "pending",
  "created_at": "2025-12-01T10:30:00",
  "implemented_date": null,
  "measured_date": null,
  "actual_impact": null,
  "user_notes": null
}
```

---

### 3. Update Keyword Opportunity Status

Update the status of a keyword recommendation (pending → implemented → measured → archived).

```
PUT /search-terms/keyword-opportunities/{recommendation_id}/status
```

**Request Body**:
```json
{
  "status": "implemented",
  "user_notes": "Added as phrase match, $5.00 bid"
}
```

**Status Values**:
- `pending` - Not yet implemented
- `implemented` - Added to campaign
- `measured` - Results have been measured (7+ days post-implementation)
- `rejected` - Decided not to add
- `archived` - No longer relevant

**Response**:
```json
{
  "success": true,
  "message": "Recommendation status updated to implemented",
  "updated_at": "2025-12-08T15:45:30"
}
```

---

### 4. Get Negative Keywords

Fetch search terms recommended to be blocked as negative keywords.

```
GET /search-terms/negative-keywords
```

**Query Parameters**:
- `campaign_id` (optional, int) - Filter by campaign ID
- `min_risk_score` (optional, float, default 0) - Minimum risk score (0-100)
- `max_risk_score` (optional, float, default 100) - Maximum risk score (0-100)
- `min_confidence` (optional, float, default 0) - Minimum confidence threshold (0-100)
- `status` (optional, string) - Filter by status: pending, implemented, rejected, archived, measured
- `limit` (optional, int, default 50, max 500) - Results per page
- `offset` (optional, int, default 0) - Pagination offset
- `sort_by` (optional, string, default "risk_score") - Sort by: risk_score, confidence, estimated_monthly_savings, created_at

**Response**:
```json
{
  "total_count": 450,
  "count": 50,
  "offset": 0,
  "limit": 50,
  "recommendations": [
    {
      "id": 100,
      "campaign_id": 123,
      "campaign_name": "Search | Rehab Services",
      "search_term": "cheap rehab",
      "risk_score": 92.0,
      "confidence": 88.5,
      "clicks": 340,
      "cost": 1200.00,
      "conversions": 0,
      "reason": "no_conversions",
      "recommended_match_type": "exact",
      "estimated_monthly_savings": 1200.00,
      "status": "pending",
      "created_at": "2025-12-01T10:30:00",
      "implemented_date": null,
      "measured_date": null,
      "actual_savings": null,
      "user_notes": null
    }
  ]
}
```

**Examples**:

Top 10 risky keywords to block:
```
GET /search-terms/negative-keywords?min_risk_score=85&min_confidence=80&limit=10&sort_by=risk_score
```

All negative keywords with highest potential savings:
```
GET /search-terms/negative-keywords?sort_by=estimated_monthly_savings&limit=20
```

Pending blocks for a campaign:
```
GET /search-terms/negative-keywords?campaign_id=123&status=pending
```

---

### 5. Get Negative Keyword Details

Get detailed information about a specific negative keyword recommendation.

```
GET /search-terms/negative-keywords/{recommendation_id}
```

**Response**: Same structure as individual negative keyword from GET list endpoint.

---

### 6. Update Negative Keyword Status

Update the status of a negative keyword recommendation.

```
PUT /search-terms/negative-keywords/{recommendation_id}/status
```

**Request Body**:
```json
{
  "status": "implemented",
  "user_notes": "Added as exact match negative keyword"
}
```

**Response**:
```json
{
  "success": true,
  "message": "Recommendation status updated to implemented",
  "updated_at": "2025-12-08T15:45:30"
}
```

---

### 7. Get Recommendation Statistics

Get aggregate statistics about keyword and negative keyword recommendations.

```
GET /search-terms/statistics
```

**Query Parameters**:
- `campaign_id` (optional, int) - Filter by campaign ID

**Response**:
```json
{
  "campaign_id": 123,
  "campaign_name": "Search | Rehab Services",
  "total_pending": 45,
  "total_implemented": 120,
  "total_rejected": 8,
  "total_archived": 15,
  "total_measured": 105,
  "total_estimated_monthly_impact": 8250.00,
  "total_estimated_monthly_savings": 4500.00,
  "measured_average_confidence": 87.3
}
```

**Examples**:

Overall statistics across all campaigns:
```
GET /search-terms/statistics
```

Statistics for a specific campaign:
```
GET /search-terms/statistics?campaign_id=123
```

---

## Common Use Cases

### Use Case 1: AI Analyst - Find Top Keywords to Add

```bash
curl -X GET "http://api.clearpath.com/search-terms/keyword-opportunities?min_score=85&min_confidence=80&limit=10&sort_by=estimated_monthly_impact" \
  -H "X-API-Key: YOUR_API_KEY"
```

The AI Analyst uses this to:
1. Fetch the top 10 keyword opportunities by estimated impact
2. Filter to only high-confidence recommendations
3. Present them in order of ROI impact
4. Allow user to implement them

### Use Case 2: Budget Optimization - Find Wasteful Keywords

```bash
curl -X GET "http://api.clearpath.com/search-terms/negative-keywords?min_risk_score=80&sort_by=estimated_monthly_savings&limit=5" \
  -H "X-API-Key: YOUR_API_KEY"
```

The AI Analyst uses this to:
1. Identify the highest-waste keywords to block
2. Calculate total potential monthly savings
3. Recommend blocking strategy with cost impact
4. Track implementation status

### Use Case 3: Track Recommendation Status

```bash
# Mark keyword as implemented
curl -X PUT "http://api.clearpath.com/search-terms/keyword-opportunities/456/status" \
  -H "X-API-Key: YOUR_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "status": "implemented",
    "user_notes": "Added with $4.50 bid"
  }'

# Later, mark as measured after 7 days
curl -X PUT "http://api.clearpath.com/search-terms/keyword-opportunities/456/status" \
  -H "X-API-Key: YOUR_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "status": "measured",
    "user_notes": "Measured: 12 conversions, $142 cost"
  }'
```

### Use Case 4: Campaign Analysis

```bash
curl -X GET "http://api.clearpath.com/search-terms/statistics?campaign_id=123" \
  -H "X-API-Key: YOUR_API_KEY"
```

The AI Analyst uses this to:
1. Show campaign-specific recommendation metrics
2. Display implementation progress
3. Calculate expected ROI from pending recommendations
4. Identify campaigns that need attention

---

## Response Codes

| Code | Meaning |
|------|---------|
| 200 | Success - Request completed successfully |
| 400 | Bad Request - Invalid parameters or request format |
| 401 | Unauthorized - Missing or invalid API key |
| 404 | Not Found - Recommendation ID doesn't exist |
| 500 | Server Error - Internal application error |
| 503 | Service Unavailable - Database connection issue |

---

## Error Responses

```json
{
  "detail": "Recommendation not found"
}
```

---

## Rate Limiting

Currently no rate limits are enforced. Each API key has full access to all recommendations.

---

## Data Consistency

- **Score Ranges**: All opportunity and risk scores are 0-100
- **Confidence**: All confidence values are 0-100
- **Currency**: All monetary values are in USD
- **Timestamps**: All timestamps are ISO 8601 format (UTC)
- **Status Values**: pending, implemented, rejected, archived, measured

---

## Integration Example (Python)

```python
import requests
import json

API_KEY = "your_api_key_here"
BASE_URL = "http://api.clearpath.com"

def get_top_keywords(campaign_id=None, limit=10):
    """Fetch top keyword opportunities"""
    params = {
        "min_score": 80,
        "min_confidence": 85,
        "limit": limit,
        "sort_by": "estimated_monthly_impact"
    }
    if campaign_id:
        params["campaign_id"] = campaign_id

    response = requests.get(
        f"{BASE_URL}/search-terms/keyword-opportunities",
        params=params,
        headers={"X-API-Key": API_KEY}
    )
    return response.json()

def get_budget_wasters(campaign_id=None, limit=5):
    """Find keywords to block for budget optimization"""
    params = {
        "min_risk_score": 80,
        "sort_by": "estimated_monthly_savings",
        "limit": limit
    }
    if campaign_id:
        params["campaign_id"] = campaign_id

    response = requests.get(
        f"{BASE_URL}/search-terms/negative-keywords",
        params=params,
        headers={"X-API-Key": API_KEY}
    )
    return response.json()

def mark_implemented(recommendation_id, notes=""):
    """Mark recommendation as implemented"""
    response = requests.put(
        f"{BASE_URL}/search-terms/keyword-opportunities/{recommendation_id}/status",
        json={"status": "implemented", "user_notes": notes},
        headers={"X-API-Key": API_KEY}
    )
    return response.json()

# Usage
top_keywords = get_top_keywords(campaign_id=123)
print(f"Found {top_keywords['count']} top keywords")
for kw in top_keywords['recommendations']:
    print(f"  - {kw['search_term']}: Score {kw['opportunity_score']}, Impact ${kw['estimated_monthly_impact']}")
```

---

## Architecture

The REST API is built with FastAPI and provides:

- **Type Safety**: Pydantic models for request/response validation
- **Authentication**: API key verification on every request
- **Filtering**: Flexible query parameters for all endpoints
- **Pagination**: Configurable limit/offset for large datasets
- **Error Handling**: Comprehensive HTTP status codes and error messages
- **Performance**: Indexed database queries for fast response times
- **Documentation**: Auto-generated OpenAPI/Swagger docs at `/docs`

---

## Next Steps

Phase 6 will add:
- Unit tests for all API endpoints
- Integration tests with the AI Analyst
- Performance benchmarks
- Rate limiting and quotas
- Request logging and monitoring

Phase 7 will deploy to AWS with:
- CloudFront CDN for API caching
- RDS for production database
- CloudWatch for monitoring
- API Gateway for rate limiting

