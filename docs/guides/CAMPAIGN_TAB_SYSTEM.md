# Campaign Tab System - Comprehensive Overview

## 🎯 Overview

The Campaign Tab System provides a unified view of all your Google Ads campaigns, linking marketing performance data with campaign alerts in a single interface.

**Status**: ✅ Complete and tested
**Date**: 2025-11-03

---

## ✨ Features

### 1. Comprehensive Campaign Data
Each campaign displays:
- **Campaign Details**: ID, name, date range
- **Performance Metrics**: Impressions, clicks, conversions, CTR, CPC, ROAS
- **Structure**: Number of ad groups and data records
- **Alert Status**: Active alerts, paused alerts, alert conditions

### 2. Real-Time Alert Integration
- See which campaigns have active alerts
- View alert conditions and notification settings
- Identify campaigns without monitoring
- Track alert history per campaign

### 3. Multi-Database Architecture
- Marketing data from `clarion_postgres.ad_group_performance`
- Alert data from `clearpath_app_db.campaign_alerts`
- Seamlessly joined in a single API response

---

## 📊 API Endpoints

### 1. Get All Campaigns with Details

**GET** `/api/v1/notifications/campaigns/details`

Returns comprehensive information for all campaigns with metrics and alerts.

**Response:**
```json
[
  {
    "campaign_id": 22396777377,
    "campaign_name": "Wellness Haven | Leads-Search - CPTS",
    "metrics": {
      "total_impressions": 32346,
      "total_clicks": 1461,
      "total_conversions": 131.5,
      "avg_ctr": 0.05,
      "avg_cpc": 68.67,
      "avg_roas": 1.42,
      "total_records": 145,
      "ad_group_count": 4,
      "date_range_start": "2025-05-27T00:00:00",
      "date_range_end": "2025-11-03T00:00:00"
    },
    "alerts": [
      {
        "id": 3,
        "user_id": 1,
        "campaign_id": 22396777377,
        "campaign_name": "Wellness Haven | Leads-Search - CPTS",
        "alert_type": "cost",
        "threshold_value": 1000.0,
        "comparison_operator": ">",
        "is_active": true,
        "notification_method": "both",
        "created_at": "2025-11-03T...",
        "updated_at": "2025-11-03T..."
      }
    ],
    "has_active_alerts": true,
    "total_alerts": 1
  }
]
```

---

### 2. Get Single Campaign Details

**GET** `/api/v1/notifications/campaigns/{campaign_id}/details`

Returns detailed information for a specific campaign.

**Example:** `GET /api/v1/notifications/campaigns/22396777377/details`

**Response:** Same structure as above, but for a single campaign.

---

## 📋 Data Structure

### Campaign Metrics Schema

```typescript
interface CampaignMetrics {
  total_impressions: number;      // Sum of all impressions
  total_clicks: number;            // Sum of all clicks
  total_conversions: number;       // Sum of all conversions
  avg_ctr: number;                 // Average click-through rate (%)
  avg_cpc: number;                 // Average cost per click ($)
  avg_roas: number;                // Average return on ad spend
  total_records: number;           // Number of data records
  ad_group_count: number;          // Number of ad groups
  date_range_start: string;        // First date in dataset
  date_range_end: string;          // Last date in dataset
}
```

### Campaign Detail Schema

```typescript
interface CampaignDetail {
  campaign_id: number;
  campaign_name: string;
  metrics: CampaignMetrics;
  alerts: CampaignAlert[];         // Array of alerts for this campaign
  has_active_alerts: boolean;      // Quick check for active alerts
  total_alerts: number;            // Total number of alerts
}
```

---

## 🎨 Frontend Integration

### Tab Component Structure

```typescript
// Fetch all campaigns with details
const response = await fetch('/api/v1/notifications/campaigns/details', {
  headers: {
    'Authorization': `Bearer ${token}`
  }
});

const campaigns = await response.json();

// Render tabs
<Tabs>
  {campaigns.map(campaign => (
    <Tab
      key={campaign.campaign_id}
      label={campaign.campaign_name}
      badge={campaign.has_active_alerts ? campaign.total_alerts : null}
    >
      <CampaignOverview campaign={campaign} />
    </Tab>
  ))}
</Tabs>
```

### Campaign Overview Component

```typescript
interface CampaignOverviewProps {
  campaign: CampaignDetail;
}

function CampaignOverview({ campaign }: CampaignOverviewProps) {
  return (
    <div>
      {/* Header */}
      <CampaignHeader
        name={campaign.campaign_name}
        id={campaign.campaign_id}
        dateRange={`${campaign.metrics.date_range_start} - ${campaign.metrics.date_range_end}`}
      />

      {/* Metrics Grid */}
      <MetricsGrid>
        <MetricCard
          title="Impressions"
          value={campaign.metrics.total_impressions.toLocaleString()}
        />
        <MetricCard
          title="Clicks"
          value={campaign.metrics.total_clicks.toLocaleString()}
        />
        <MetricCard
          title="Conversions"
          value={campaign.metrics.total_conversions.toFixed(1)}
        />
        <MetricCard
          title="CTR"
          value={`${campaign.metrics.avg_ctr.toFixed(2)}%`}
        />
        <MetricCard
          title="CPC"
          value={`$${campaign.metrics.avg_cpc.toFixed(2)}`}
        />
        <MetricCard
          title="ROAS"
          value={`${campaign.metrics.avg_roas.toFixed(2)}x`}
        />
      </MetricsGrid>

      {/* Alerts Section */}
      <AlertsSection>
        <h3>Campaign Alerts ({campaign.total_alerts})</h3>
        {campaign.alerts.length > 0 ? (
          <AlertList alerts={campaign.alerts} />
        ) : (
          <EmptyState message="No alerts configured" />
        )}
      </AlertsSection>

      {/* Ad Groups */}
      <AdGroupsSection count={campaign.metrics.ad_group_count} />
    </div>
  );
}
```

---

## 🔥 Use Cases

### 1. Campaign Dashboard
Display all campaigns in tabs with quick performance overview:
```
┌─────────────────────────────────────────────────────────┐
│ [Campaign 1] [Campaign 2] [Campaign 3] [Campaign 4] 🔔  │
├─────────────────────────────────────────────────────────┤
│                                                         │
│  Wellness Haven | Leads-Search - CPTS                  │
│  Campaign ID: 22396777377                              │
│  Date Range: 2025-05-27 to 2025-11-03                 │
│                                                         │
│  ┌───────────┬───────────┬───────────┬───────────┐    │
│  │32.3K      │1,461      │131.5      │0.05%      │    │
│  │Impressions│Clicks     │Conversions│CTR        │    │
│  └───────────┴───────────┴───────────┴───────────┘    │
│                                                         │
│  🔔 Active Alerts (1):                                 │
│  ✅ Cost > $1,000 → Email + In-App                     │
│                                                         │
└─────────────────────────────────────────────────────────┘
```

### 2. Alert Management View
Show campaigns that need alert configuration:
```typescript
// Get campaigns without alerts
const campaignsNeedingAlerts = campaigns.filter(c => c.total_alerts === 0);

// Highlight campaigns with active alerts
const alertedCampaigns = campaigns.filter(c => c.has_active_alerts);
```

### 3. Performance Comparison
Compare metrics across campaigns:
```typescript
// Sort by ROAS
const topPerformers = campaigns.sort((a, b) =>
  b.metrics.avg_roas - a.metrics.avg_roas
);

// Find campaigns with low CTR
const needsOptimization = campaigns.filter(c =>
  c.metrics.avg_ctr < 0.05
);
```

---

## 📈 Sample Data

Based on your current Google Ads data:

| Campaign | Impressions | Clicks | Conversions | ROAS | Alerts |
|----------|-------------|--------|-------------|------|--------|
| Wellness Haven \| Leads-Search - CPTS | 32,346 | 1,461 | 131.5 | 1.42x | ✅ 1 |
| _CPTS \| Search \| Residential & Inpatient Rehab | 36,064 | 1,441 | 105.0 | 0.78x | ❌ 0 |
| ForwardRecovery\|CPTS \| Search Campaign | 3,285 | 565 | 3.0 | 0.24x | ❌ 0 |
| CPTS \| Search Campaign | 3,904 | 216 | 7.0 | 0.22x | ❌ 0 |

**Totals:**
- 4 campaigns
- 75,599 total impressions
- 3,683 total clicks
- 246.5 total conversions
- 4.87% overall CTR

---

## 🧪 Testing

### Run Test Script

```bash
python3 scripts/test_campaign_tabs.py
```

**Output shows:**
- All campaigns with metrics
- Alert status for each campaign
- Overall performance summary
- Campaigns without alerts

### API Testing

```bash
# Get all campaigns with details
curl -X GET "http://localhost:8000/api/v1/notifications/campaigns/details" \
  -H "Authorization: Bearer <your_token>"

# Get specific campaign
curl -X GET "http://localhost:8000/api/v1/notifications/campaigns/22396777377/details" \
  -H "Authorization: Bearer <your_token>"
```

---

## 🎯 Best Practices

### 1. Alert Configuration
- Set up alerts for campaigns with high spend
- Monitor ROAS for campaigns with conversions
- Track CTR for awareness campaigns
- Watch conversion rates for lead generation

### 2. Tab Organization
- Sort campaigns by importance (spend, conversions, etc.)
- Badge tabs with alert count
- Highlight tabs with active alerts
- Group similar campaigns

### 3. Performance Monitoring
- Compare metrics across date ranges
- Track trends over time
- Identify underperforming campaigns
- Optimize based on data

---

## 🔄 Data Flow

```
┌──────────────────────────────────────┐
│  Frontend Request                     │
│  GET /campaigns/details               │
└──────────────┬───────────────────────┘
               │
               ▼
┌──────────────────────────────────────┐
│  Backend API                          │
│  notification_api.py                  │
└──────────┬───────────┬───────────────┘
           │           │
           ▼           ▼
  ┌────────────┐  ┌─────────────┐
  │ Marketing  │  │ Application │
  │ Database   │  │ Database    │
  │            │  │             │
  │ google_ads │  │ campaign_   │
  │ _data      │  │ alerts      │
  └────────────┘  └─────────────┘
           │           │
           └─────┬─────┘
                 │
                 ▼
       ┌──────────────────┐
       │ Combined Response │
       │ Metrics + Alerts  │
       └──────────────────┘
```

---

## 📝 Files Modified

| File | Changes |
|------|---------|
| [app/routes/notification_api.py](../app/routes/notification_api.py) | Added `CampaignMetrics` and `CampaignDetailResponse` schemas<br>Added `GET /campaigns/details` endpoint<br>Added `GET /campaigns/{campaign_id}/details` endpoint |
| [scripts/test_campaign_tabs.py](../scripts/test_campaign_tabs.py) | New test script for campaign tab system |

---

## 🚀 Next Steps

### Immediate
1. ✅ Backend endpoints created
2. ✅ Test script validates functionality
3. ⏳ Implement frontend tab component
4. ⏳ Add campaign detail pages
5. ⏳ Create alert management UI

### Future Enhancements
1. **Date Range Filtering**: Filter metrics by custom date ranges
2. **Campaign Comparison**: Side-by-side campaign comparison
3. **Trend Charts**: Visualize performance over time
4. **Export Functionality**: Export campaign reports
5. **Bulk Alert Creation**: Set up alerts for multiple campaigns
6. **Performance Predictions**: ML-powered forecasting
7. **Automated Recommendations**: Suggest optimizations

---

## 📚 Related Documentation

- [Campaign Alerts Integration](CAMPAIGN_ALERTS_INTEGRATION.md)
- [Backend Completion Summary](BACKEND_COMPLETION_SUMMARY.md)
- [API Database Mapping](API_DATABASE_MAPPING.md)

---

**Status**: ✅ Complete and ready for frontend integration

**API Endpoints Ready:**
- `GET /api/v1/notifications/campaigns/details` - All campaigns
- `GET /api/v1/notifications/campaigns/{campaign_id}/details` - Single campaign
- `GET /api/v1/notifications/campaigns` - Campaign dropdown list
- `POST /api/v1/notifications/alerts` - Create campaign alert

**Test Coverage**: ✅ Passing
**Documentation**: ✅ Complete
