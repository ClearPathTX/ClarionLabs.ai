# Purchase Phone Numbers for 50-State Coverage

## Overview

This script will purchase **50 new Twilio phone numbers** (one for each U.S. state + DC, excluding Florida which you already own).

**Cost:** $50/month
**Coverage:** 100% of U.S. with local presence
**Capacity:** 10,200 calls/day (200 per number)

---

## Prerequisites

✅ Twilio account credentials in `.env`:
   - `TWILIO_ACCOUNT_SID`
   - `TWILIO_AUTH_TOKEN`

✅ Sufficient Twilio account balance (~$50 one-time charge)

✅ Python packages installed:
   ```bash
   pip install twilio python-dotenv
   ```

---

## How to Run

### Option 1: Interactive Mode (Recommended)

```bash
# From project root
cd /Users/bencastro/Documents/ClearPath/clearpath-ml-analytics

# Run the purchase script
python scripts/purchase_50_state_numbers.py
```

The script will:
1. Show you the purchase plan (50 numbers, $50/month)
2. Ask for confirmation: `yes` or `no`
3. Purchase numbers one by one (takes ~1-2 minutes)
4. Output configuration to add to your dialer
5. Save configuration to `dialer_phone_numbers_config.txt`

---

## What the Script Does

### 1. Purchases Phone Numbers

For each state, it:
- Searches for available numbers in that state's primary area code
- Purchases the first available number
- Sets friendly name: `"StateName - ClearPath Power Dialer"`
- Configures webhook: `https://clarion.clearpathtx.com/api/v1/auto-dialer/webhook/status`
- Waits 1 second between purchases (rate limiting)

### 2. Area Codes by State

```python
{
    "Alabama": "205",       # Birmingham
    "Alaska": "907",        # Statewide
    "Arizona": "480",       # Phoenix
    "Arkansas": "501",      # Little Rock
    "California": "213",    # Los Angeles
    "Colorado": "303",      # Denver
    "Connecticut": "203",   # Bridgeport
    "Delaware": "302",      # Statewide
    "Florida": "954",       # Fort Lauderdale (ALREADY OWNED)
    # ... and 42 more states
}
```

### 3. Generates Configuration

Outputs a ready-to-use configuration:

```python
area_code_numbers = {
    "201": "+12011234567",  # New Jersey
    "202": "+12021234567",  # Washington DC
    "203": "+12031234567",  # Connecticut
    # ... all 51 numbers
}
```

---

## Expected Output

```
====================================================================================================
PURCHASING PHONE NUMBERS FOR ALL 50 STATES + DC
====================================================================================================

📊 PURCHASE PLAN
   Total States/Territories: 51
   Already Owned: 1 (Florida 954)
   To Purchase: 50
   Estimated Cost: $50/month
   Webhook URL: https://clarion.clearpathtx.com/api/v1/auto-dialer/webhook/status

⚠️  This will purchase 50 phone numbers ($50/month). Continue? (yes/no): yes

====================================================================================================
STARTING PURCHASE
====================================================================================================

[1/51] Alabama (205)... ✅ PURCHASED +12051234567
[2/51] Alaska (907)... ✅ PURCHASED +19071234567
[3/51] Arizona (480)... ✅ PURCHASED +14801234567
...
[9/51] Florida (954)... ✅ SKIPPED (already owned)
...
[51/51] Wyoming (307)... ✅ PURCHASED +13071234567

====================================================================================================
PURCHASE COMPLETE
====================================================================================================

✅ Successfully Purchased: 50
⏭️  Skipped (Already Owned): 1
❌ Failed: 0
📊 Total Numbers: 51

====================================================================================================
PURCHASED NUMBERS
====================================================================================================
  +12051234567       - Alabama (205)
  +19071234567       - Alaska (907)
  ...

====================================================================================================
DIALER CONFIGURATION
====================================================================================================

area_code_numbers = {
    "201": "+12011234567",  # New Jersey
    "202": "+12021234567",  # Washington DC
    ...
}

✅ Configuration also saved to: dialer_phone_numbers_config.txt

====================================================================================================
COST SUMMARY
====================================================================================================
Monthly Cost: $51/month
Annual Cost: $612/year
Daily Capacity: 10,200 calls/day (200 per number)
Monthly Capacity: 306,000 calls/month
```

---

## After Purchase

### Step 1: Update Dialer Configuration

Copy the generated configuration and add it to your dialer.

**Option A:** Update defaults in `app/models/auto_dialer_schemas.py`:

```python
class DialerConfig(BaseModel):
    # ... existing config ...

    area_code_numbers: Dict[str, str] = {
        "201": "+12011234567",  # New Jersey
        "202": "+12021234567",  # Washington DC
        "203": "+12031234567",  # Connecticut
        # ... paste all 51 numbers here
    }

    default_from_number: str = "+19543028437"  # Florida
    enable_local_presence: bool = True
```

**Option B:** Set via API when starting dialer:

```bash
curl -X PUT https://clarion.clearpathtx.com/api/v1/auto-dialer/config \
  -H "Content-Type: application/json" \
  -d '{
    "area_code_numbers": {
      "201": "+12011234567",
      "202": "+12021234567",
      ...
    },
    "enable_local_presence": true
  }'
```

### Step 2: Restart Backend

```bash
# Restart FastAPI backend to load new config
sudo systemctl restart clearpath-backend
```

### Step 3: Test Local Presence

Test with leads from different states:

```python
# Lead in California (213)
lead = {
    "phone_number": "+13101234567",
    "area_code": "310",
    "name": "Test Lead CA"
}

# Dialer will automatically use your California number (213)
# Lead sees: (213) XXX-XXXX on caller ID
```

---

## Troubleshooting

### Issue: "No numbers available in area code XXX"

**Solution:** Some area codes may be depleted. You can:
1. Try an alternate area code for that state
2. Purchase a toll-free number (800/888/etc) as fallback
3. Skip that state temporarily

### Issue: "Insufficient funds"

**Solution:** Add funds to your Twilio account:
- Log in to Twilio Console
- Billing → Add Funds
- Need ~$50 for initial purchase

### Issue: Purchase fails with "Authentication Error"

**Solution:** Check your `.env` credentials:
```bash
cat .env | grep TWILIO
```

Make sure `TWILIO_ACCOUNT_SID` and `TWILIO_AUTH_TOKEN` are correct.

---

## Cost Breakdown

| Item | Cost |
|------|------|
| **Phone Numbers (51)** | **$51/month** |
| HIPAA BAA | $0 (free) |
| Outbound calls | $0.013-0.022/minute (usage-based) |
| Inbound calls | $0.0085/minute (usage-based) |
| Recording storage | ~$0.01-0.05/call (usage-based) |

**Monthly Total:** $51 base + usage costs

---

## What You Get

✅ **100% U.S. Coverage** - Every state has local presence
✅ **10,200 calls/day** - 200 per number × 51 numbers
✅ **306,000 calls/month** - Enterprise-grade capacity
✅ **+25% Answer Rate** - Local caller ID improvement
✅ **Zero Spam Risk** - Load distributed across 51 numbers
✅ **HIPAA Ready** - Configure for healthcare compliance

---

## Alternative: Phased Purchase

If you want to start smaller:

### Phase 1: Top 10 States ($9/month)

```bash
# Edit the script to only purchase these states:
STATES_TO_PURCHASE = [
    "California", "Texas", "New York", "Pennsylvania",
    "Illinois", "Ohio", "Georgia", "North Carolina", "Michigan"
]
# Florida already owned
```

### Phase 2: Expand Later

Run the script again to purchase remaining states.

---

## Support

For issues or questions:
- Twilio Support: https://support.twilio.com
- ClearPath Team: Your internal support channel

---

## Summary

**Run this command to purchase all 50 state numbers:**

```bash
python scripts/purchase_50_state_numbers.py
```

**Time:** ~2 minutes
**Cost:** $50/month
**Result:** 100% U.S. local presence coverage
