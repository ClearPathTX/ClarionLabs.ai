# Frontend Fixes - Campaign Alerts

## ✅ What Was Fixed in Backend

1. **Campaign alerts now REQUIRE campaign_id and campaign_name**
2. **Added 3 new API endpoints** for campaign data:
   - `GET /notifications/campaigns` - List available campaigns
   - `GET /notifications/campaigns/details` - All campaigns with metrics
   - `GET /notifications/campaigns/{id}/details` - Single campaign details

## ✅ What Was Fixed in Frontend

### 1. Updated `notificationApi.ts`
- ✅ Added `CampaignOption`, `CampaignMetrics`, `CampaignDetail` interfaces
- ✅ Added `getAvailableCampaigns()` method
- ✅ Added `getCampaignsWithDetails()` method
- ✅ Added `getCampaignDetails(id)` method
- ✅ Made `campaign_id` and `campaign_name` REQUIRED in `createCampaignAlert()`
- ✅ Updated `CampaignAlert` interface to make fields required

### 2. Updated `Settings.tsx`
- ✅ Added `availableCampaigns` state
- ✅ Added `fetchAvailableCampaigns()` function
- ✅ Updated form to use dropdown instead of text input
- ✅ Added campaign selection with validation
- ✅ Shows campaign name and record count in dropdown
- ✅ Validates that a campaign is selected before creating alert

## 🎯 How It Works Now

### Alert Creation Flow:

1. User clicks "New Alert" button
2. Form fetches available campaigns from backend
3. User selects campaign from dropdown (REQUIRED)
4. User sets metric, condition, threshold
5. Form validates campaign is selected
6. Creates alert with both `campaign_id` and `campaign_name`

### Campaign Dropdown:
```
Select a campaign
├── Wellness Haven | Leads-Search - CPTS (145 records)
├── _CPTS | Search | Residential & Inpatient Rehab (211 records)
├── ForwardRecovery|CPTS | Search Campaign (11 records)
└── CPTS | Search Campaign (20 records)
```

## 🧪 Testing

### Test the Alert Creation:

1. **Start backend server**:
   ```bash
   cd /Users/bencastro/Documents/ClearPath/clearpath-ml-analytics
   python3 -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
   ```

2. **Start frontend**:
   ```bash
   cd Front_End_UI/clearpath-ui
   npm run dev
   ```

3. **Navigate to Campaign Alerts**:
   - Go to Settings → Campaign Alerts
   - Click "New Alert"
   - **You should see a dropdown with 4 campaigns**

4. **Create an Alert**:
   - Select a campaign from dropdown
   - Choose metric (Cost, Conversions, etc.)
   - Set condition and threshold
   - Click "Create Alert"
   - **Should succeed!**

## ❌ Previous Error

**Before fix**:
```
"Failed to fetch"
Campaign Name (optional)  [text input]
```

**After fix**:
```
Campaign * (required dropdown)
Select a campaign
  Wellness Haven | Leads-Search - CPTS (145 records)
  _CPTS | Search | Residential & Inpatient Rehab (211 records)
  ...
```

## 📊 API Endpoints Reference

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/notifications/campaigns` | Get campaign dropdown list |
| GET | `/notifications/campaigns/details` | Get all campaigns with metrics + alerts |
| GET | `/notifications/campaigns/{id}/details` | Get single campaign details |
| POST | `/notifications/alerts` | Create alert (requires campaign_id & campaign_name) |
| GET | `/notifications/alerts` | List user's alerts |
| PATCH | `/notifications/alerts/{id}` | Update alert |
| DELETE | `/notifications/alerts/{id}` | Delete alert |

## ✨ Next Steps: Campaign Tabs

To add the tab feature showing all campaigns:

### 1. Create `CampaignTabs.tsx` component:
```typescript
import { useState, useEffect } from 'react'
import notificationApi, { type CampaignDetail } from '../services/notificationApi'

export const CampaignTabs = () => {
  const [campaigns, setCampaigns] = useState<CampaignDetail[]>([])
  const [activeTab, setActiveTab] = useState<number>(0)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    fetchCampaigns()
  }, [])

  const fetchCampaigns = async () => {
    try {
      const data = await notificationApi.getCampaignsWithDetails()
      setCampaigns(data)
      setLoading(false)
    } catch (error) {
      console.error('Failed to fetch campaigns:', error)
      setLoading(false)
    }
  }

  if (loading) return <div>Loading campaigns...</div>

  return (
    <div>
      {/* Tab Headers */}
      <div className="flex border-b border-navy-500">
        {campaigns.map((campaign, index) => (
          <button
            key={campaign.campaign_id}
            onClick={() => setActiveTab(index)}
            className={`px-4 py-2 ${
              activeTab === index
                ? 'border-b-2 border-primary-500 text-white'
                : 'text-gray-400 hover:text-white'
            }`}
          >
            {campaign.campaign_name}
            {campaign.has_active_alerts && (
              <span className="ml-2 px-2 py-0.5 text-xs bg-red-500/20 text-red-400 rounded">
                {campaign.total_alerts}
              </span>
            )}
          </button>
        ))}
      </div>

      {/* Tab Content */}
      {campaigns[activeTab] && (
        <div className="mt-4">
          <CampaignOverview campaign={campaigns[activeTab]} />
        </div>
      )}
    </div>
  )
}

function CampaignOverview({ campaign }: { campaign: CampaignDetail }) {
  return (
    <div className="space-y-4">
      {/* Metrics Grid */}
      <div className="grid grid-cols-3 gap-4">
        <MetricCard title="Impressions" value={campaign.metrics.total_impressions.toLocaleString()} />
        <MetricCard title="Clicks" value={campaign.metrics.total_clicks.toLocaleString()} />
        <MetricCard title="Conversions" value={campaign.metrics.total_conversions.toFixed(1)} />
        <MetricCard title="CTR" value={`${campaign.metrics.avg_ctr.toFixed(2)}%`} />
        <MetricCard title="CPC" value={`$${campaign.metrics.avg_cpc.toFixed(2)}`} />
        <MetricCard title="ROAS" value={`${campaign.metrics.avg_roas.toFixed(2)}x`} />
      </div>

      {/* Alerts Section */}
      <div className="mt-6">
        <h3 className="text-lg font-medium mb-3">Campaign Alerts ({campaign.total_alerts})</h3>
        {campaign.alerts.length > 0 ? (
          <div className="space-y-2">
            {campaign.alerts.map(alert => (
              <div key={alert.id} className="p-3 bg-navy-800/50 rounded-lg">
                <div className="flex items-center justify-between">
                  <span className="text-sm">
                    {alert.alert_type} {alert.comparison_operator} {alert.threshold_value}
                  </span>
                  <span className={`text-xs px-2 py-1 rounded ${
                    alert.is_active
                      ? 'bg-green-500/20 text-green-400'
                      : 'bg-gray-500/20 text-gray-400'
                  }`}>
                    {alert.is_active ? 'Active' : 'Paused'}
                  </span>
                </div>
              </div>
            ))}
          </div>
        ) : (
          <p className="text-gray-400 text-sm">No alerts configured</p>
        )}
      </div>
    </div>
  )
}

function MetricCard({ title, value }: { title: string; value: string }) {
  return (
    <div className="p-4 bg-navy-800/50 rounded-lg">
      <div className="text-sm text-gray-400">{title}</div>
      <div className="text-2xl font-bold text-white mt-1">{value}</div>
    </div>
  )
}
```

### 2. Add route in `App.tsx`:
```typescript
<Route path="/campaigns" element={<CampaignTabs />} />
```

### 3. Add navigation link:
```typescript
<Link to="/campaigns">Campaigns</Link>
```

---

## 📝 Summary

**Fixed Issues:**
1. ✅ "Failed to fetch" error - Was trying to load campaigns but endpoint didn't exist
2. ✅ "Campaign Name (optional)" - Now required dropdown with real campaigns
3. ✅ Missing validation - Now validates campaign is selected
4. ✅ Backend requires campaign_id - Frontend now sends it

**Ready for:**
- ✅ Creating campaign alerts with real campaigns
- ✅ Building campaign tab view (endpoint ready)
- ✅ Displaying campaign metrics and alerts together

**API Status:** ✅ All endpoints working and tested
**Frontend Status:** ✅ Alert form fixed and ready to use
**Tab Feature:** ⏳ Ready to implement (backend done, frontend needs component)
