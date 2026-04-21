#!/usr/bin/env bash
# Deploys send_message.scpt to all 5 Mac Minis via the AWS bastion reverse tunnels.
#
# Requires:
#   - SSH access to the bastion host
#   - ~/.ssh/mac_mini_fleet key with access to each Mac Mini account
#
# Usage:
#   ./deploy_send_script.sh <bastion_user@bastion_host>
#
# Example:
#   ./deploy_send_script.sh ubuntu@bastion.clarionlabs.ai

set -euo pipefail

BASTION="${1:?Usage: $0 <bastion_user@bastion_host>}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOCAL_SCRIPT="$SCRIPT_DIR/send_message.scpt"
KEY="$HOME/.ssh/mac_mini_fleet"

if [[ ! -f "$LOCAL_SCRIPT" ]]; then
  echo "ERROR: $LOCAL_SCRIPT not found"
  exit 1
fi

# Device tuples: tunnel_port : mac_user : label
# Tunnel ports come from the mac_mini_devices table (ssh_port column).
# Adjust these if they change in production.
DEVICES=(
  "2201:johnsmith:IL-312"
  "2202:jimsmith:CA-424"
  "2203:bobsmith:FL-561a"
  "2204:dansmith:NY-917"
  "2205:smith:FL-561b"
)

echo "==> Deploying send_message.scpt through bastion $BASTION"
echo ""

for tuple in "${DEVICES[@]}"; do
  IFS=":" read -r port user label <<< "$tuple"
  remote_path="/Users/$user/Phone farm/send_message.scpt"
  echo "---- $label (tunnel port $port, user $user) ----"

  # Copy through bastion via ProxyJump: local -> bastion -> mac (via tunnel on localhost:<port>)
  scp -i "$KEY" \
    -o "ProxyCommand=ssh -W %h:%p $BASTION" \
    -o StrictHostKeyChecking=no \
    -P "$port" \
    "$LOCAL_SCRIPT" \
    "$user@127.0.0.1:\"$remote_path\"" \
    && echo "    ✅ deployed" \
    || echo "    ❌ failed"

  # Sanity: check service list on the Mac
  ssh -i "$KEY" \
    -o "ProxyCommand=ssh -W %h:%p $BASTION" \
    -o StrictHostKeyChecking=no \
    -p "$port" \
    "$user@127.0.0.1" \
    "osascript -e 'tell application \"Messages\" to return name of every service'" 2>&1 \
    | sed 's/^/    services: /'

  echo ""
done

echo "==> Done. Tail the backend logs while sending a test message to confirm SMS (green) delivery."
