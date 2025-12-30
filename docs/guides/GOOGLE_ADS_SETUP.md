# Google Ads Integration Setup Guide

## Quick Start

To enable Google Ads integration for real-time keyword status checking:

### Step 1: Get Google Ads Credentials

You'll need 5 pieces of information from Google:

1. **Developer Token** - For API access
2. **OAuth 2.0 Client ID** - For authentication
3. **OAuth 2.0 Client Secret** - For authentication
4. **OAuth 2.0 Refresh Token** - For long-lived access
5. **Customer ID** - Your Google Ads account ID

### Step 2: Add to Environment

Create or update `.env` file with:

```bash
# Google Ads API Configuration
GOOGLE_ADS_DEVELOPER_TOKEN=your_developer_token_here
GOOGLE_ADS_CLIENT_ID=your_client_id_here.apps.googleusercontent.com
GOOGLE_ADS_CLIENT_SECRET=your_client_secret_here
GOOGLE_ADS_REFRESH_TOKEN=your_refresh_token_here
GOOGLE_ADS_CUSTOMER_ID=1234567890
# GOOGLE_ADS_LOGIN_CUSTOMER_ID=0987654321  # Optional: for MCC accounts
```

### Step 3: Test Connection

```bash
# Run tests to verify setup
python3 test_google_ads_integration.py
```

Expected output:
```
✓ All tests passed!
Tests Run: 24
Successes: 24
Failures: 0
```

### Step 4: Deploy

```bash
# Restart backend to load new env vars
docker-compose restart backend

# Verify running
docker logs clearpath-backend | grep -i "google"
```

## Detailed Setup Instructions

### Getting Developer Token

1. Go to [Google Ads API Center](https://ads.google.com/aw/apicenter)
2. Click "Get Started"
3. Follow instructions to request developer token
4. Token appears in dashboard (usually within minutes)

### Getting OAuth 2.0 Credentials

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Create new project (or select existing)
3. Enable Google Ads API
4. Create OAuth 2.0 credentials:
   - Click "Create Credentials"
   - Select "OAuth Client ID"
   - Choose "Desktop application"
   - Download JSON file
   - Extract Client ID and Client Secret

### Getting Refresh Token

Using Python (simplest method):

```python
from google_auth_oauthlib.flow import InstalledAppFlow

# Create flow with your credentials
flow = InstalledAppFlow.from_client_secrets_file(
    'credentials.json',
    scopes=['https://www.googleapis.com/auth/adwords']
)

# Run local server for auth
creds = flow.run_local_server(port=0)

# Print refresh token
print(creds.refresh_token)
```

Or use [Google OAuth 2.0 Playground](https://developers.google.com/oauthplayground/)

### Getting Customer ID

1. Log into Google Ads account
2. Click account name (top right)
3. Click "Account settings"
4. Customer ID shown at top
5. Remove hyphens: `123-456-7890` → `1234567890`

## Verification

### Check Configuration

```bash
# View current configuration (don't commit .env!)
cat .env | grep GOOGLE_ADS

# Should show:
# GOOGLE_ADS_DEVELOPER_TOKEN=...
# GOOGLE_ADS_CLIENT_ID=...
# GOOGLE_ADS_CLIENT_SECRET=...
# GOOGLE_ADS_REFRESH_TOKEN=...
# GOOGLE_ADS_CUSTOMER_ID=...
```

### Test Connection

```bash
# Python test script
python3 -c "
from app.services.google_ads_service import GoogleAdsService
status = GoogleAdsService.get_keyword_status('test keyword')
print('Status:', status)
if status is None:
    print('Could not connect to Google Ads')
else:
    print('Successfully connected!')
"
```

### Check Logs

```bash
# Docker logs
docker logs clearpath-backend | tail -50 | grep -i google

# Should show:
# ✓ Google Ads client initialized successfully
# or
# ⚠ Google Ads credentials not fully configured
```

## Troubleshooting

### "Client not initialized"

**Problem**: `"Client not initialized"` error

**Solution**:
1. Verify all 5 env vars are set
2. Verify syntax (no quotes around values)
3. Restart container: `docker-compose restart backend`
4. Check logs: `docker logs clearpath-backend`

### "Invalid credentials"

**Problem**: OAuth token expired or invalid

**Solution**:
1. Generate new refresh token
2. Update GOOGLE_ADS_REFRESH_TOKEN in .env
3. Restart backend

### "Developer token not found"

**Problem**: Using sandbox token or inactive token

**Solution**:
1. Use production developer token (not sandbox)
2. Request token if needed: [Google Ads API Center](https://ads.google.com/aw/apicenter)

### "Customer ID not found"

**Problem**: Wrong customer ID or permission denied

**Solution**:
1. Verify customer ID (without hyphens)
2. Verify OAuth token has access to this account
3. Check if MCC: might need GOOGLE_ADS_LOGIN_CUSTOMER_ID

## Usage in Code

Once configured, the system automatically uses Google Ads:

```python
from app.services.google_ads_service import GoogleAdsService

# Check if keyword is paused
is_paused = GoogleAdsService.is_keyword_paused("addiction treatment")

# Get keyword details
status = GoogleAdsService.get_keyword_status("addiction treatment")

# Validate pause recommendation
validation = GoogleAdsService.validate_pause_recommendation("addiction treatment")
# Returns {"valid": False, "reason": "Already paused", "current_status": "paused"}
```

## What Happens During Recommendation

When user asks "What keywords should I pause?":

1. AI generates: "Pause 'addiction treatment'"
2. System checks database: "Has this been recommended in 30 days?" ✓
3. System checks Google Ads: "Is it already paused?" → YES
4. System combines results:
   ```json
   {
     "has_conflict": true,
     "conflicts": [
       {
         "source": "google_ads",
         "message": "Already paused in Google Ads"
       }
     ],
     "severity": "high"
   }
   ```
5. User sees conflict warning

## Disabling Google Ads Checking

If you want to disable without removing env vars:

```python
# In code
result = RecommendationConflictChecker.check_conflicts(
    db=db,
    user_id=user_id,
    campaign_id=campaign_id,
    recommendation_type='Pause Keyword',
    recommendation_text='Pause [keyword]',
    check_google_ads=False  # Disable Google Ads check
)
```

## Performance Considerations

Each Google Ads API call takes ~200-500ms:
- **1 keyword**: ~300ms
- **5 keywords**: ~1.5 seconds
- **10 keywords**: ~3 seconds

For better performance with many keywords:
1. Batch calls (future enhancement)
2. Cache results for 1-24 hours
3. Async background checking

## Security Notes

⚠️ **Important**: Never commit `.env` file!

```bash
# Verify .env is ignored
grep .env .gitignore

# Should see: .env
```

**Credential Security**:
- Developer Token: Limited to read-only or specific operations
- Refresh Token: Can generate new access tokens (don't share)
- Client Secret: Authenticate OAuth flow (don't share)

**Best Practices**:
- Store credentials in secure environment variables
- Rotate refresh tokens periodically
- Limit OAuth scopes to minimum needed
- Monitor API usage for unauthorized calls

## Next Steps

1. ✓ Get credentials
2. ✓ Add to .env
3. ✓ Run tests
4. ✓ Deploy

Once configured, the system automatically prevents duplicate recommendations!

## Support

**Documentation**:
- [GOOGLE_ADS_INTEGRATION.md](GOOGLE_ADS_INTEGRATION.md) - Full feature documentation
- [app/services/google_ads_service.py](app/services/google_ads_service.py) - Service layer
- [app/integrations/google_ads_client.py](app/integrations/google_ads_client.py) - API client

**Tests**:
```bash
python3 test_google_ads_integration.py -v
```

**Official Google Ads API Docs**:
- [Getting Started](https://developers.google.com/google-ads/api/docs/start)
- [OAuth Flow](https://developers.google.com/google-ads/api/docs/oauth/overview)
- [Python Client Library](https://developers.google.com/google-ads/api/docs/client-libs/python)

---

**Status**: Ready for deployment
**Date**: 2025-11-28
**Version**: 1.0
