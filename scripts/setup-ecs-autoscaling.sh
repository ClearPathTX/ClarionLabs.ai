#!/bin/bash
# Setup ECS Application Auto Scaling for ClarionLabs.ai services
# Run once after initial ECS service creation. Idempotent — safe to re-run.
#
# Prerequisites (do these manually before running this script):
#   1. Upgrade RDS to db.r6g.large (causes downtime)
#   2. Add DB_POOL_SIZE=5 and DB_MAX_OVERFLOW=10 to backend + celery task defs
#   3. Update celery task def to 1024 CPU / 2048 MB
#   4. Redeploy both services with updated task defs
#
# Usage:
#   ./scripts/setup-ecs-autoscaling.sh
#   ./scripts/setup-ecs-autoscaling.sh --profile MyProfile
#   ./scripts/setup-ecs-autoscaling.sh --backend-max 5 --celery-max 5

set -euo pipefail

REGION="us-east-2"
CLUSTER="clearpath-prod"
BACKEND_SERVICE="clearpath-backend"
CELERY_SERVICE="clearpath-celery"
BACKEND_MIN=1
BACKEND_MAX=3
CELERY_MIN=1
CELERY_MAX=3
TARGET_CPU=70

# Parse arguments
PROFILE=""
while [[ $# -gt 0 ]]; do
  case $1 in
    --profile)      PROFILE="$2"; shift 2 ;;
    --backend-min)  BACKEND_MIN="$2"; shift 2 ;;
    --backend-max)  BACKEND_MAX="$2"; shift 2 ;;
    --celery-min)   CELERY_MIN="$2"; shift 2 ;;
    --celery-max)   CELERY_MAX="$2"; shift 2 ;;
    --cpu)          TARGET_CPU="$2"; shift 2 ;;
    *)              echo "Unknown option: $1"; exit 1 ;;
  esac
done

if [ -n "$PROFILE" ]; then
  export AWS_PROFILE="$PROFILE"
fi

BACKEND_RESOURCE="service/${CLUSTER}/${BACKEND_SERVICE}"
CELERY_RESOURCE="service/${CLUSTER}/${CELERY_SERVICE}"

echo "============================================"
echo "  ClarionLabs.ai ECS Auto Scaling Setup"
echo "============================================"
echo ""

# ─── Step 1: ALB Sticky Sessions ───────────────────────────────────────────────
echo "=== Step 1: ALB Sticky Sessions ==="
echo "Finding target group for clearpath backend..."

# Find all target group ARNs attached to the backend service
TG_ARNS=$(aws ecs describe-services \
  --cluster "${CLUSTER}" \
  --services "${BACKEND_SERVICE}" \
  --region "${REGION}" \
  --query "services[0].loadBalancers[].targetGroupArn" \
  --output text 2>/dev/null || true)

if [ -z "$TG_ARNS" ] || [ "$TG_ARNS" = "None" ]; then
  echo "  WARNING: Could not find target groups for ${BACKEND_SERVICE}."
  echo "  Please configure sticky sessions manually in the AWS console."
  echo "  Continuing with auto-scaling setup..."
else
  for TG_ARN in $TG_ARNS; do
    TG_NAME=$(aws elbv2 describe-target-groups \
      --target-group-arns "${TG_ARN}" \
      --region "${REGION}" \
      --query "TargetGroups[0].TargetGroupName" \
      --output text 2>/dev/null || echo "unknown")
    echo "  Configuring: ${TG_NAME} (${TG_ARN})"
    aws elbv2 modify-target-group-attributes \
      --target-group-arn "${TG_ARN}" \
      --attributes \
        Key=stickiness.enabled,Value=true \
        Key=stickiness.type,Value=app_cookie \
        Key=stickiness.app_cookie.cookie_name,Value=CLEARPATH_STICKY \
        Key=stickiness.app_cookie.duration_seconds,Value=86400 \
        Key=deregistration_delay.timeout_seconds,Value=120 \
      --region "${REGION}" > /dev/null
    echo "    Sticky sessions enabled + deregistration delay 120s"
  done
fi

echo ""

# ─── Step 2: Backend Auto-Scaling ──────────────────────────────────────────────
echo "=== Step 2: Backend Auto-Scaling ==="
echo "Service: ${BACKEND_RESOURCE}"
echo "Range: ${BACKEND_MIN} to ${BACKEND_MAX} instances"

echo "  Registering scalable target..."
aws application-autoscaling register-scalable-target \
  --service-namespace ecs \
  --resource-id "${BACKEND_RESOURCE}" \
  --scalable-dimension ecs:service:DesiredCount \
  --min-capacity "${BACKEND_MIN}" \
  --max-capacity "${BACKEND_MAX}" \
  --region "${REGION}"
echo "  Scalable target registered."

echo "  Creating CPU target tracking policy..."
aws application-autoscaling put-scaling-policy \
  --service-namespace ecs \
  --resource-id "${BACKEND_RESOURCE}" \
  --scalable-dimension ecs:service:DesiredCount \
  --policy-name "clearpath-backend-cpu-scaling" \
  --policy-type TargetTrackingScaling \
  --target-tracking-scaling-policy-configuration \
    "TargetValue=${TARGET_CPU}.0,PredefinedMetricSpecification={PredefinedMetricType=ECSServiceAverageCPUUtilization},ScaleOutCooldown=120,ScaleInCooldown=300" \
  --region "${REGION}" > /dev/null
echo "  CPU scaling policy created."

echo ""

# ─── Step 3: Celery Worker Auto-Scaling ────────────────────────────────────────
echo "=== Step 3: Celery Worker Auto-Scaling ==="
echo "Service: ${CELERY_RESOURCE}"
echo "Range: ${CELERY_MIN} to ${CELERY_MAX} instances"

echo "  Registering scalable target..."
aws application-autoscaling register-scalable-target \
  --service-namespace ecs \
  --resource-id "${CELERY_RESOURCE}" \
  --scalable-dimension ecs:service:DesiredCount \
  --min-capacity "${CELERY_MIN}" \
  --max-capacity "${CELERY_MAX}" \
  --region "${REGION}"
echo "  Scalable target registered."

echo "  Creating CPU target tracking policy..."
aws application-autoscaling put-scaling-policy \
  --service-namespace ecs \
  --resource-id "${CELERY_RESOURCE}" \
  --scalable-dimension ecs:service:DesiredCount \
  --policy-name "clearpath-celery-cpu-scaling" \
  --policy-type TargetTrackingScaling \
  --target-tracking-scaling-policy-configuration \
    "TargetValue=${TARGET_CPU}.0,PredefinedMetricSpecification={PredefinedMetricType=ECSServiceAverageCPUUtilization},ScaleOutCooldown=120,ScaleInCooldown=300" \
  --region "${REGION}" > /dev/null
echo "  CPU scaling policy created."

echo ""

# ─── Step 4: Celery Queue-Depth Scaling ──────────────────────────────────────
echo "=== Step 4: Celery Queue-Depth Scaling (CloudWatch custom metric) ==="
echo "  Adding queue-depth target tracking policy..."
echo "  Target: 10 pending tasks per instance"

# Uses custom CloudWatch metric published by queue_depth_tasks.py (every 60s)
# Metric: ClarionLabs/Celery → QueueDepth (Cluster=clearpath-prod, Queue=celery)
aws application-autoscaling put-scaling-policy \
  --service-namespace ecs \
  --resource-id "${CELERY_RESOURCE}" \
  --scalable-dimension ecs:service:DesiredCount \
  --policy-name "clearpath-celery-queue-depth-scaling" \
  --policy-type TargetTrackingScaling \
  --target-tracking-scaling-policy-configuration '{
    "TargetValue": 10.0,
    "CustomizedMetricSpecification": {
      "MetricName": "QueueDepth",
      "Namespace": "ClarionLabs/Celery",
      "Dimensions": [
        {"Name": "Cluster", "Value": "clearpath-prod"},
        {"Name": "Queue", "Value": "celery"}
      ],
      "Statistic": "Average"
    },
    "ScaleOutCooldown": 120,
    "ScaleInCooldown": 300
  }' \
  --region "${REGION}" > /dev/null
echo "  Queue-depth scaling policy created."

echo ""

# ─── Summary ──────────────────────────────────────────────────────────────────
echo "============================================"
echo "  Auto Scaling Setup Complete"
echo "============================================"
echo ""
echo "  Backend (${BACKEND_SERVICE}):"
echo "    Scale out: avg CPU > ${TARGET_CPU}% (cooldown 120s)"
echo "    Scale in:  avg CPU < ${TARGET_CPU}% (cooldown 300s)"
echo "    Range: ${BACKEND_MIN}-${BACKEND_MAX} instances"
echo ""
echo "  Celery (${CELERY_SERVICE}):"
echo "    Policy 1 — CPU: avg CPU > ${TARGET_CPU}% (cooldown 120s/300s)"
echo "    Policy 2 — Queue: > 10 pending tasks/instance (cooldown 120s/300s)"
echo "    Range: ${CELERY_MIN}-${CELERY_MAX} instances"
echo "    (AWS scales to whichever policy demands more instances)"
echo ""
echo "  NOTE: clearpath-celery-beat is NOT scaled (single instance required)"
echo ""
echo "Verify with:"
echo "  aws application-autoscaling describe-scalable-targets --service-namespace ecs --region ${REGION}"
echo "  aws application-autoscaling describe-scaling-policies --service-namespace ecs --region ${REGION}"
