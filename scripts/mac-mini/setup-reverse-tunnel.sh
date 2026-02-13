#!/bin/bash
# ============================================================================
# Mac Mini Reverse SSH Tunnel Setup
# ============================================================================
# Run this script ON EACH Mac Mini to create a persistent reverse SSH tunnel
# back to the AWS EC2 instance. This allows Celery workers on AWS to reach
# the Mac Mini via localhost:<TUNNEL_PORT>.
#
# Usage:
#   ./setup-reverse-tunnel.sh <DEVICE_NUMBER> <TUNNEL_PORT> <AWS_HOST> <SSH_USER_ON_MAC>
#
# Examples:
#   ./setup-reverse-tunnel.sh 1 2201 <aws-host-ip> johnsmith   # IL Mac Mini
#   ./setup-reverse-tunnel.sh 2 2202 <aws-host-ip> jimsmith    # CA Mac Mini
#   ./setup-reverse-tunnel.sh 3 2203 <aws-host-ip> bobsmith    # FL Mac Mini
# NOTE: Production moved from EC2 (18.188.30.46) to ECS Fargate. Update AWS_HOST accordingly.
# ============================================================================

set -e

DEVICE_NUM="${1:?Usage: $0 <device_number> <tunnel_port> <aws_host> <ssh_user_on_mac>}"
TUNNEL_PORT="${2:?Usage: $0 <device_number> <tunnel_port> <aws_host> <ssh_user_on_mac>}"
AWS_HOST="${3:?Usage: $0 <device_number> <tunnel_port> <aws_host> <ssh_user_on_mac>}"
SSH_USER="${4:?Usage: $0 <device_number> <tunnel_port> <aws_host> <ssh_user_on_mac>}"
AWS_USER="${5:-ubuntu}"

TUNNEL_KEY="$HOME/.ssh/aws_tunnel_key"
PLIST_LABEL="com.clarionlabs.reverse-tunnel-device${DEVICE_NUM}"
PLIST_PATH="$HOME/Library/LaunchAgents/${PLIST_LABEL}.plist"

echo "================================================"
echo "Mac Mini Reverse SSH Tunnel Setup - Device $DEVICE_NUM"
echo "================================================"
echo "Tunnel Port:  $TUNNEL_PORT"
echo "AWS Host:     $AWS_HOST"
echo "AWS User:     $AWS_USER"
echo "Mac SSH User: $SSH_USER"
echo "================================================"
echo ""

# Step 1: Install autossh
echo "Step 1: Checking for autossh..."
if ! command -v autossh &> /dev/null; then
    echo "Installing autossh via Homebrew..."
    if ! command -v brew &> /dev/null; then
        echo "ERROR: Homebrew not installed. Install it first: https://brew.sh"
        exit 1
    fi
    brew install autossh
    echo "autossh installed."
else
    echo "autossh already installed."
fi
echo ""

# Step 2: Generate SSH keypair for tunnel (if not exists)
echo "Step 2: Checking SSH key for tunnel..."
if [ ! -f "$TUNNEL_KEY" ]; then
    echo "Generating SSH keypair for tunnel authentication..."
    ssh-keygen -t ed25519 -f "$TUNNEL_KEY" -N "" -C "mac-mini-device${DEVICE_NUM}-tunnel"
    echo ""
    echo "=========================================="
    echo "IMPORTANT: Copy this public key to AWS"
    echo "=========================================="
    echo ""
    cat "${TUNNEL_KEY}.pub"
    echo ""
    echo "Run this on the AWS server:"
    echo "  echo '$(cat "${TUNNEL_KEY}.pub")' >> /home/${AWS_USER}/.ssh/authorized_keys"
    echo ""
    echo "=========================================="
    read -p "Press Enter after you've added the key to AWS..."
else
    echo "SSH key already exists at $TUNNEL_KEY"
fi
echo ""

# Step 3: Test SSH connection to AWS
echo "Step 3: Testing SSH connection to AWS..."
if ssh -i "$TUNNEL_KEY" -o ConnectTimeout=10 -o StrictHostKeyChecking=accept-new "${AWS_USER}@${AWS_HOST}" "echo 'SSH connection successful'" 2>/dev/null; then
    echo "SSH connection to AWS verified."
else
    echo "ERROR: Cannot SSH to AWS. Make sure the public key is in authorized_keys."
    echo "Public key: $(cat "${TUNNEL_KEY}.pub")"
    exit 1
fi
echo ""

# Step 4: Unload existing launchd job if present
echo "Step 4: Setting up launchd service..."
if launchctl list 2>/dev/null | grep -q "$PLIST_LABEL"; then
    echo "Unloading existing tunnel service..."
    launchctl unload "$PLIST_PATH" 2>/dev/null || true
fi

# Step 5: Create launchd plist for persistent autossh
AUTOSSH_PATH=$(which autossh)

cat > "$PLIST_PATH" << EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>${PLIST_LABEL}</string>
    <key>ProgramArguments</key>
    <array>
        <string>${AUTOSSH_PATH}</string>
        <string>-M</string>
        <string>0</string>
        <string>-N</string>
        <string>-R</string>
        <string>${TUNNEL_PORT}:localhost:22</string>
        <string>-i</string>
        <string>${TUNNEL_KEY}</string>
        <string>-o</string>
        <string>ServerAliveInterval=30</string>
        <string>-o</string>
        <string>ServerAliveCountMax=3</string>
        <string>-o</string>
        <string>ExitOnForwardFailure=yes</string>
        <string>-o</string>
        <string>StrictHostKeyChecking=accept-new</string>
        <string>${AWS_USER}@${AWS_HOST}</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>StandardOutPath</key>
    <string>/tmp/reverse-tunnel-device${DEVICE_NUM}.log</string>
    <key>StandardErrorPath</key>
    <string>/tmp/reverse-tunnel-device${DEVICE_NUM}.err</string>
    <key>EnvironmentVariables</key>
    <dict>
        <key>AUTOSSH_GATETIME</key>
        <string>0</string>
    </dict>
</dict>
</plist>
EOF

echo "Created launchd plist at $PLIST_PATH"

# Step 6: Load and start the service
echo ""
echo "Step 5: Starting tunnel service..."
launchctl load "$PLIST_PATH"
sleep 3

# Step 7: Verify
echo ""
echo "Step 6: Verifying tunnel..."
if ssh -i "$TUNNEL_KEY" -o ConnectTimeout=10 "${AWS_USER}@${AWS_HOST}" "ss -tlnp 2>/dev/null | grep ':${TUNNEL_PORT}' || netstat -tlnp 2>/dev/null | grep ':${TUNNEL_PORT}'" 2>/dev/null; then
    echo ""
    echo "================================================"
    echo "SUCCESS! Reverse tunnel is active."
    echo "AWS port ${TUNNEL_PORT} -> this Mac Mini (Device ${DEVICE_NUM})"
    echo "================================================"
else
    echo ""
    echo "WARNING: Could not verify tunnel on AWS."
    echo "Check logs: cat /tmp/reverse-tunnel-device${DEVICE_NUM}.log"
    echo "Check errors: cat /tmp/reverse-tunnel-device${DEVICE_NUM}.err"
fi

echo ""
echo "Useful commands:"
echo "  Check status:  launchctl list | grep ${PLIST_LABEL}"
echo "  View logs:     cat /tmp/reverse-tunnel-device${DEVICE_NUM}.log"
echo "  View errors:   cat /tmp/reverse-tunnel-device${DEVICE_NUM}.err"
echo "  Stop tunnel:   launchctl unload ${PLIST_PATH}"
echo "  Start tunnel:  launchctl load ${PLIST_PATH}"
echo ""
