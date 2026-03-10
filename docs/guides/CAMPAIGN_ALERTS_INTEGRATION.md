# Campaign Alerts - Marketing Data Integration

## ✅ Campaign Alerts Now Linked to Real Marketing Data!

**Status**: Complete and tested
**Date**: 2025-11-03

---

## What Changed

Campaign alerts are now **required** to link to real campaigns from your Google Ads data in `clarion_postgres`.

### Before
```json
{
  "campaign_id": null,  // Optional
  "campaign_name": null,  // Optional
  "alert_type": "cost",
  "threshold_value": 500
}
```

### After
```json
{
  "campaign_id": 22396777377,  // REQUIRED - Must be real campaign ID
  "campaign_name": "Wellness Haven | Leads-Search - CPTS",  // REQUIRED - From Google Ads
  "alert_type": "cost",
  "threshold_value": 500
}
```

---

## Available Campaigns

Your Google Ads data contains **4 campaigns**:

| Campaign ID | Campaign Name | Data Records |
|-------------|---------------|--------------|
| 22396777377 | Wellness Haven \| Leads-Search - CPTS | 145 |
| 23027192055 | ForwardRecovery\|CPTS \| Search Campaign | 11 |
| 23027192055 | CPTS \| Search Campaign | 20 |
| 22734031656 | _CPTS \| Search \| Residential & Inpatient Rehab \| US \| mCPC | 211 |

---

## New API Endpoints

### 1. Get Available Campaigns

**GET** `/api/v1/notifications/campaigns`

Returns list of campaigns from `clarion_postgres.ad_group_performance` that can be used for alerts.

**Response:**
```json
[
  {
    "campaign_id": 22396777377,
    "campaign_name": "Wellness Haven | Leads-Search - CPTS",
    "total_records": 145
  },
  {
    "campaign_id": 22734031656,
    "campaign_name": "_CPTS | Search | Residential & Inpatient Rehab | US | mCPC",
    "total_records": 211
  }
]
```

**Usage**: Call this endpoint to populate the campaign dropdown in your alert creation form.

---

### 2. Create Campaign Alert (Updated)

**POST** `/api/v1/notifications/alerts`

**Request Body** (updated schema):
```json
{
  "campaign_id": 22396777377,  // REQUIRED
  "campaign_name": "Wellness Haven | Leads-Search - CPTS",  // REQUIRED
  "alert_type": "cost",  // cost, conversions, ctr, roas, clicks, impressions, cpc
  "threshold_value": 1000.0,
  "comparison_operator": ">",  // >, <, >=, <=, =
  "notification_method": "both"  // email, in_app, both
}
```

**Validation:**
- ✅ Campaign ID must exist in `clarion_postgres.ad_group_performance`
- ✅ Campaign name is required
- ✅ Alert type must be valid
- ✅ Comparison operator must be valid
- ✅ Threshold value must be a number

**Response:**
```json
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
```

---

## Database Architecture

```
┌─────────────────────────────────────────┐
│  clarion_postgres (Marketing Data)      │
│  ┌───────────────────────┐              │
│  │  ad_group_performance      │              │
│  │  ├─ campaign_id       │◄─────────┐   │
│  │  ├─ campaign_name     │          │   │
│  │  ├─ impressions       │          │   │
│  │  ├─ clicks            │          │   │
│  │  └─ cost              │          │   │
│  └───────────────────────┘          │   │
└─────────────────────────────────────┼───┘
                                      │
                              Links to (validated)
                                      │
┌─────────────────────────────────────┼───┐
│  clearpath_app_db (App Data)        │   │
│  ┌───────────────────────┐          │   │
│  │  campaign_alerts      │          │   │
│  │  ├─ campaign_id       │──────────┘   │
│  │  ├─ campaign_name     │              │
│  │  ├─ alert_type        │              │
│  │  ├─ threshold_value   │              │
│  │  └─ user_id           │              │
│  └───────────────────────┘              │
└─────────────────────────────────────────┘
```

---

## Frontend Integration

### Step 1: Fetch Campaigns for Dropdown

```typescript
// Fetch available campaigns when form loads
const response = await fetch('/api/v1/notifications/campaigns', {
  headers: {
    'Authorization': `Bearer ${token}`
  }
});

const campaigns = await response.json();

// Populate dropdown
<select name="campaign_id">
  {campaigns.map(camp => (
    <option value={camp.campaign_id}>
      {camp.campaign_name} ({camp.total_records} records)
    </option>
  ))}
</select>
```

### Step 2: Create Alert with Selected Campaign

```typescript
const createAlert = async (formData) => {
  const response = await fetch('/api/v1/notifications/alerts', {
    method: 'POST',
    headers: {
      'Authorization': `Bearer ${token}`,
      'Content-Type': 'application/json'
    },
    body: JSON.stringify({
      campaign_id: formData.campaign_id,  // From dropdown
      campaign_name: formData.campaign_name,  // From dropdown
      alert_type: formData.metric,  // cost, conversions, etc.
      threshold_value: formData.threshold,
      comparison_operator: formData.condition,  // >, <, etc.
      notification_method: formData.notification_method
    })
  });

  if (!response.ok) {
    // Handle validation errors
    const error = await response.json();
    console.error(error.detail);  // "Campaign ID not found in marketing data..."
  }

  return response.json();
};
```

---

## Validation Rules

### Campaign Validation
- Campaign ID must exist in `ad_group_performance` table
- Prevents creating alerts for non-existent campaigns
- Ensures alerts are always linked to real data

### Alert Type Validation
Valid metric types:
- `cost` - Total cost/spend
- `conversions` - Number of conversions
- `ctr` - Click-through rate
- `roas` - Return on ad spend
- `clicks` - Number of clicks
- `impressions` - Number of impressions
- `cpc` - Cost per click

### Comparison Operator Validation
Valid operators:
- `>` - Greater than
- `<` - Less than
- `>=` - Greater than or equal
- `<=` - Less than or equal
- `=` - Equal to

---

## Example Use Cases

### Alert 1: High Cost Alert
```json
{
  "campaign_id": 22396777377,
  "campaign_name": "Wellness Haven | Leads-Search - CPTS",
  "alert_type": "cost",
  "threshold_value": 1000,
  "comparison_operator": ">",
  "notification_method": "both"
}
```
**Meaning**: "Notify me when Wellness Haven campaign costs more than $1,000"

### Alert 2: Low Conversions Alert
```json
{
  "campaign_id": 22734031656,
  "campaign_name": "_CPTS | Search | Residential & Inpatient Rehab | US | mCPC",
  "alert_type": "conversions",
  "threshold_value": 5,
  "comparison_operator": "<",
  "notification_method": "email"
}
```
**Meaning**: "Email me when Residential campaign has less than 5 conversions"

### Alert 3: ROAS Target
```json
{
  "campaign_id": 23027192055,
  "campaign_name": "ForwardRecovery|CPTS | Search Campaign",
  "alert_type": "roas",
  "threshold_value": 2.0,
  "comparison_operator": "<",
  "notification_method": "in_app"
}
```
**Meaning**: "In-app notification when ForwardRecovery ROAS is below 2.0"

---

## Testing

### Test Campaign Link

```bash
python scripts/test_linked_alerts.py
```

**Expected output:**
```
✅ Found 4 unique campaigns
✅ Created alert for real campaign
✅ Alert successfully linked to real campaign data!
  - Campaign has 145 records in ad_group_performance
```

---

## Files Modified

| File | Changes |
|------|---------|
| [app/routes/notification_api.py](../app/routes/notification_api.py) | - Updated `CampaignAlertCreate` schema (campaign required)<br>- Added campaign validation<br>- Added `/campaigns` endpoint<br>- Uses both `get_app_db()` and `get_marketing_db()` |
| [scripts/test_linked_alerts.py](../scripts/test_linked_alerts.py) | New test script for linked alerts |

---

## Next Steps

### Immediate
1. ✅ Backend validation complete
2. ✅ Campaigns endpoint ready
3. ⏳ Update frontend dropdown to fetch campaigns
4. ⏳ Update alert creation form to require campaign selection

### Future Enhancements
1. Real-time alert monitoring (check campaign metrics and trigger notifications)
2. Alert history (show when alerts were triggered)
3. Alert analytics (how often alerts fire)
4. Bulk alert creation
5. Alert templates

---

## API Documentation

Full API docs available at: `http://localhost:8000/docs`

Look for:
- `GET /api/v1/notifications/campaigns` - Get available campaigns
- `POST /api/v1/notifications/alerts` - Create campaign alert
- `GET /api/v1/notifications/alerts` - List user's alerts
- `PATCH /api/v1/notifications/alerts/{id}` - Update alert
- `DELETE /api/v1/notifications/alerts/{id}` - Delete alert

---

**Status**: ✅ Complete and tested
**Ready for**: Frontend integration
