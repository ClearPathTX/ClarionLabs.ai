# Geographic Routing Setup Guide

> **Status**: ✅ All code changes implemented
> **Your Phone Numbers**: IL (312-805-4995), CA (424-522-2712), FL (561-938-5869), NY (917-565-1372)

---

## **Step 1: Update Your `.env` File**

Add these variables to your `.env` file. **Use placeholder IPs for now** - you'll update them when Mac minis arrive:

```bash
# ============================================================================
# MAC MINI FLEET - GEOGRAPHIC ROUTING CONFIGURATION
# ============================================================================

MAC_MINI_ENABLED=true
MAC_MINI_USE_GEOGRAPHIC_ROUTING=true

# Device 1: Illinois (Chicago) - 312-805-4995
# UPDATE THESE WHEN MAC MINI ARRIVES:
MAC_MINI_DEVICE_1_HOST=192.168.1.101
MAC_MINI_DEVICE_1_PHONE=+13128054995
MAC_MINI_DEVICE_1_STATE=IL
MAC_MINI_DEVICE_1_AREA_CODE=312
MAC_MINI_DEVICE_1_LAT=41.8781
MAC_MINI_DEVICE_1_LON=-87.6298

# Device 2: California (Los Angeles) - 424-522-2712
# UPDATE THESE WHEN MAC MINI ARRIVES:
MAC_MINI_DEVICE_2_HOST=192.168.1.102
MAC_MINI_DEVICE_2_PHONE=+14245222712
MAC_MINI_DEVICE_2_STATE=CA
MAC_MINI_DEVICE_2_AREA_CODE=424
MAC_MINI_DEVICE_2_LAT=34.0522
MAC_MINI_DEVICE_2_LON=-118.2437

# Device 3: Florida (West Palm Beach) - 561-938-5869
# UPDATE THESE WHEN MAC MINI ARRIVES:
MAC_MINI_DEVICE_3_HOST=192.168.1.103
MAC_MINI_DEVICE_3_PHONE=+15619385869
MAC_MINI_DEVICE_3_STATE=FL
MAC_MINI_DEVICE_3_AREA_CODE=561
MAC_MINI_DEVICE_3_LAT=26.7153
MAC_MINI_DEVICE_3_LON=-80.0534

# Device 4: New York (Manhattan) - 917-565-1372
# UPDATE THESE WHEN MAC MINI ARRIVES:
MAC_MINI_DEVICE_4_HOST=192.168.1.104
MAC_MINI_DEVICE_4_PHONE=+19175651372
MAC_MINI_DEVICE_4_STATE=NY
MAC_MINI_DEVICE_4_AREA_CODE=917
MAC_MINI_DEVICE_4_LAT=40.7128
MAC_MINI_DEVICE_4_LON=-74.0060

# SSH Configuration (same for all)
MAC_MINI_SSH_USER=bencastro
MAC_MINI_SSH_KEY_PATH=/Users/benjamincastro/.ssh/mac_mini_fleet
MAC_MINI_SSH_TIMEOUT=10

# Paths (same for all)
MAC_MINI_SCRIPT_PATH=/Users/bencastro/Phone farm/send_message.scpt
MAC_MINI_DB_PATH=/Users/bencastro/Library/Messages/chat.db

# Polling Settings
MAC_MINI_POLL_INTERVAL=30
MAC_MINI_POLL_LOOKBACK=120
MAC_MINI_MAX_RETRY_ATTEMPTS=3
```

---

## **Step 2: Run Database Migration**

```bash
# Navigate to your project directory
cd /Users/benjamincastro/Documents/GitHub/ClarionLabs.ai

# Apply the migration
alembic upgrade head
```

**What this does:**
- Adds 4 new columns to `lead_messages` table:
  - `routing_type` - Track which strategy was used (geographic, round_robin, etc.)
  - `routing_state` - The state matched (CA, FL, NY, IL)
  - `routing_source` - How location was detected (phone_number, address, form_responses)
  - `routing_distance_miles` - Distance from lead to device
- Creates indexes on `routing_type` and `routing_state` for fast queries

---

## **Step 3: Restart Your Services**

```bash
# Kill running processes
pkill -f "uvicorn app.main:app"
pkill -f "celery"

# Restart FastAPI
uvicorn app.main:app --reload

# In a new terminal, restart Celery worker
celery -A app.workers.celery_app worker --loglevel=info

# In another terminal, restart Celery beat
celery -A app.workers.celery_app beat --loglevel=info
```

---

## **Step 4: Test Without Mac Minis (Using Mock)**

Since you don't have Mac minis yet, you can test with mock data:

```bash
# Create a test script: test_geographic_routing.sh
cat > test_geographic_routing.sh << 'EOF'
#!/bin/bash

API_URL="http://localhost:8000/api/v1"

# Get auth token first (replace with your token)
TOKEN="your_auth_token_here"

echo "Testing Geographic Routing..."

# Test 1: Send to Illinois lead (should route to Device 1 - IL)
echo -e "\n[Test 1] Illinois Lead (312 area code)"
curl -s -X POST \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "content": "Test message to Illinois"
  }' \
  "http://localhost:8000/api/v1/messenger/conversations/1/send" | jq '.message | {routing_type, routing_state, mac_mini_device_id, mac_mini_phone_number}'

# Test 2: Send to California lead
echo -e "\n[Test 2] California Lead (424 area code)"
curl -s -X POST \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "content": "Test message to California"
  }' \
  "http://localhost:8000/api/v1/messenger/conversations/2/send" | jq '.message | {routing_type, routing_state, mac_mini_device_id, mac_mini_phone_number}'

echo -e "\n✅ Tests complete!"
EOF

chmod +x test_geographic_routing.sh
./test_geographic_routing.sh
```

---

## **Step 5: Query Your Analytics**

Once messages start sending, check routing analytics:

```sql
-- See which routing strategy is being used
SELECT
  routing_type,
  routing_state,
  COUNT(*) as message_count,
  ROUND(AVG(routing_distance_miles), 1) as avg_distance
FROM lead_messages
WHERE created_at > NOW() - INTERVAL '7 days'
GROUP BY routing_type, routing_state
ORDER BY message_count DESC;

-- See distribution by state
SELECT
  routing_state,
  mac_mini_device_id,
  COUNT(*) as message_count,
  COUNT(DISTINCT lead_id) as unique_leads
FROM lead_messages
WHERE message_provider = 'mac_mini'
  AND created_at > NOW() - INTERVAL '7 days'
GROUP BY routing_state, mac_mini_device_id
ORDER BY message_count DESC;
```

---

## **Files Changed Summary**

| File | Changes |
|---|---|
| `app/core/config.py` | Added per-device geographic config (11 new settings per device) |
| `app/services/mac_mini_fleet_service.py` | Updated to parse geographic config and support geographic routing in `send_message()` |
| `app/services/location_service.py` | NEW FILE - Handles location detection and device selection |
| `app/routes/messenger_api.py` | Updated to detect lead location and pass to fleet |
| `app/models/sqlalchemy_models.py` | Added 4 columns to `LeadMessage` model |
| `alembic/versions/031_add_geographic_routing_fields.py` | NEW MIGRATION - Creates columns and indexes |

---

## **When You Get Mac Minis**

Once your Mac minis arrive with their IP addresses, update `.env`:

```bash
# For each Mac mini, update:
# Device 1 (IL Chicago): Replace 192.168.1.101 with actual IP
MAC_MINI_DEVICE_1_HOST=<ACTUAL_IP_ADDRESS>

# Device 2 (CA LA): Replace 192.168.1.102 with actual IP
MAC_MINI_DEVICE_2_HOST=<ACTUAL_IP_ADDRESS>

# Device 3 (FL Miami): Replace 192.168.1.103 with actual IP
MAC_MINI_DEVICE_3_HOST=<ACTUAL_IP_ADDRESS>

# Device 4 (NY NYC): Replace 192.168.1.104 with actual IP
MAC_MINI_DEVICE_4_HOST=<ACTUAL_IP_ADDRESS>
```

Then restart services and you're ready to go! 🚀

---

## **How It Works Now**

### **Message Flow:**

```
Lead submits form with phone: +1-561-938-5555
        ↓
LocationService detects: Area code 561 → FL (Florida)
        ↓
find_closest_device() checks:
  ├─ Device 1 (IL): IL == FL? NO
  ├─ Device 2 (CA): CA == FL? NO
  ├─ Device 3 (FL): FL == FL? YES! ✅
  └─ Device 4 (NY): (not checked)
        ↓
Message sent from Device 3 (FL)
Phone number: +1-561-938-5869
        ↓
Database records:
├─ routing_type: "geographic"
├─ routing_state: "FL"
├─ routing_source: "phone_number"
├─ routing_distance_miles: 0.0
└─ mac_mini_device_id: 3
```

---

## **Fallback Scenarios**

| Scenario | Action | Result |
|---|---|---|
| Lead in PA (no device) | Calculate distance | Routes to closest (usually NY or IL) |
| All devices unhealthy | Fall back to round-robin | Uses queue rotation |
| Round-robin all fail | Fall back to SendBlue | SMS delivery guaranteed |

---

## **Testing Checklist**

- [ ] `.env` updated with placeholder IPs
- [ ] `alembic upgrade head` runs successfully
- [ ] FastAPI restarts without errors
- [ ] `curl` test shows routing fields in response
- [ ] Database migration created table columns
- [ ] Analytics query returns results

---

## **Next: When Mac Minis Arrive**

1. Get actual IP addresses from each Mac mini
2. Update `.env` with real IPs
3. Restart services
4. Run health check: `curl http://localhost:8000/api/v1/mac-mini/fleet-status`
5. Send test messages
6. Verify routing_state matches lead location

---

## **Questions?**

The system is **fully configured** and ready to go. Everything will work automatically once you:
1. ✅ Add `.env` variables
2. ✅ Run migration
3. ✅ Restart services
4. 🔄 Update IPs when Mac minis arrive

