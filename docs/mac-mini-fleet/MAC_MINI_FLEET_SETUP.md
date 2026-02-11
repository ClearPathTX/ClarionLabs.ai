# Mac Mini iMessage Fleet - Complete Setup Guide

This guide walks you through setting up and testing the Mac mini iMessage fleet for local development and production deployment.

## Overview

The Mac mini fleet replaces SendBlue with local iMessage devices using SSH for remote control:

```
AWS EC2 Backend (FastAPI)
    ↓ SSH
[Mac Mini 1 - Phone #1] ──┐
[Mac Mini 2 - Phone #2]  ├─ Round-robin rotation
[Mac Mini 3 - Phone #3]  │  Celery polls every 30s
[Mac Mini 4 - Phone #4] ──┘
    ↓ AppleScript
macOS Messages App
    ↓ SQLite polling
~/Library/Messages/chat.db
```

## Architecture

### How It Works

1. **Message Sending**: FastAPI endpoint calls `MacMiniFleetManager.send_message()`
2. **Round-Robin**: Deque rotates devices: popleft() → use → append()
3. **SSH Execution**: AppleScript runs on Mac mini to send message
4. **Message Polling**: Celery task polls every 30 seconds
5. **Health Checks**: SSH connectivity test every 60 seconds
6. **Failover**: If device fails, try next device; if all fail, raise exception

### Key Benefits

- ✅ No third-party SMS provider costs ($6k+/year)
- ✅ Complete privacy (messages stay local)
- ✅ Unlimited message volume
- ✅ Automatic device rotation
- ✅ Health monitoring and failover
- ✅ Works with private network (no public IPs needed)

---

## Part 1: Mac Mini Hardware Setup (Per Device)

### Prerequisites

- 4 Mac mini computers (2020 or newer recommended)
- Each with unique iMessage account (or unique phone number)
- macOS Ventura or newer
- Admin access to each device
- SSH enabled

### Step 1: OS Configuration

On **each Mac mini**:

1. **Enable Remote Login (SSH)**
   ```bash
   # Open System Settings → General → Sharing
   # Enable "Remote Login"
   # Add your user or create a new SSH user
   ```

2. **Create SSH User** (if needed)
   ```bash
   # On Mac mini, create dedicated SSH user
   sudo dscl . -create /Users/bencastro
   sudo dscl . -create /Users/bencastro UserShell /bin/bash
   sudo dscl . -create /Users/bencastro RealName "Ben Castro"
   sudo dscl . -create /Users/bencastro UniqueID 501
   sudo dscl . -create /Users/bencastro PrimaryGroupID 20
   sudo dscl . -create /Users/bencastro NFSHomeDirectory /Users/bencastro
   sudo createhomedir -c -u bencastro
   ```

3. **Set Up SSH Key Authentication**

   On **your laptop/server** (where FastAPI runs):
   ```bash
   # Generate SSH key pair (do this ONCE, then copy to all 4 Macs)
   ssh-keygen -t ed25519 -f ~/.ssh/mac_mini_fleet -N ""

   # This creates:
   # ~/.ssh/mac_mini_fleet (private key - KEEP SECRET)
   # ~/.ssh/mac_mini_fleet.pub (public key - copy to Macs)
   ```

   On **each Mac mini**:
   ```bash
   # Create .ssh directory
   mkdir -p ~/.ssh
   chmod 700 ~/.ssh

   # Copy public key from your laptop
   # Option 1: Via ssh-copy-id
   ssh-copy-id -i ~/.ssh/mac_mini_fleet.pub bencastro@MAC_MINI_IP

   # Option 2: Manual paste
   nano ~/.ssh/authorized_keys
   # Paste content of ~/.ssh/mac_mini_fleet.pub
   # Save: Ctrl+X, Y, Enter

   chmod 600 ~/.ssh/authorized_keys
   ```

### Step 2: iMessage Configuration

On **each Mac mini**:

1. **Sign In to iMessage**
   - System Settings → Messages
   - Sign in with unique Apple ID or phone number
   - Verify that iMessage is enabled
   - Allow Messages app full screen access if prompted

2. **Verify iMessage Works**
   - Send a test message from Messages app manually
   - Verify it goes out as iMessage (blue bubbles)
   - If SMS fallback (green bubbles), check network connectivity

3. **Set Up AppleScript Automation**
   - System Settings → Privacy & Security → Automation
   - Add Terminal/Script Editor to allow Messages automation
   - Enable "Messages" under automation

4. **Keep Messages App Running**
   - Messages must stay open for iMessage to work
   - Set System Settings → General → Login Items
   - Add Messages.app to start on boot
   - Or use a LaunchAgent (see Part 2)

### Step 3: AppleScript Setup

On **each Mac mini**, create the AppleScript that sends messages:

1. **Create Directory**
   ```bash
   mkdir -p "/Users/bencastro/Phone farm"
   ```

2. **Create AppleScript File**
   ```bash
   nano "/Users/bencastro/Phone farm/send_message.scpt"
   ```

3. **Paste AppleScript Content**
   ```applescript
   on run argv
       if (count of argv) < 2 then
           error "Usage: send_message.scpt <phone> <message>"
       end if

       set recipientPhone to item 1 of argv
       set messageText to item 2 of argv

       tell application "Messages"
           activate
           set targetBuddy to participant recipientPhone of (1st service whose service type = iMessage)
           send messageText to targetBuddy

           -- Return message ID (timestamp)
           return (current date) as text
       end tell
   end run
   ```

4. **Make Executable**
   ```bash
   chmod +x "/Users/bencastro/Phone farm/send_message.scpt"
   ```

5. **Test Locally**
   ```bash
   osascript "/Users/bencastro/Phone farm/send_message.scpt" "+12223334444" "Test message"
   ```
   - Should appear in Messages app
   - Should return timestamp

### Step 4: Messages Database Access

1. **Verify Database Path**
   ```bash
   ls -la ~/Library/Messages/chat.db
   # Should output something like:
   # -rw-r--r--  1 bencastro  staff  1234567 Feb  6 10:30 ~/Library/Messages/chat.db
   ```

2. **Grant SQL Access** (may be required on newer macOS)
   ```bash
   # SQLite can be run without special permissions usually
   sqlite3 ~/Library/Messages/chat.db "SELECT COUNT(*) FROM message;"
   # Should return a number (count of messages)
   ```

3. **Verify SSH Database Query Works**
   ```bash
   # From your laptop, test SSH + SQL command
   ssh bencastro@MAC_MINI_IP 'sqlite3 ~/Library/Messages/chat.db "SELECT COUNT(*) FROM message;"'
   # Should return message count
   ```

---

## Part 2: SSH Connectivity Testing

### Gather Device Information

Before proceeding, collect these details for each Mac mini:

| Device | Hostname/IP | Phone Number | iMessage Account |
|--------|-------------|--------------|-----------------|
| 1 | `192.168.1.101` | `+12223334444` | `unique.apple.id@icloud.com` |
| 2 | `192.168.1.102` | `+15556667777` | `another.id@icloud.com` |
| 3 | `192.168.1.103` | `+18889990000` | `third.id@icloud.com` |
| 4 | `192.168.1.104` | `+13334445555` | `fourth.id@icloud.com` |

### Test SSH Connections

From your **laptop/server** where FastAPI runs:

```bash
# Test SSH connectivity to each device
for i in 1 2 3 4; do
    ip="192.168.1.10$i"
    echo "Testing connection to Mac Mini $i ($ip)..."
    ssh -i ~/.ssh/mac_mini_fleet bencastro@$ip "echo 'Connected to Device $i' && osascript --version"
    echo "---"
done
```

Expected output:
```
Testing connection to Mac Mini 1 (192.168.1.101)...
Connected to Device 1
2.8.3
---
```

### Create SSH Config (Optional but Recommended)

Add to `~/.ssh/config`:

```
Host mac-mini-1
    HostName 192.168.1.101
    User bencastro
    IdentityFile ~/.ssh/mac_mini_fleet
    StrictHostKeyChecking accept-new

Host mac-mini-2
    HostName 192.168.1.102
    User bencastro
    IdentityFile ~/.ssh/mac_mini_fleet
    StrictHostKeyChecking accept-new

Host mac-mini-3
    HostName 192.168.1.103
    User bencastro
    IdentityFile ~/.ssh/mac_mini_fleet
    StrictHostKeyChecking accept-new

Host mac-mini-4
    HostName 192.168.1.104
    User bencastro
    IdentityFile ~/.ssh/mac_mini_fleet
    StrictHostKeyChecking accept-new
```

Then test:
```bash
ssh mac-mini-1 "echo 'Test'"
```

---

## Part 3: Configure ClarionLabs Backend

### Update .env File

Update `/Users/benjamincastro/Documents/GitHub/ClarionLabs.ai/.env`:

```bash
# ========================================
# MAC MINI IMESSAGE FLEET
# ========================================

# Enable Mac mini fleet (set to true when ready to test)
MAC_MINI_ENABLED=false  # Start with false, set to true after testing

# SSH User (consistent across all devices)
MAC_MINI_SSH_USER=bencastro

# SSH Private Key Path
MAC_MINI_SSH_KEY_PATH=/Users/benjamincastro/.ssh/mac_mini_fleet

# Comma-separated list of Mac mini hostnames/IPs
MAC_MINI_HOSTS=192.168.1.101,192.168.1.102,192.168.1.103,192.168.1.104

# Comma-separated list of phone numbers (must match device order)
MAC_MINI_PHONE_NUMBERS=+12223334444,+15556667777,+18889990000,+13334445555

# Script path (same on all devices)
MAC_MINI_SCRIPT_PATH=/Users/bencastro/Phone farm/send_message.scpt

# Messages database path (same on all devices)
MAC_MINI_DB_PATH=/Users/bencastro/Library/Messages/chat.db

# Polling interval (seconds) - how often to check for new messages
MAC_MINI_POLL_INTERVAL=30

# Polling lookback (seconds) - only check messages from last N seconds
MAC_MINI_POLL_LOOKBACK=300  # 5 minutes

# SSH timeout (seconds)
MAC_MINI_SSH_TIMEOUT=10

# Max retry attempts when device fails
MAC_MINI_MAX_RETRY_ATTEMPTS=2
```

### Verify Configuration Loads

```bash
cd /Users/benjamincastro/Documents/GitHub/ClarionLabs.ai

# Run Python to verify config loads
python -c "
from app.core.config import settings
print('MAC_MINI_ENABLED:', settings.MAC_MINI_ENABLED)
print('MAC_MINI_HOSTS:', settings.get_mac_mini_hosts())
print('MAC_MINI_PHONE_NUMBERS:', settings.get_mac_mini_phone_numbers())
print('SSH Key Path:', settings.MAC_MINI_SSH_KEY_PATH)
"
```

Expected output:
```
MAC_MINI_ENABLED: False
MAC_MINI_HOSTS: ['192.168.1.101', '192.168.1.102', '192.168.1.103', '192.168.1.104']
MAC_MINI_PHONE_NUMBERS: ['+12223334444', '+15556667777', '+18889990000', '+13334445555']
SSH Key Path: /Users/benjamincastro/.ssh/mac_mini_fleet
```

---

## Part 4: Testing the Implementation

### Unit Tests

```bash
cd /Users/benjamincastro/Documents/GitHub/ClarionLabs.ai

# Run tests specific to Mac mini fleet
pytest tests/services/test_mac_mini_fleet_service.py -v

# Expected tests:
# - test_round_robin_rotation()
# - test_ssh_connection_pool()
# - test_device_failover()
# - test_normalize_phone_numbers()
# - test_applescript_execution()
```

### Integration Test: Send Message

1. **Enable MAC_MINI in .env**
   ```bash
   MAC_MINI_ENABLED=true
   ```

2. **Start FastAPI**
   ```bash
   cd /Users/benjamincastro/Documents/GitHub/ClarionLabs.ai
   uvicorn app.main:app --reload --port 8000
   ```

3. **Send Test Message via API**
   ```bash
   # Get an auth token first
   TOKEN="YOUR_AUTH_TOKEN_HERE"

   # Send message
   curl -X POST "http://localhost:8000/api/v1/messenger/conversations/1/send" \
     -H "Authorization: Bearer $TOKEN" \
     -H "Content-Type: application/json" \
     -d '{"content": "Test message from fleet", "phone": "+12223334444"}'
   ```

4. **Verify Response**
   - Should return 200 with message details
   - `message_provider` should be `"mac_mini"`
   - `mac_mini_device_id` should be 1-4
   - Message should appear in Messages app on corresponding Mac mini

### Integration Test: Receive Message

1. **Send Message to Mac Mini Phone Number**
   - Send SMS/iMessage to one of the Mac mini phone numbers
   - E.g., text +12223334444

2. **Wait for Polling** (30 seconds)
   - Celery task `poll_incoming_messages` runs every 30s
   - Should query that Mac mini's Messages database

3. **Verify in Database**
   ```bash
   # Connect to database
   psql -h localhost -U postgres -d clearpath_app_db

   # Check incoming messages
   SELECT * FROM lead_messages
   WHERE message_provider = 'mac_mini'
   AND direction = 'inbound'
   ORDER BY created_at DESC
   LIMIT 5;
   ```

   Expected columns:
   - `direction`: `'inbound'`
   - `message_provider`: `'mac_mini'`
   - `mac_mini_device_id`: 1-4
   - `status`: `'received'`

### Health Check Test

```bash
# Endpoint to check fleet status
curl -H "Authorization: Bearer $TOKEN" \
  "http://localhost:8000/api/v1/mac-mini/fleet-status"
```

Expected response:
```json
{
  "enabled": true,
  "total_devices": 4,
  "healthy_devices": 4,
  "rotation_queue": [1, 2, 3, 4],
  "devices": [
    {
      "device_id": 1,
      "hostname": "192.168.1.101",
      "phone_number": "+12223334444",
      "is_healthy": true,
      "total_messages_sent": 2,
      "failed_attempts": 0
    },
    ...
  ],
  "timestamp": "2026-02-06T10:30:45.123456"
}
```

---

## Part 5: Monitoring & Debugging

### View Celery Tasks

```bash
# Watch polling tasks in real-time
celery -A app.workers.celery_app events

# Or use flower for web UI
pip install flower
celery -A app.workers.celery_app flower
# Visit http://localhost:5555
```

### Check Database Health Logs

```bash
psql -h localhost -U postgres -d clearpath_app_db

# View health checks
SELECT * FROM mac_mini_health_log
ORDER BY checked_at DESC
LIMIT 20;

# View device status
SELECT device_id, hostname, is_healthy, last_health_check, total_messages_sent
FROM mac_mini_devices;
```

### View SSH Logs

```bash
# On Mac mini, check SSH logs
log stream --predicate 'eventMessage contains "sshd"' --level debug

# Or check system logs
tail -f /var/log/system.log | grep sshd
```

### Common Issues

#### Issue: "Failed to connect to Mac mini device"

**Solutions**:
1. Verify SSH connectivity manually:
   ```bash
   ssh -i ~/.ssh/mac_mini_fleet bencastro@192.168.1.101
   ```

2. Check SSH key permissions:
   ```bash
   chmod 600 ~/.ssh/mac_mini_fleet
   chmod 700 ~/.ssh
   ```

3. Verify SSH service is running on Mac mini:
   ```bash
   ssh bencastro@192.168.1.101 "sudo systemctl status ssh"
   # Or for Mac:
   ssh bencastro@192.168.1.101 "sudo launchctl list | grep sshd"
   ```

#### Issue: "AppleScript failed - Permission denied"

**Solutions**:
1. Verify AppleScript permissions:
   ```bash
   ls -la "/Users/bencastro/Phone farm/send_message.scpt"
   chmod +x "/Users/bencastro/Phone farm/send_message.scpt"
   ```

2. Check Messages app automation permissions:
   - System Settings → Privacy & Security → Automation
   - Terminal must be in the list
   - Messages must have Terminal checked

3. Test script manually:
   ```bash
   osascript "/Users/bencastro/Phone farm/send_message.scpt" "+12223334444" "Test"
   ```

#### Issue: "Failed to query messages DB"

**Solutions**:
1. Verify database path exists:
   ```bash
   ssh bencastro@192.168.1.101 "ls -la ~/Library/Messages/chat.db"
   ```

2. Test SQL query:
   ```bash
   ssh bencastro@192.168.1.101 'sqlite3 ~/Library/Messages/chat.db "SELECT COUNT(*) FROM message;"'
   ```

3. Close Messages app and try again (database locked):
   ```bash
   # Messages may lock DB during read/write
   # Celery will retry automatically
   ```

#### Issue: "All devices failed - MacMiniAllDevicesFailedError"

**Solutions**:
1. Check health status of all devices:
   ```bash
   curl http://localhost:8000/api/v1/mac-mini/fleet-status
   ```

2. Restart services on unhealthy devices:
   ```bash
   ssh bencastro@192.168.1.101 "pkill -f 'Messages' && sleep 2 && open -a Messages"
   ```

3. Check network connectivity:
   ```bash
   for i in 1 2 3 4; do
       ping -c 1 192.168.1.10$i
   done
   ```

---

## Part 6: Production Deployment

### On AWS EC2

1. **Copy SSH Key**
   ```bash
   # On your laptop
   scp ~/.ssh/mac_mini_fleet ubuntu@YOUR_EC2_IP:~/.ssh/mac_mini_fleet
   ssh ubuntu@YOUR_EC2_IP "chmod 600 ~/.ssh/mac_mini_fleet"
   ```

2. **Update .env on EC2**
   ```bash
   ssh ubuntu@YOUR_EC2_IP
   nano /opt/clearpath-ml-analytics/.env

   # Update MAC_MINI_* variables
   # Use private network IPs if Mac minis are on VPN
   ```

3. **Start Celery Beat Scheduler**
   ```bash
   # The polling tasks require Celery beat
   celery -A app.workers.celery_app beat --loglevel=info
   ```

4. **Verify Tasks Run**
   ```bash
   # Monitor in real-time
   celery -A app.workers.celery_app events

   # Should see:
   # - app.workers.mac_mini_polling_tasks.poll_incoming_messages (every 30s)
   # - app.workers.mac_mini_polling_tasks.health_check_fleet (every 60s)
   ```

### Network Configuration

For AWS deployment with Mac minis on local network:

```
AWS VPN ← → Local Network (Mac minis)
     ↑
     └─ OpenVPN or WireGuard tunnel to private IPs
```

Configure OpenVPN on:
- EC2 instance (VPN server)
- Each Mac mini (VPN client)
- Use internal IPs for MAC_MINI_HOSTS

Example `.env` for production:
```bash
MAC_MINI_HOSTS=10.0.0.101,10.0.0.102,10.0.0.103,10.0.0.104
# Internal VPN IPs instead of public IPs
```

---

## Architecture Reference

### File Structure

```
app/
├── services/
│   ├── mac_mini_fleet_service.py    # Fleet manager (round-robin, SSH)
│   └── message_provider_exceptions.py # Exception classes
├── workers/
│   ├── celery_app.py                 # Celery config with beat schedule
│   └── mac_mini_polling_tasks.py     # Polling & health check tasks
├── routes/
│   └── messenger_api.py              # Updated to use Mac mini fleet
├── models/
│   ├── sqlalchemy_models.py          # Database schemas
│   └── messenger_schemas.py          # API schemas
└── core/
    └── config.py                      # Configuration & environment vars

alembic/
└── versions/
    └── 029_add_mac_mini_fleet_support.py  # Database migration

tests/
└── services/
    └── test_mac_mini_fleet_service.py     # Unit tests
```

### Database Schema

```sql
-- lead_messages
- message_provider: 'mac_mini' | 'sendblue'
- message_provider_id: mac_mini_{device_id}_{rowid}
- mac_mini_device_id: 1-4
- mac_mini_phone_number: +1XXXXXXXXXX

-- mac_mini_devices
- device_id: 1-4
- hostname: IP address
- phone_number: +1XXXXXXXXXX
- is_healthy: boolean
- total_messages_sent: counter

-- mac_mini_health_log
- device_id: 1-4
- check_type: 'ssh'
- status: 'success' | 'failed'
- response_time_ms: integer
```

---

## Success Criteria ✅

After setup, verify:

- ✅ SSH connectivity to all 4 Mac minis
- ✅ AppleScript sends message and returns ID
- ✅ Messages appear in Messages app
- ✅ `MAC_MINI_ENABLED=true` doesn't break API
- ✅ Message sending works via `/messenger/send` endpoint
- ✅ Messages saved to database with `message_provider='mac_mini'`
- ✅ Celery polling task runs every 30 seconds
- ✅ Incoming messages detected within 30 seconds
- ✅ Health check task runs every 60 seconds
- ✅ Round-robin rotation confirmed in logs (1→2→3→4→1...)
- ✅ Device failover works when one device is down
- ✅ All 4 devices shown as healthy in `/mac-mini/fleet-status`

---

## Rollback Plan

If issues occur:

```bash
# Step 1: Disable Mac mini fleet immediately
# Edit .env:
MAC_MINI_ENABLED=false

# Step 2: Restart API server
# Celery will stop polling
# New messages will fail gracefully

# Step 3: Investigate (see Debugging section above)

# Step 4: Re-enable when fixed
MAC_MINI_ENABLED=true
```

---

## Next Steps

1. **Collect Mac mini information** (IPs, phone numbers, iMessage accounts)
2. **Set up SSH keys** following Part 1 & 2
3. **Update .env** following Part 3
4. **Run tests** following Part 4
5. **Deploy** following Part 6

Questions? Check the Debugging section or review the implementation code:
- `app/services/mac_mini_fleet_service.py` - Core logic
- `app/workers/mac_mini_polling_tasks.py` - Celery tasks
- `app/routes/messenger_api.py` - API integration
