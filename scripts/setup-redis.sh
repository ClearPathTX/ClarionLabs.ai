#!/bin/bash
# Upgrade the production clarion-redis replication group:
#   cache.t3.micro (single node, no replica, no failover)
#     →  cache.t4g.medium (primary + 1 replica, Multi-AZ, auto-failover)
#
# Why: dialer state lives entirely in Redis. A node failure today causes
# 60s+ of dropped sessions while we manually replace the node. Multi-AZ
# replication gives sub-second failover and the t4g.medium provides 3.09 GB
# vs the t3.micro's 0.5 GB — enough headroom for app-level response
# caching (SF statuses, /kpis, facility lookups) without eviction thrash.
#
# !!! DIALER IMPACT WARNING !!!
# The modify operation triggers a node replacement; during the window
# (can be several minutes on the initial run), clients may see elevated
# Redis latency or brief disconnects. Schedule during off-hours and
# notify reps 2-5 min in advance.
#
# Idempotent: re-running after a successful upgrade is a no-op.
#
# Usage:
#   AWS_PROFILE=AdministratorAccess-101248947959 ./scripts/setup-redis.sh
#   ./scripts/setup-redis.sh --dry-run
#   ./scripts/setup-redis.sh --node-type cache.r7g.large  # for larger tenants later

set -euo pipefail

REGION="us-east-2"
REPLICATION_GROUP_ID="clarion-redis"
NODE_TYPE="cache.t4g.medium"
PARAM_GROUP="default.redis7"
DRY_RUN=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --profile)   export AWS_PROFILE="$2"; shift 2 ;;
    --node-type) NODE_TYPE="$2"; shift 2 ;;
    --dry-run)   DRY_RUN=1; shift ;;
    *) echo "Unknown option: $1"; exit 1 ;;
  esac
done

echo "=== Redis Upgrade: $REPLICATION_GROUP_ID → $NODE_TYPE, Multi-AZ + replica ==="

CURRENT=$(aws elasticache describe-replication-groups \
  --replication-group-id "$REPLICATION_GROUP_ID" \
  --region "$REGION" \
  --query "ReplicationGroups[0].{nodeType:CacheNodeType,automaticFailover:AutomaticFailover,multiAZ:MultiAZ,members:MemberClusters,status:Status}" \
  --output json)

echo "Current state:"
echo "$CURRENT" | python -m json.tool

STATUS=$(echo "$CURRENT" | python -c "import sys,json; print(json.load(sys.stdin)['status'])")
if [[ "$STATUS" != "available" ]]; then
  echo "! Replication group status is '$STATUS' — aborting. Re-run when status=available."
  exit 1
fi

if [[ $DRY_RUN -eq 1 ]]; then
  echo "[dry-run] would run:"
  echo "  aws elasticache modify-replication-group \\"
  echo "    --replication-group-id $REPLICATION_GROUP_ID \\"
  echo "    --cache-node-type $NODE_TYPE \\"
  echo "    --automatic-failover-enabled \\"
  echo "    --multi-az-enabled \\"
  echo "    --apply-immediately"
  echo
  echo "  # Then after status returns to 'available', add a replica:"
  echo "  aws elasticache increase-replica-count \\"
  echo "    --replication-group-id $REPLICATION_GROUP_ID \\"
  echo "    --new-replica-count 1 \\"
  echo "    --apply-immediately"
  exit 0
fi

echo
echo "Step 1/2: Resize node type + enable Multi-AZ..."
aws elasticache modify-replication-group \
  --replication-group-id "$REPLICATION_GROUP_ID" \
  --cache-node-type "$NODE_TYPE" \
  --automatic-failover-enabled \
  --multi-az-enabled \
  --apply-immediately \
  --region "$REGION" \
  --query "ReplicationGroup.{id:ReplicationGroupId,pendingNodeType:PendingModifiedValues.CacheNodeType,status:Status}" \
  --output json

echo
echo "Waiting for modification to complete (this can take 10-30 min on first run)..."
until [ "$(aws elasticache describe-replication-groups \
  --replication-group-id "$REPLICATION_GROUP_ID" --region "$REGION" \
  --query 'ReplicationGroups[0].Status' --output text)" = "available" ]; do
  sleep 60
  echo "  ...still modifying (status: $(aws elasticache describe-replication-groups \
    --replication-group-id $REPLICATION_GROUP_ID --region $REGION \
    --query 'ReplicationGroups[0].Status' --output text))"
done
echo "✓ Primary resized to $NODE_TYPE with Multi-AZ enabled"

echo
echo "Step 2/2: Add 1 read replica..."
aws elasticache increase-replica-count \
  --replication-group-id "$REPLICATION_GROUP_ID" \
  --new-replica-count 1 \
  --apply-immediately \
  --region "$REGION" \
  --query "ReplicationGroup.{id:ReplicationGroupId,status:Status}" \
  --output json

echo
echo "Done. To verify:"
echo "  aws elasticache describe-replication-groups --replication-group-id $REPLICATION_GROUP_ID --region $REGION"
echo
echo "Next: set explicit maxmemory-policy=allkeys-lru via parameter group"
echo "  aws elasticache create-cache-parameter-group \\"
echo "    --cache-parameter-group-name clarion-redis7-lru \\"
echo "    --cache-parameter-group-family redis7 \\"
echo "    --description 'allkeys-lru for clarion-redis'"
echo "  aws elasticache modify-cache-parameter-group \\"
echo "    --cache-parameter-group-name clarion-redis7-lru \\"
echo "    --parameter-name-values ParameterName=maxmemory-policy,ParameterValue=allkeys-lru"
echo "  aws elasticache modify-replication-group \\"
echo "    --replication-group-id $REPLICATION_GROUP_ID \\"
echo "    --cache-parameter-group-name clarion-redis7-lru \\"
echo "    --apply-immediately"
