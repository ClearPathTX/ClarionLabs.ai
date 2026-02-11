# Mac Mini Fleet Setup Checklist

Use this checklist to track your progress through the Mac mini setup process.

## Phase 1: Pre-Setup (Before Touching Macs)

### Preparation
- [ ] Identify which 4 Mac minis will be used
- [ ] Collect these details for each device:
  - [ ] Device 1: IP/Hostname: _________, Phone Number: _________, iMessage Account: _________
  - [ ] Device 2: IP/Hostname: _________, Phone Number: _________, iMessage Account: _________
  - [ ] Device 3: IP/Hostname: _________, Phone Number: _________, iMessage Account: _________
  - [ ] Device 4: IP/Hostname: _________, Phone Number: _________, iMessage Account: _________

### SSH Key Generation
- [ ] Generate SSH key pair on your laptop/server:
  ```bash
  ssh-keygen -t ed25519 -f ~/.ssh/mac_mini_fleet -N ""
  ```
- [ ] Verify key exists:
  ```bash
  ls -la ~/.ssh/mac_mini_fleet*
  # Should show both mac_mini_fleet and mac_mini_fleet.pub
  ```
- [ ] Save the public key content for copying to Macs:
  ```bash
  cat ~/.ssh/mac_mini_fleet.pub
  # Copy output for next steps
  ```

---

## Phase 2: Mac Mini Hardware Setup (Per Device)

### Device #1: _________________ (IP: _________________ Phone: _________________)

#### SSH & Network
- [ ] Enable SSH on Mac mini
  - System Settings → General → Sharing → Remote Login
  - [ ] Add or create SSH user account (`bencastro`)

- [ ] Test SSH before proceeding:
  ```bash
  ssh bencastro@<IP_ADDRESS>
  # Should connect successfully
  ```

- [ ] Create `.ssh` directory and add public key:
  ```bash
  mkdir -p ~/.ssh && chmod 700 ~/.ssh
  nano ~/.ssh/authorized_keys
  # Paste public key from ~/.ssh/mac_mini_fleet.pub
  # Save: Ctrl+X, Y, Enter
  chmod 600 ~/.ssh/authorized_keys
  ```

- [ ] Verify key authentication works:
  ```bash
  ssh -i ~/.ssh/mac_mini_fleet bencastro@<IP_ADDRESS> "echo 'Connected'"
  ```

#### iMessage Setup
- [ ] Sign in to iMessage
  - System Settings → Messages
  - [ ] Sign in with Apple ID: _________________
  - [ ] Verify iMessage is enabled (toggle is ON)
  - [ ] Send test message manually to verify it works

- [ ] Enable Messages automation
  - System Settings → Privacy & Security → Automation
  - [ ] Terminal/Script Editor is in the list
  - [ ] Messages has checkbox enabled for Terminal

- [ ] Keep Messages app running
  - System Settings → General → Login Items
  - [ ] Add `Messages.app` to start at boot

#### AppleScript Setup
- [ ] Create directory for scripts:
  ```bash
  mkdir -p "/Users/bencastro/Phone farm"
  ```

- [ ] Create `send_message.scpt`:
  ```bash
  nano "/Users/bencastro/Phone farm/send_message.scpt"
  # Copy content from MAC_MINI_FLEET_SETUP.md, Part 1, Step 3
  chmod +x "/Users/bencastro/Phone farm/send_message.scpt"
  ```

- [ ] Test AppleScript locally:
  ```bash
  osascript "/Users/bencastro/Phone farm/send_message.scpt" "+12223334444" "Test"
  # Should appear in Messages and return timestamp
  ```

#### Messages Database
- [ ] Verify database exists:
  ```bash
  ls -la ~/Library/Messages/chat.db
  ```

- [ ] Test SQL query access:
  ```bash
  sqlite3 ~/Library/Messages/chat.db "SELECT COUNT(*) FROM message;"
  # Should return a number
  ```

#### Remote Testing (From Your Laptop)
- [ ] Test SSH + AppleScript execution:
  ```bash
  ssh -i ~/.ssh/mac_mini_fleet bencastro@<IP_ADDRESS> \
    'osascript "/Users/bencastro/Phone farm/send_message.scpt" "+12223334444" "Remote test"'
  # Should work without errors
  ```

- [ ] Test SSH + SQL query:
  ```bash
  ssh -i ~/.ssh/mac_mini_fleet bencastro@<IP_ADDRESS> \
    'sqlite3 ~/Library/Messages/chat.db "SELECT COUNT(*) FROM message;"'
  # Should return message count
  ```

---

### Device #2: _________________ (IP: _________________ Phone: _________________)

Repeat all of Phase 2 checklist items above for Device #2

#### SSH & Network
- [ ] Enable SSH on Mac mini
- [ ] Create `.ssh` directory and add public key
- [ ] Verify key authentication works

#### iMessage Setup
- [ ] Sign in to iMessage with Apple ID: _________________
- [ ] Verify iMessage is enabled
- [ ] Enable Messages automation

#### AppleScript Setup
- [ ] Create `/Users/bencastro/Phone farm` directory
- [ ] Create `send_message.scpt`
- [ ] Test AppleScript locally

#### Messages Database
- [ ] Verify database exists
- [ ] Test SQL query access

#### Remote Testing
- [ ] Test SSH + AppleScript execution
- [ ] Test SSH + SQL query

---

### Device #3: _________________ (IP: _________________ Phone: _________________)

Repeat all of Phase 2 checklist items above for Device #3

#### SSH & Network
- [ ] Enable SSH on Mac mini
- [ ] Create `.ssh` directory and add public key
- [ ] Verify key authentication works

#### iMessage Setup
- [ ] Sign in to iMessage with Apple ID: _________________
- [ ] Verify iMessage is enabled
- [ ] Enable Messages automation

#### AppleScript Setup
- [ ] Create `/Users/bencastro/Phone farm` directory
- [ ] Create `send_message.scpt`
- [ ] Test AppleScript locally

#### Messages Database
- [ ] Verify database exists
- [ ] Test SQL query access

#### Remote Testing
- [ ] Test SSH + AppleScript execution
- [ ] Test SSH + SQL query

---

### Device #4: _________________ (IP: _________________ Phone: _________________)

Repeat all of Phase 2 checklist items above for Device #4

#### SSH & Network
- [ ] Enable SSH on Mac mini
- [ ] Create `.ssh` directory and add public key
- [ ] Verify key authentication works

#### iMessage Setup
- [ ] Sign in to iMessage with Apple ID: _________________
- [ ] Verify iMessage is enabled
- [ ] Enable Messages automation

#### AppleScript Setup
- [ ] Create `/Users/bencastro/Phone farm` directory
- [ ] Create `send_message.scpt`
- [ ] Test AppleScript locally

#### Messages Database
- [ ] Verify database exists
- [ ] Test SQL query access

#### Remote Testing
- [ ] Test SSH + AppleScript execution
- [ ] Test SSH + SQL query

---

## Phase 3: Backend Configuration

### Environment Setup
- [ ] Open `.env` file in repository
- [ ] Set `MAC_MINI_ENABLED=false` (for initial testing)
- [ ] Update MAC_MINI_HOSTS with actual IP addresses:
  ```bash
  MAC_MINI_HOSTS=192.168.1.101,192.168.1.102,192.168.1.103,192.168.1.104
  ```

- [ ] Update MAC_MINI_PHONE_NUMBERS (must match order of hosts):
  ```bash
  MAC_MINI_PHONE_NUMBERS=+12223334444,+15556667777,+18889990000,+13334445555
  ```

- [ ] Verify other MAC_MINI settings are correct:
  - [ ] `MAC_MINI_SSH_USER=bencastro`
  - [ ] `MAC_MINI_SSH_KEY_PATH=/Users/benjamincastro/.ssh/mac_mini_fleet`
  - [ ] `MAC_MINI_SCRIPT_PATH=/Users/bencastro/Phone farm/send_message.scpt`
  - [ ] `MAC_MINI_DB_PATH=/Users/bencastro/Library/Messages/chat.db`
  - [ ] `MAC_MINI_POLL_INTERVAL=30`
  - [ ] `MAC_MINI_POLL_LOOKBACK=300`
  - [ ] `MAC_MINI_SSH_TIMEOUT=10`

### Verification
- [ ] Test configuration loads in Python:
  ```bash
  python -c "
  from app.core.config import settings
  print('Hosts:', settings.get_mac_mini_hosts())
  print('Phones:', settings.get_mac_mini_phone_numbers())
  "
  ```
  Should output your 4 devices

---

## Phase 4: Code Verification

### Check Implementation Files
- [ ] Verify `app/services/mac_mini_fleet_service.py` exists
  ```bash
  wc -l app/services/mac_mini_fleet_service.py
  # Should be ~560 lines
  ```

- [ ] Verify `app/workers/mac_mini_polling_tasks.py` exists
  ```bash
  wc -l app/workers/mac_mini_polling_tasks.py
  # Should be ~400 lines
  ```

- [ ] Verify exception classes exist:
  ```bash
  python -c "from app.services.message_provider_exceptions import MacMiniFleetError; print('Exceptions OK')"
  ```

### Import Tests
- [ ] Verify all imports work:
  ```bash
  python -c "
  from app.services.mac_mini_fleet_service import MacMiniFleetManager
  from app.workers.mac_mini_polling_tasks import poll_incoming_messages, health_check_fleet
  print('All imports successful')
  "
  ```

- [ ] Test fleet manager instantiation:
  ```bash
  python -c "
  from app.services.mac_mini_fleet_service import get_mac_mini_fleet_manager
  manager = get_mac_mini_fleet_manager()
  print('Fleet manager created')
  print('Devices configured:', len(manager._devices))
  "
  ```

---

## Phase 5: Pre-Testing

### Database Check
- [ ] Verify database migrations applied:
  ```bash
  psql -h localhost -U postgres -d clearpath_app_db -c \
    "SELECT COUNT(*) FROM information_schema.tables WHERE table_name='mac_mini_health_log';"
  # Should return 1
  ```

- [ ] Check tables exist:
  ```bash
  psql -h localhost -U postgres -d clearpath_app_db -c "\dt" | grep mac_mini
  # Should show:
  # - mac_mini_devices
  # - mac_mini_health_log
  ```

### Dependencies
- [ ] Verify `paramiko` installed:
  ```bash
  python -c "import paramiko; print('paramiko version:', paramiko.__version__)"
  ```

### Celery Configuration
- [ ] Check Celery beat schedule includes polling tasks:
  ```bash
  grep -A 10 "beat_schedule" app/workers/celery_app.py
  # Should show:
  # - mac-mini-poll-messages
  # - mac-mini-health-check
  ```

---

## Phase 6: Testing (With MAC_MINI_ENABLED=false)

### Start Services
- [ ] Start FastAPI server:
  ```bash
  cd /Users/benjamincastro/Documents/GitHub/ClarionLabs.ai
  uvicorn app.main:app --reload --port 8000
  # Should start without errors
  ```

- [ ] In another terminal, start Celery worker:
  ```bash
  cd /Users/benjamincastro/Documents/GitHub/ClarionLabs.ai
  celery -A app.workers.celery_app worker --loglevel=info
  # Should start and show "celery@..."
  ```

- [ ] In third terminal, start Celery beat:
  ```bash
  cd /Users/benjamincastro/Documents/GitHub/ClarionLabs.ai
  celery -A app.workers.celery_app beat --loglevel=info
  # Should show "celery beat v..." and scheduled tasks
  ```

### Test Without Mac Minis
- [ ] Get an auth token for testing:
  ```bash
  # Use existing test token or create one via login endpoint
  TOKEN="your_test_token_here"
  ```

- [ ] Check fleet status (should show disabled):
  ```bash
  curl -H "Authorization: Bearer $TOKEN" \
    http://localhost:8000/api/v1/mac-mini/fleet-status | jq '.'
  # Should show: "enabled": false
  ```

---

## Phase 7: Enable and Test Live

### Enable Mac Mini Fleet
- [ ] Set in `.env`:
  ```bash
  MAC_MINI_ENABLED=true
  ```

- [ ] Restart FastAPI server (Ctrl+C, then rerun)

- [ ] Verify enabled:
  ```bash
  curl -H "Authorization: Bearer $TOKEN" \
    http://localhost:8000/api/v1/mac-mini/fleet-status | jq '.enabled'
  # Should return: true
  ```

### Test Message Sending
- [ ] Send test message via API:
  ```bash
  curl -X POST "http://localhost:8000/api/v1/messenger/conversations/1/send" \
    -H "Authorization: Bearer $TOKEN" \
    -H "Content-Type: application/json" \
    -d '{"content": "Test from Mac mini", "phone": "+12223334444"}'
  ```
  - [ ] Response code is 200
  - [ ] `message_provider` is `"mac_mini"`
  - [ ] `mac_mini_device_id` is 1-4
  - [ ] Message appears in Messages app on first device

- [ ] Send 4 messages total (to test round-robin):
  ```bash
  for i in {1..4}; do
    curl -X POST "http://localhost:8000/api/v1/messenger/conversations/1/send" \
      -H "Authorization: Bearer $TOKEN" \
      -H "Content-Type: application/json" \
      -d "{\"content\": \"Test message $i\", \"phone\": \"+12223334444\"}"
    sleep 2
  done
  ```
  - [ ] Message 1 sent via Device 1
  - [ ] Message 2 sent via Device 2
  - [ ] Message 3 sent via Device 3
  - [ ] Message 4 sent via Device 4

### Test Incoming Messages
- [ ] Send SMS/iMessage to first Mac mini phone number
- [ ] Wait 30-60 seconds for polling task
- [ ] Check database:
  ```bash
  psql -h localhost -U postgres -d clearpath_app_db -c \
    "SELECT direction, message_provider, content FROM lead_messages \
     WHERE message_provider='mac_mini' ORDER BY created_at DESC LIMIT 5;"
  ```
  - [ ] Message appears with `direction='inbound'`
  - [ ] Message appears with `message_provider='mac_mini'`
  - [ ] Correct content is stored

### Test Health Checks
- [ ] Verify health check logs exist:
  ```bash
  psql -h localhost -U postgres -d clearpath_app_db -c \
    "SELECT device_id, status, response_time_ms FROM mac_mini_health_log \
     ORDER BY checked_at DESC LIMIT 10;"
  ```
  - [ ] Shows all 4 devices
  - [ ] Status is 'success' for all
  - [ ] Response times < 5000ms

### Test Device Failover
- [ ] Disconnect one Mac mini from network (unplug ethernet or disable WiFi)
- [ ] Send message via API
  - [ ] Should fail that device
  - [ ] Should retry with next device
  - [ ] Message should eventually send
  - [ ] Logs should show device failure and retry
- [ ] Reconnect the Mac mini
- [ ] Verify health check detects it's back online

---

## Phase 8: Production Deployment

### Deploy to AWS EC2
- [ ] Copy SSH key to EC2:
  ```bash
  scp ~/.ssh/mac_mini_fleet ubuntu@YOUR_EC2_IP:~/.ssh/mac_mini_fleet
  chmod 600 ~/.ssh/mac_mini_fleet
  ```

- [ ] Update `.env` on EC2 with correct MAC_MINI_* settings
- [ ] Set `MAC_MINI_ENABLED=true`

### Network Configuration
- [ ] If Mac minis are behind firewall:
  - [ ] Set up VPN tunnel (OpenVPN/WireGuard)
  - [ ] Use internal VPN IPs in MAC_MINI_HOSTS
  - [ ] Verify SSH works through VPN

- [ ] If Mac minis are on public network:
  - [ ] Use public IPs in MAC_MINI_HOSTS
  - [ ] Verify firewall allows port 22 (SSH)
  - [ ] Consider restricting SSH to EC2 IP only

### Start Services on EC2
- [ ] Start FastAPI (via supervisor/systemd)
- [ ] Start Celery worker
- [ ] Start Celery beat

### Verify Production
- [ ] Run test script:
  ```bash
  ./scripts/test_mac_mini_fleet.sh $TOKEN
  ```

- [ ] Monitor logs for first 24 hours:
  ```bash
  tail -f /var/log/clearpath.log | grep mac_mini
  ```

- [ ] Check health status hourly:
  ```bash
  curl -H "Authorization: Bearer $TOKEN" \
    https://YOUR_DOMAIN/api/v1/mac-mini/fleet-status | jq '.healthy_devices'
  ```

---

## Final Verification ✅

After completing all phases, verify:

- [ ] Can send messages via 4 Mac minis in round-robin order
- [ ] Can receive messages from all 4 phone numbers
- [ ] Celery polling runs every 30 seconds (check logs)
- [ ] Health checks run every 60 seconds
- [ ] Device failover works correctly
- [ ] No SendBlue API calls in logs (completely replaced)
- [ ] Database shows correct `message_provider='mac_mini'` values
- [ ] Fleet status endpoint returns all 4 devices as healthy
- [ ] Round-robin rotation is balanced (roughly equal messages per device)

---

## Troubleshooting Quick Reference

| Issue | Quick Fix |
|-------|-----------|
| "SSH connection failed" | Check SSH key permissions: `chmod 600 ~/.ssh/mac_mini_fleet` |
| "AppleScript failed" | Verify script permissions: `chmod +x "/Users/bencastro/Phone farm/send_message.scpt"` |
| "Messages database locked" | Messages app may be reading DB, Celery will retry automatically |
| "All devices failed" | Check `/api/v1/mac-mini/fleet-status` for health status |
| "No incoming messages detected" | Wait 30 seconds for polling cycle, check `MAC_MINI_POLL_INTERVAL` |
| "Rotation stuck on Device 1" | Check for exceptions in Celery logs, device may have crashed |

---

## Notes

- Keep track of which phone numbers are on which devices (for testing)
- Document each device's Mac OS version (for AppleScript compatibility)
- Note the timezone of each device (may affect message timestamps)
- Keep SSH key secure (only on laptop and EC2)
- Disable SSH when not actively developing (System Settings → Sharing → uncheck Remote Login)

---

**Estimated Time**:
- Phase 1 (Pre-Setup): 30 minutes
- Phase 2 (Per Device): 30-45 minutes × 4 = 2-3 hours
- Phase 3 (Backend Config): 15 minutes
- Phase 4 (Code Verify): 10 minutes
- Phase 5 (Pre-Testing): 10 minutes
- Phase 6-7 (Testing): 30 minutes
- Phase 8 (Production): 30 minutes
- **Total**: ~5-6 hours end-to-end

**Good Luck!** 🚀
