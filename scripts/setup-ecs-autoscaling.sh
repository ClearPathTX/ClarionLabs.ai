#!/bin/bash
# Setup ECS Application Auto Scaling for ClarionLabs.ai services.
# Idempotent — safe to re-run.
#
# Phase 1 scaling plan (see docs/scaling-plan or the plan file).
# Changes from v1:
#   - Backend min 1→4, max 3→12 (horizontal-only scaling in Phase 1)
#   - Celery min 1→3, max 3→10 + queue split support
#   - CPU target 70→60 (trip earlier, absorb bursts)
#   - Cooldowns 120/300 → 60/300 (react faster to spikes)
#   - New: ALB RequestCountPerTarget target tracking (150/min)
#   - New: DBPoolExhaustionPct step-scaling (>70% → +2 tasks)
#   - New: CPTS clarion-celery-worker min 3→5, max 10→15
#   - New: CPTS CPU-85% step scaling (covers bursts the 70% target misses)
#
# Prerequisites (done by earlier Phase 1 steps, listed here for audit):
#   1. RDS Multi-AZ enabled (see `aws rds modify-db-instance --multi-az`)
#   2. DB_POOL_SIZE / DB_MAX_OVERFLOW set on task defs via
#      scripts/set-pool-env-on-task-defs.sh
#   3. Celery task def updated to --concurrency=4 for CPTS
#   4. DBPoolExhaustionPct publishing in prod (ENVIRONMENT=production set)
#
# Usage:
#   AWS_PROFILE=AdministratorAccess-101248947959 ./scripts/setup-ecs-autoscaling.sh
#   ./scripts/setup-ecs-autoscaling.sh --backend-max 20   # override
#   ./scripts/setup-ecs-autoscaling.sh --skip-cpts        # skip CPTS cluster

set -euo pipefail

REGION="us-east-2"
CLUSTER="clearpath-prod"
BACKEND_SERVICE="clearpath-backend"
CELERY_SERVICE="clearpath-celery"

# ClarionLabs cluster bounds
BACKEND_MIN=4
BACKEND_MAX=12
CELERY_MIN=3
CELERY_MAX=10
TARGET_CPU=60

# CPTS (heavy-lifter) cluster bounds
CPTS_CLUSTER="clarion-celery-cluster"
CPTS_SERVICE="clarion-celery-worker"
CPTS_MIN=5
CPTS_MAX=15
CPTS_CPU_TARGET=60     # Primary target tracking
CPTS_CPU_STEP_THRESHOLD=85  # Secondary step-scaling threshold for bursts

SKIP_CPTS=0

# Parse arguments
PROFILE=""
while [[ $# -gt 0 ]]; do
  case $1 in
    --profile)      PROFILE="$2"; shift 2 ;;
    --backend-min)  BACKEND_MIN="$2"; shift 2 ;;
    --backend-max)  BACKEND_MAX="$2"; shift 2 ;;
    --celery-min)   CELERY_MIN="$2"; shift 2 ;;
    --celery-max)   CELERY_MAX="$2"; shift 2 ;;
    --cpts-min)     CPTS_MIN="$2"; shift 2 ;;
    --cpts-max)     CPTS_MAX="$2"; shift 2 ;;
    --cpu)          TARGET_CPU="$2"; shift 2 ;;
    --skip-cpts)    SKIP_CPTS=1; shift ;;
    *)              echo "Unknown option: $1"; exit 1 ;;
  esac
done

if [ -n "$PROFILE" ]; then
  export AWS_PROFILE="$PROFILE"
fi

BACKEND_RESOURCE="service/${CLUSTER}/${BACKEND_SERVICE}"
CELERY_RESOURCE="service/${CLUSTER}/${CELERY_SERVICE}"
CPTS_RESOURCE="service/${CPTS_CLUSTER}/${CPTS_SERVICE}"

echo "============================================"
echo "  ClarionLabs.ai ECS Auto Scaling Setup"
echo "============================================"
echo ""

# ─── Step 1: ALB Sticky Sessions + Dialer-Safe Deregistration ────────────────
echo "=== Step 1: ALB Sticky Sessions + Dialer-Safe Deregistration ==="
echo "Finding target group for clearpath backend..."

TG_ARNS=$(aws ecs describe-services \
  --cluster "${CLUSTER}" \
  --services "${BACKEND_SERVICE}" \
  --region "${REGION}" \
  --query "services[0].loadBalancers[].targetGroupArn" \
  --output text 2>/dev/null || true)

if [ -z "$TG_ARNS" ] || [ "$TG_ARNS" = "None" ]; then
  echo "  WARNING: Could not find target groups for ${BACKEND_SERVICE}."
  echo "  Please configure sticky sessions manually in the AWS console."
else
  for TG_ARN in $TG_ARNS; do
    TG_NAME=$(aws elbv2 describe-target-groups \
      --target-group-arns "${TG_ARN}" \
      --region "${REGION}" \
      --query "TargetGroups[0].TargetGroupName" \
      --output text 2>/dev/null || echo "unknown")
    echo "  Configuring: ${TG_NAME}"
    # Deregistration delay = 300s to cover the 60s dialer lease TTL + SIGTERM
    # handler window. Shorter values risk dropping calls mid-handoff.
    aws elbv2 modify-target-group-attributes \
      --target-group-arn "${TG_ARN}" \
      --attributes \
        Key=stickiness.enabled,Value=true \
        Key=stickiness.type,Value=app_cookie \
        Key=stickiness.app_cookie.cookie_name,Value=CLEARPATH_STICKY \
        Key=stickiness.app_cookie.duration_seconds,Value=86400 \
        Key=deregistration_delay.timeout_seconds,Value=300 \
      --region "${REGION}" > /dev/null
    echo "    Sticky sessions enabled + deregistration delay 300s (dialer-safe)"
  done
fi

echo ""

# ─── Step 2: Backend Auto-Scaling ────────────────────────────────────────────
echo "=== Step 2: Backend Auto-Scaling ==="
echo "Service: ${BACKEND_RESOURCE}"
echo "Range: ${BACKEND_MIN}-${BACKEND_MAX} instances"

aws application-autoscaling register-scalable-target \
  --service-namespace ecs \
  --resource-id "${BACKEND_RESOURCE}" \
  --scalable-dimension ecs:service:DesiredCount \
  --min-capacity "${BACKEND_MIN}" \
  --max-capacity "${BACKEND_MAX}" \
  --region "${REGION}"
echo "  ✓ Scalable target registered (${BACKEND_MIN}-${BACKEND_MAX})"

# Policy 2a: CPU target tracking (60%)
aws application-autoscaling put-scaling-policy \
  --service-namespace ecs \
  --resource-id "${BACKEND_RESOURCE}" \
  --scalable-dimension ecs:service:DesiredCount \
  --policy-name "clearpath-backend-cpu-scaling" \
  --policy-type TargetTrackingScaling \
  --target-tracking-scaling-policy-configuration \
    "TargetValue=${TARGET_CPU}.0,PredefinedMetricSpecification={PredefinedMetricType=ECSServiceAverageCPUUtilization},ScaleOutCooldown=60,ScaleInCooldown=300" \
  --region "${REGION}" > /dev/null
echo "  ✓ CPU target tracking @ ${TARGET_CPU}% (scale-out 60s, scale-in 300s)"

# Policy 2b: ALB RequestCountPerTarget target tracking (150/min)
# Requires resource-label = "app/LB-name/LB-id/targetgroup/TG-name/TG-id"
FIRST_TG=$(echo "$TG_ARNS" | awk '{print $1}')
if [ -n "$FIRST_TG" ] && [ "$FIRST_TG" != "None" ]; then
  # Extract ALB + TG suffixes from the ARN
  TG_RESOURCE_LABEL=$(echo "$FIRST_TG" | sed -E 's|.*:loadbalancer/(app/[^/]+/[^/]+).*|\1|')
  TG_SUFFIX=$(echo "$FIRST_TG" | sed -E 's|.*:(targetgroup/.*)|\1|')
  # The format is: app/LB-name/LB-id/targetgroup/TG-name/TG-id
  ALB_ARN=$(aws elbv2 describe-target-groups \
    --target-group-arns "$FIRST_TG" \
    --region "${REGION}" \
    --query "TargetGroups[0].LoadBalancerArns[0]" \
    --output text 2>/dev/null)
  if [ -n "$ALB_ARN" ] && [ "$ALB_ARN" != "None" ]; then
    ALB_SUFFIX=$(echo "$ALB_ARN" | sed -E 's|.*:loadbalancer/(.*)|\1|')
    RESOURCE_LABEL="${ALB_SUFFIX}/${TG_SUFFIX}"
    aws application-autoscaling put-scaling-policy \
      --service-namespace ecs \
      --resource-id "${BACKEND_RESOURCE}" \
      --scalable-dimension ecs:service:DesiredCount \
      --policy-name "clearpath-backend-alb-requests-scaling" \
      --policy-type TargetTrackingScaling \
      --target-tracking-scaling-policy-configuration "{
        \"TargetValue\": 150.0,
        \"PredefinedMetricSpecification\": {
          \"PredefinedMetricType\": \"ALBRequestCountPerTarget\",
          \"ResourceLabel\": \"${RESOURCE_LABEL}\"
        },
        \"ScaleOutCooldown\": 60,
        \"ScaleInCooldown\": 300
      }" \
      --region "${REGION}" > /dev/null
    echo "  ✓ ALB RequestCountPerTarget target tracking @ 150 req/target/min"
  else
    echo "  ! Skipping ALB request-count policy (ALB ARN lookup failed)"
  fi
fi

# Policy 2c: DBPoolExhaustionPct step scaling (>70% → +2 tasks)
# This is the canary that would have caught today's outage. Step scaling
# reacts faster than target tracking for binary/threshold conditions.
# Requires a CloudWatch alarm + step policy pair.
# First ensure the alarm exists (setup-cloudwatch-alarms.sh creates it):
STEP_POLICY_ARN=$(aws application-autoscaling put-scaling-policy \
  --service-namespace ecs \
  --resource-id "${BACKEND_RESOURCE}" \
  --scalable-dimension ecs:service:DesiredCount \
  --policy-name "clearpath-backend-db-pool-step-scaling" \
  --policy-type StepScaling \
  --step-scaling-policy-configuration '{
    "AdjustmentType": "ChangeInCapacity",
    "Cooldown": 60,
    "MetricAggregationType": "Maximum",
    "StepAdjustments": [
      { "MetricIntervalLowerBound": 0, "MetricIntervalUpperBound": 20, "ScalingAdjustment": 2 },
      { "MetricIntervalLowerBound": 20, "ScalingAdjustment": 4 }
    ]
  }' \
  --region "${REGION}" \
  --query "PolicyARN" --output text)

# Wire the existing DB pool alarm to fire this step policy
aws cloudwatch put-metric-alarm \
  --alarm-name "clearpath-db-pool-exhaustion-scale-out" \
  --alarm-description "Trigger backend scale-out when DB pool > 70%" \
  --namespace "ClarionLabs/Infrastructure" \
  --metric-name "DBPoolExhaustionPct" \
  --dimensions "Name=Cluster,Value=${CLUSTER}" \
  --statistic Maximum \
  --period 60 \
  --evaluation-periods 2 \
  --threshold 70 \
  --comparison-operator GreaterThanThreshold \
  --treat-missing-data notBreaching \
  --alarm-actions "$STEP_POLICY_ARN" \
  --region "${REGION}"
echo "  ✓ DB pool step scaling armed (>70% for 2 min → +2 tasks)"

echo ""

# ─── Step 3: ClarionLabs Celery Worker Auto-Scaling ──────────────────────────
echo "=== Step 3: ClarionLabs Celery Auto-Scaling ==="
echo "Service: ${CELERY_RESOURCE}"
echo "Range: ${CELERY_MIN}-${CELERY_MAX} instances"

aws application-autoscaling register-scalable-target \
  --service-namespace ecs \
  --resource-id "${CELERY_RESOURCE}" \
  --scalable-dimension ecs:service:DesiredCount \
  --min-capacity "${CELERY_MIN}" \
  --max-capacity "${CELERY_MAX}" \
  --region "${REGION}"
echo "  ✓ Scalable target registered (${CELERY_MIN}-${CELERY_MAX})"

aws application-autoscaling put-scaling-policy \
  --service-namespace ecs \
  --resource-id "${CELERY_RESOURCE}" \
  --scalable-dimension ecs:service:DesiredCount \
  --policy-name "clearpath-celery-cpu-scaling" \
  --policy-type TargetTrackingScaling \
  --target-tracking-scaling-policy-configuration \
    "TargetValue=${TARGET_CPU}.0,PredefinedMetricSpecification={PredefinedMetricType=ECSServiceAverageCPUUtilization},ScaleOutCooldown=60,ScaleInCooldown=300" \
  --region "${REGION}" > /dev/null
echo "  ✓ CPU target tracking @ ${TARGET_CPU}%"

# Queue-depth target tracking (metric published by queue_depth_tasks.py)
aws application-autoscaling put-scaling-policy \
  --service-namespace ecs \
  --resource-id "${CELERY_RESOURCE}" \
  --scalable-dimension ecs:service:DesiredCount \
  --policy-name "clearpath-celery-queue-depth-scaling" \
  --policy-type TargetTrackingScaling \
  --target-tracking-scaling-policy-configuration '{
    "TargetValue": 50.0,
    "CustomizedMetricSpecification": {
      "MetricName": "QueueDepth",
      "Namespace": "ClarionLabs/Celery",
      "Dimensions": [
        {"Name": "Cluster", "Value": "clearpath-prod"},
        {"Name": "Queue", "Value": "celery"}
      ],
      "Statistic": "Average"
    },
    "ScaleOutCooldown": 60,
    "ScaleInCooldown": 300
  }' \
  --region "${REGION}" > /dev/null
echo "  ✓ Queue-depth target tracking @ 50 tasks/instance"

echo ""

# ─── Step 4: CPTS clarion-celery-worker Auto-Scaling ─────────────────────────
if [ $SKIP_CPTS -eq 1 ]; then
  echo "=== Step 4: CPTS cluster (SKIPPED via --skip-cpts) ==="
else
  echo "=== Step 4: CPTS Celery Worker Auto-Scaling ==="
  echo "Service: ${CPTS_RESOURCE}"
  echo "Range: ${CPTS_MIN}-${CPTS_MAX} instances"

  # Raise the existing scalable target bounds (was 3/10, now 5/15)
  aws application-autoscaling register-scalable-target \
    --service-namespace ecs \
    --resource-id "${CPTS_RESOURCE}" \
    --scalable-dimension ecs:service:DesiredCount \
    --min-capacity "${CPTS_MIN}" \
    --max-capacity "${CPTS_MAX}" \
    --region "${REGION}"
  echo "  ✓ Scalable target bounds raised (${CPTS_MIN}-${CPTS_MAX})"

  # Policy 4a: primary CPU target tracking at 60%
  aws application-autoscaling put-scaling-policy \
    --service-namespace ecs \
    --resource-id "${CPTS_RESOURCE}" \
    --scalable-dimension ecs:service:DesiredCount \
    --policy-name "clarion-celery-worker-cpu-scaling" \
    --policy-type TargetTrackingScaling \
    --target-tracking-scaling-policy-configuration \
      "TargetValue=${CPTS_CPU_TARGET}.0,PredefinedMetricSpecification={PredefinedMetricType=ECSServiceAverageCPUUtilization},ScaleOutCooldown=60,ScaleInCooldown=300" \
    --region "${REGION}" > /dev/null
  echo "  ✓ CPU target tracking @ ${CPTS_CPU_TARGET}%"

  # Policy 4b: CPU-85% step scaling for bursts (catches spikes that don't
  # sustain long enough to trip target tracking — we've seen 99.9% bursts
  # daily while avg stayed below 70%).
  STEP_POLICY_ARN=$(aws application-autoscaling put-scaling-policy \
    --service-namespace ecs \
    --resource-id "${CPTS_RESOURCE}" \
    --scalable-dimension ecs:service:DesiredCount \
    --policy-name "clarion-celery-worker-cpu-burst-step-scaling" \
    --policy-type StepScaling \
    --step-scaling-policy-configuration '{
      "AdjustmentType": "ChangeInCapacity",
      "Cooldown": 60,
      "MetricAggregationType": "Maximum",
      "StepAdjustments": [
        { "MetricIntervalLowerBound": 0, "ScalingAdjustment": 3 }
      ]
    }' \
    --region "${REGION}" \
    --query "PolicyARN" --output text)

  aws cloudwatch put-metric-alarm \
    --alarm-name "clarion-celery-worker-cpu-burst-scale-out" \
    --alarm-description "Trigger CPTS scale-out on CPU burst > ${CPTS_CPU_STEP_THRESHOLD}%" \
    --namespace "AWS/ECS" \
    --metric-name "CPUUtilization" \
    --dimensions "Name=ClusterName,Value=${CPTS_CLUSTER}" "Name=ServiceName,Value=${CPTS_SERVICE}" \
    --statistic Maximum \
    --period 60 \
    --evaluation-periods 1 \
    --threshold "${CPTS_CPU_STEP_THRESHOLD}" \
    --comparison-operator GreaterThanThreshold \
    --treat-missing-data notBreaching \
    --alarm-actions "$STEP_POLICY_ARN" \
    --region "${REGION}"
  echo "  ✓ CPU-burst step scaling armed (>${CPTS_CPU_STEP_THRESHOLD}% for 1 min → +3 tasks)"

  # Policy 4c: existing queue-depth policy is a no-op today because the
  # CPTS/CeleryQueue.CeleryQueueDepth metric emission is broken (tracked
  # separately in the CPTS repo). Leave it in place so it kicks in once fixed.
  echo "  (Queue-depth policy left unchanged; depends on CPTS repo fixing metric emission)"
fi

echo ""

# ─── Summary ─────────────────────────────────────────────────────────────────
echo "============================================"
echo "  Auto Scaling Setup Complete"
echo "============================================"
echo ""
echo "  Backend (${BACKEND_SERVICE}):"
echo "    CPU target: ${TARGET_CPU}% (60s scale-out, 300s scale-in)"
echo "    ALB reqs:   150 req/target/min"
echo "    DB pool:    step scaling >70% → +2 tasks"
echo "    Range:      ${BACKEND_MIN}-${BACKEND_MAX} instances"
echo ""
echo "  ClarionLabs Celery (${CELERY_SERVICE}):"
echo "    CPU target: ${TARGET_CPU}%"
echo "    Queue:      50 pending tasks/instance"
echo "    Range:      ${CELERY_MIN}-${CELERY_MAX} instances"
echo ""
if [ $SKIP_CPTS -eq 0 ]; then
  echo "  CPTS Celery (${CPTS_SERVICE}):"
  echo "    CPU target: ${CPTS_CPU_TARGET}%"
  echo "    CPU burst:  step scaling >${CPTS_CPU_STEP_THRESHOLD}% → +3 tasks"
  echo "    Range:      ${CPTS_MIN}-${CPTS_MAX} instances"
  echo ""
fi
echo "  NOTE: clearpath-celery-beat is NOT scaled (single instance required)"
echo ""
echo "Verify with:"
echo "  aws application-autoscaling describe-scalable-targets --service-namespace ecs --region ${REGION}"
echo "  aws application-autoscaling describe-scaling-policies --service-namespace ecs --region ${REGION}"
