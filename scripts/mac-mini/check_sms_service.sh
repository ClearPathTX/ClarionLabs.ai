#!/usr/bin/env bash
# Checks whether each Mac Mini has the SMS service paired (via iPhone Text Message Forwarding).
# If "SMS" appears in the service list, the Mac can send green-bubble SMS.
# If only "iMessage" appears, pairing is missing or broken.
#
# Usage:
#   ./check_sms_service.sh <bastion_user@bastion_host>

set -euo pipefail

BASTION="${1:?Usage: $0 <bastion_user@bastion_host>}"
KEY="$HOME/.ssh/mac_mini_fleet"

DEVICES=(
  "2201:johnsmith:IL-312"
  "2202:jimsmith:CA-424"
  "2203:bobsmith:FL-561a"
  "2204:dansmith:NY-917"
  "2205:smith:FL-561b"
)

echo "==> Probing SMS service availability on each Mac Mini"
echo ""
printf "%-12s %-12s %s\n" "DEVICE" "SMS READY" "SERVICES"
printf "%-12s %-12s %s\n" "------" "---------" "--------"

for tuple in "${DEVICES[@]}"; do
  IFS=":" read -r port user label <<< "$tuple"

  services=$(ssh -i "$KEY" \
    -o "ProxyCommand=ssh -W %h:%p $BASTION" \
    -o StrictHostKeyChecking=no \
    -o ConnectTimeout=10 \
    -p "$port" \
    "$user@127.0.0.1" \
    "osascript -e 'tell application \"Messages\" to return name of every service'" 2>&1 \
    || echo "SSH_FAILED")

  if [[ "$services" == *"SMS"* ]]; then
    ready="✅ YES"
  elif [[ "$services" == "SSH_FAILED"* ]]; then
    ready="❌ UNREACHABLE"
  else
    ready="⚠️  NO"
  fi

  printf "%-12s %-12s %s\n" "$label" "$ready" "$services"
done
