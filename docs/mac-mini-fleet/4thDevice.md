# Adding 4th Mac Mini (New York - Device 4)

## Current State
- Device 4 (NY) is configured as a **placeholder** in `.env` and `docker-compose.prod.yml`
- Config exists but there is **no physical Mac Mini connected yet**
- Celery polling logs show expected error: `Unable to connect to port 2204` (no tunnel)
- Health check foreign key error because Device 4 is not in the `mac_mini_devices` DB table

## Existing Placeholder Config (.env)
```
MAC_MINI_DEVICE_4_HOST=host.docker.internal
MAC_MINI_DEVICE_4_PHONE=+19175651372
MAC_MINI_DEVICE_4_STATE=NY
MAC_MINI_DEVICE_4_AREA_CODE=917
MAC_MINI_DEVICE_4_LAT=40.7128
MAC_MINI_DEVICE_4_LON=-74.0060
MAC_MINI_DEVICE_4_SSH_USER=johnsmith
MAC_MINI_DEVICE_4_SSH_PORT=2204
MAC_MINI_DEVICE_4_SCRIPT_PATH=/Users/johnsmith/Phone farm/send_message.scpt
MAC_MINI_DEVICE_4_DB_PATH=/Users/johnsmith/Library/Messages/chat.db
```

## Steps to Add Device 4

### 1. Physical Mac Mini Setup
- Get a Mac Mini with an iMessage-capable Apple ID (917 area code number)
- Connect it to the same LAN as the other Mac Minis (10.1.10.x network)
- Note its local IP address (e.g., `10.1.10.XX`)
- Create a macOS user account (update `SSH_USER` in .env if different from `johnsmith`)

### 2. Install send_message.scpt
- Copy `send_message.scpt` to `~/Phone farm/send_message.scpt` on the new Mac Mini
- This AppleScript is what sends iMessages via the Messages app

### 3. SSH Key Setup on the Mac Mini
- Copy the fleet SSH public key to the Mac Mini's `~/.ssh/authorized_keys`:
  ```bash
  # From AWS:
  ssh-copy-id -i /home/ubuntu/.ssh/mac_mini_fleet.pub <user>@10.1.10.XX
  ```
- Or manually append the public key to `~/.ssh/authorized_keys` on the Mac Mini

### 4. Set Up Reverse SSH Tunnel (autossh)
Each Mac Mini runs an autossh reverse tunnel back to AWS so Celery can reach it.

On the new Mac Mini, install autossh:
```bash
brew install autossh
```

Create a launchd plist at `~/Library/LaunchAgents/com.clarionlabs.reverse-tunnel.plist`:
```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.clarionlabs.reverse-tunnel</string>
    <key>ProgramArguments</key>
    <array>
        <string>/opt/homebrew/bin/autossh</string>
        <string>-M</string>
        <string>0</string>
        <string>-N</string>
        <string>-R</string>
        <string>2204:localhost:22</string>
        <string>ubuntu@your-ecs-bastion-host</string> <!-- Was 18.188.30.46 (legacy EC2). Update to ECS bastion/jump host IP -->
        <string>-i</string>
        <string>/Users/<USERNAME>/.ssh/aws_tunnel_key</string>
        <string>-o</string>
        <string>ServerAliveInterval=30</string>
        <string>-o</string>
        <string>ServerAliveCountMax=3</string>
        <string>-o</string>
        <string>StrictHostKeyChecking=no</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
</dict>
</plist>
```

Load it:
```bash
launchctl load ~/Library/LaunchAgents/com.clarionlabs.reverse-tunnel.plist
```

### 5. chat.db Full Disk Access Workaround
macOS 26.2+ blocks SSH from reading `~/Library/Messages/chat.db` due to TCC/SIP.

Workaround: set up a chat.db mirror (same as Device 1):
```bash
# Create mirror directory
mkdir -p ~/chat_db_mirror

# Create launchd plist to copy chat.db every 15 seconds
cat > ~/Library/LaunchAgents/com.clarionlabs.chatdb-mirror.plist << 'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.clarionlabs.chatdb-mirror</string>
    <key>ProgramArguments</key>
    <array>
        <string>/bin/cp</string>
        <string>/Users/<USERNAME>/Library/Messages/chat.db</string>
        <string>/Users/<USERNAME>/chat_db_mirror/chat.db</string>
    </array>
    <key>StartInterval</key>
    <integer>15</integer>
    <key>RunAtLoad</key>
    <true/>
</dict>
</plist>
EOF

launchctl load ~/Library/LaunchAgents/com.clarionlabs.chatdb-mirror.plist
```

Then update `.env` on AWS:
```
MAC_MINI_DEVICE_4_DB_PATH=/Users/<USERNAME>/chat_db_mirror/chat.db
```

### 6. Grant Terminal Full Disk Access
On the Mac Mini GUI:
1. System Settings > Privacy & Security > Full Disk Access
2. Enable **Terminal** (so the launchd cp job can read chat.db)

### 7. Verify Tunnel from AWS
```bash
# SSH to AWS (legacy EC2 - production now on ECS Fargate)
ssh ubuntu@your-ecs-bastion-host

# Check tunnel port is listening
ss -tlnp | grep 2204

# Test SSH through tunnel
ssh -p 2204 -i /home/ubuntu/.ssh/mac_mini_fleet <user>@localhost whoami

# Test chat.db read
ssh -p 2204 -i /home/ubuntu/.ssh/mac_mini_fleet <user>@localhost \
  'sqlite3 ~/chat_db_mirror/chat.db "SELECT COUNT(*) FROM message;"'
```

### 8. Update .env with Final Values
Update these in `.env` (both local and on AWS at `/opt/clearpath-ml-analytics/.env`):
- `MAC_MINI_DEVICE_4_SSH_USER` - actual macOS username
- `MAC_MINI_DEVICE_4_PHONE` - actual iMessage phone number
- `MAC_MINI_DEVICE_4_DB_PATH` - use mirror path: `/Users/<user>/chat_db_mirror/chat.db`
- `MAC_MINI_DEVICE_4_SCRIPT_PATH` - actual path to send_message.scpt

### 9. Add Device 4 to Database
Insert Device 4 into the `mac_mini_devices` table so health check logging works:
```sql
INSERT INTO mac_mini_devices (id, device_id, hostname, phone_number, state, is_active)
VALUES (4, 4, 'host.docker.internal', '+19175651372', 'NY', true);
```

### 10. Restart Celery Workers
```bash
cd /opt/clearpath-ml-analytics
docker restart clearpath-ml-analytics-celery-1 clearpath-ml-analytics-celery-2 clearpath-celery-beat
```

## Architecture Reference
```
Mac Mini 1 (IL) --autossh--> AWS:2201 --> Celery container
Mac Mini 2 (CA) --autossh--> AWS:2202 --> Celery container
Mac Mini 3 (FL) --autossh--> AWS:2203 --> Celery container
Mac Mini 4 (NY) --autossh--> AWS:2204 --> Celery container (NEW)

Celery containers reach tunnels via host.docker.internal:<port>
```

## Files That Need Updates
- `.env` (local + AWS) - Device 4 config values
- Database - Insert device 4 row into `mac_mini_devices` table
- No code changes needed - Device 4 config slots already exist
