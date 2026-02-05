# CRM Lead Response Time & Admission Analytics

Track lead response times, show when they came in, how long until first call, and admission status.

## Overview

The Lead Response Metrics system provides comprehensive analytics on:

1. **Lead Response Times** - When leads came in vs when they were first called
2. **Admission Status** - Which leads got admitted and their response time correlation
3. **Facility Performance** - Response times and admission rates by facility
4. **Distribution Analysis** - How many leads were called within specific time windows

## Key Metrics Explained

| Metric | Description |
|--------|-------------|
| **Lead Created Time** | When the lead came into the system (from Meta Ads) |
| **Last Call At** | When the lead was first called by the dialer |
| **Time to Call** | Hours between creation and first call |
| **Avg Response Time** | Average hours from creation to first call |
| **Median Response Time** | Median hours (50th percentile) |
| **Admission Rate** | % of leads that were ultimately admitted |
| **Pct Called** | % of leads that have been called at least once |

## API Endpoints

### 1. Get Overall Response Metrics

**Endpoint:** `GET /api/crm/response-metrics/overview`

**Authentication:** Required (JWT Token)

**Query Parameters:**
- `facility_name` (optional) - Filter by facility name

**Response Example:**

```json
{
  "overall_stats": {
    "total_leads": 7557,
    "leads_called": 1047,
    "leads_not_called": 6510,
    "pct_called": 13.85,
    "avg_hours_to_call": 88.83,
    "median_hours_to_call": 43.90,
    "min_minutes_to_call": 0.2,
    "max_minutes_to_call": 30064.1
  },
  "admission_stats": {
    "total_leads": 7559,
    "admitted_count": 0,
    "not_admitted_count": 7559,
    "unknown_status": 0,
    "admission_rate": 0.0
  },
  "by_admission": [
    {
      "admission_status": "❌ Not Admitted",
      "lead_count": 7557,
      "called_count": 1047,
      "pct_called": 13.85,
      "avg_hours": 88.83,
      "median_hours": 43.90
    }
  ],
  "top_facilities": [
    {
      "facility_name": "Flagler Health",
      "lead_count": 2826,
      "called_count": 467,
      "pct_called": 16.52,
      "avg_hours": 49.06,
      "admitted_count": 0,
      "admission_rate": 0.0
    }
  ],
  "response_distribution": [
    {
      "response_bucket": "0-1 hours",
      "count": 91,
      "percentage": 8.69
    },
    {
      "response_bucket": "1-4 hours",
      "count": 84,
      "percentage": 8.02
    },
    {
      "response_bucket": "4-24 hours",
      "count": 240,
      "percentage": 22.92
    },
    {
      "response_bucket": "1-3 days",
      "count": 262,
      "percentage": 25.02
    },
    {
      "response_bucket": ">3 days",
      "count": 370,
      "percentage": 35.34
    }
  ],
  "recent_leads": [
    {
      "id": 1873,
      "full_name": "Test Lead 2",
      "phone_number": "+1...",
      "facility_name": "Flagler Health",
      "created_time": "2026-02-05T10:00:00",
      "last_call_at": "2026-02-05T15:00:00",
      "hours_to_call": 5.0,
      "admitted": false,
      "status": "contacted",
      "dialer_status": "completed"
    }
  ],
  "generated_at": "2026-02-05T16:30:00"
}
```

### 2. Get Facility-Specific Metrics

**Endpoint:** `GET /api/crm/response-metrics/facility/{facility_name}`

**Authentication:** Required (JWT Token)

**Example:**
```
GET /api/crm/response-metrics/facility/Flagler%20Health
```

Returns the same structure but filtered for only that facility.

## Current Data Summary

### Overall Statistics (All Leads)
```
📈 Total Leads:           7,557
   Called:                1,047 (13.85%)
   Not Called:            6,510 (86.15%)

⏱️  Response Time:
   Average:               88.83 hours (3.7 days)
   Median:                43.90 hours (1.8 days)
   Fastest:               0.2 minutes
   Slowest:               30,064 minutes (21 days)
```

### Response Time Distribution
```
0-1 hours:      8.69%   (91 leads)
1-4 hours:      8.02%   (84 leads)
4-24 hours:    22.92%   (240 leads)
1-3 days:      25.02%   (262 leads)
>3 days:       35.34%   (370 leads)
```

### Top 5 Facilities by Lead Volume
| Facility | Leads | Called | Avg Response Time |
|----------|-------|--------|------------------|
| Flagler Health | 2,826 | 467 (16.5%) | 49.06 hours |
| Quest 2 Recovery | 751 | 14 (1.9%) | 59.66 hours |
| Wellness Haven | 727 | 25 (3.4%) | 30.85 hours |
| Golden Road Recovery | 721 | 117 (16.2%) | 55.48 hours |
| Quest Behavioral Health | 698 | 44 (6.3%) | 45.30 hours |

### Important Note on Admission Data
⚠️ **Currently:** 0 admissions are recorded (0.00% admission rate)

This field (`admitted` column) needs to be populated through:
1. Manual data entry in the CRM
2. Integration with facility admission systems
3. Lead outcome tracking when leads get admitted

Once this data is populated, you'll be able to see:
- Which response times correlate with higher admission rates
- If faster call-backs lead to more admissions
- Facility-specific admission rates

## SQL Queries Used

All queries can be found in `/scripts/analysis/crm_lead_response_metrics.py`

### Quick Analytics Query

Get overall response time metrics:

```sql
SELECT
    COUNT(*) as total_leads,
    COUNT(CASE WHEN last_call_at IS NOT NULL THEN 1 END) as leads_called,
    ROUND(100.0 * COUNT(CASE WHEN last_call_at IS NOT NULL THEN 1 END) / COUNT(*), 2) as pct_called,
    ROUND(AVG(EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600), 2) as avg_hours_to_call,
    ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600), 2) as median_hours_to_call
FROM power_dialer_leads
WHERE created_time IS NOT NULL
```

### Get Leads Not Yet Called

```sql
SELECT
    id,
    full_name,
    phone_number,
    created_time,
    facility_name,
    status
FROM power_dialer_leads
WHERE last_call_at IS NULL
ORDER BY created_time DESC
LIMIT 20
```

### Get Leads by Response Time Bucket

```sql
WITH bucketed AS (
    SELECT
        CASE
            WHEN EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600 <= 1 THEN '0-1 hours'
            WHEN EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600 <= 4 THEN '1-4 hours'
            WHEN EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600 <= 24 THEN '4-24 hours'
            WHEN EXTRACT(EPOCH FROM (last_call_at - created_time)) / 3600 <= 72 THEN '1-3 days'
            ELSE '>3 days'
        END as response_bucket
    FROM power_dialer_leads
    WHERE last_call_at IS NOT NULL AND created_time IS NOT NULL
)
SELECT response_bucket, COUNT(*) as count
FROM bucketed
GROUP BY response_bucket
ORDER BY response_bucket
```

## Frontend Integration

### Example React Hook

```typescript
import { useEffect, useState } from 'react';

interface LeadMetrics {
  overall_stats: {
    total_leads: number;
    leads_called: number;
    avg_hours_to_call: number;
    median_hours_to_call: number;
  };
  admission_stats: {
    admitted_count: number;
    admission_rate: number;
  };
  top_facilities: Array<{
    facility_name: string;
    lead_count: number;
    avg_hours: number;
    admission_rate: number;
  }>;
  response_distribution: Array<{
    response_bucket: string;
    count: number;
    percentage: number;
  }>;
}

export function useLeadResponseMetrics() {
  const [metrics, setMetrics] = useState<LeadMetrics | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    fetch('/api/crm/response-metrics/overview', {
      headers: {
        'Authorization': `Bearer ${localStorage.getItem('token')}`
      }
    })
      .then(res => res.json())
      .then(data => {
        setMetrics(data);
        setLoading(false);
      });
  }, []);

  return { metrics, loading };
}
```

### Example Chart Display

```typescript
import { LeadMetrics } from './hooks';

export function ResponseTimeChart({ metrics }: { metrics: LeadMetrics }) {
  return (
    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
      <div className="card">
        <h3>Response Time Distribution</h3>
        <BarChart data={metrics.response_distribution} />
      </div>

      <div className="card">
        <h3>Key Metrics</h3>
        <div className="space-y-2">
          <Stat
            label="Avg Time to Call"
            value={`${metrics.overall_stats.avg_hours_to_call.toFixed(1)} hrs`}
          />
          <Stat
            label="Median Time to Call"
            value={`${metrics.overall_stats.median_hours_to_call.toFixed(1)} hrs`}
          />
          <Stat
            label="Leads Called"
            value={`${metrics.overall_stats.leads_called.toLocaleString()} / ${metrics.overall_stats.total_leads.toLocaleString()}`}
          />
        </div>
      </div>
    </div>
  );
}
```

## Running the Analysis Script

To run the analysis locally:

```bash
python scripts/analysis/crm_lead_response_metrics.py
```

This will output:
1. Overall response time statistics
2. Admission metrics
3. Response time by admission status
4. Top 10 facilities
5. Response time distribution
6. Last 20 leads status check

## Files Modified/Created

- ✅ `app/routes/crm_lead_response_metrics.py` - New API endpoint module
- ✅ `scripts/analysis/crm_lead_response_metrics.py` - Analysis script
- ✅ `app/main.py` - Registered new router
- ✅ `docs/CRM_LEAD_RESPONSE_METRICS.md` - This documentation

## Next Steps

### 1. **Populate Admission Data**
Update the `power_dialer_leads.admitted` field as leads get admitted to facilities.

```sql
UPDATE power_dialer_leads
SET admitted = TRUE
WHERE id IN (SELECT lead_id FROM admissions_table)
```

### 2. **Frontend Dashboard Component**
Create a React component to display these metrics in the CRM:
- Response time chart
- Facility performance table
- Admission conversion funnel
- Lead status table with time-to-call column

### 3. **Export/Report Features**
- CSV export of response time data
- Facility-specific reports
- Weekly/monthly trend analysis

### 4. **Alerts & Notifications**
- Alert when leads aren't called within X hours
- Flag slow-responding facilities
- Notify when response times improve

### 5. **Performance Optimization**
Track response time improvements over time to identify what works.

## Questions?

For more details on the implementation, see:
- API Code: [crm_lead_response_metrics.py](../app/routes/crm_lead_response_metrics.py)
- Analysis Script: [crm_lead_response_metrics.py](../scripts/analysis/crm_lead_response_metrics.py)
- Database Schema: [power_dialer_leads](../app/models/sqlalchemy_models.py)
