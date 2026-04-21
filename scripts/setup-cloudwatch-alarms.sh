#!/bin/bash
# =============================================================================
# ClearPath ECS — CloudWatch Alarms & Dashboard Setup
# =============================================================================
# Creates SNS topic, CloudWatch alarms, and a monitoring dashboard for the
# production ECS deployment.
#
# Prerequisites:
#   - AWS CLI v2 configured with appropriate permissions
#   - jq installed (brew install jq)
#
# Usage:
#   chmod +x scripts/setup-cloudwatch-alarms.sh
#   ./scripts/setup-cloudwatch-alarms.sh
#
# After running:
#   - Check your email and CONFIRM the SNS subscription
#   - View dashboard at: https://us-east-2.console.aws.amazon.com/cloudwatch/home?region=us-east-2#dashboards
# =============================================================================

set -euo pipefail

# ---------------------------------------------------------------------------
# Configuration — update these if needed
# ---------------------------------------------------------------------------
REGION="us-east-2"
CLUSTER="clearpath-prod"
ACCOUNT_ID="101248947959"

# Email for alarm notifications — CHANGE THIS
ALERT_EMAIL="${ALERT_EMAIL:-krod@clearpathsolutions.com}"

# ECS service names
BACKEND_SERVICE="clearpath-backend"
CELERY_SERVICE="clearpath-celery"
CELERY_BEAT_SERVICE="clearpath-celery-beat"
FRONTEND_SERVICE="clearpath-frontend"

# RDS instance identifier
RDS_INSTANCE="clarion-postgres"

# ElastiCache cluster
REDIS_CLUSTER="clearpath-redis"

# Target group ARN suffix (for ALB metrics)
# Format: targetgroup/NAME/HEX
TG_ARN_SUFFIX="targetgroup/clearpath-prod-tg/d9251a33a3293b2a"

# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------
log() { echo -e "\n\033[1;34m▶ $1\033[0m"; }
ok()  { echo "  ✓ $1"; }
warn() { echo -e "  \033[1;33m⚠ $1\033[0m"; }

# ---------------------------------------------------------------------------
# Step 0: Discover ALB ARN suffix (needed for CloudWatch dimensions)
# ---------------------------------------------------------------------------
log "Discovering ALB ARN suffix..."

# The prod ALB is the old one (ClarionLabs-lb-ssl-certificate) that was retargeted
ALB_ARN=$(aws elbv2 describe-load-balancers \
  --names "ClarionLabs-lb-ssl-certificate" \
  --region "$REGION" \
  --query 'LoadBalancers[0].LoadBalancerArn' \
  --output text 2>/dev/null || true)

if [ -z "$ALB_ARN" ] || [ "$ALB_ARN" = "None" ]; then
  warn "Could not find ALB 'ClarionLabs-lb-ssl-certificate'. Trying all ALBs..."
  aws elbv2 describe-load-balancers --region "$REGION" \
    --query 'LoadBalancers[*].[LoadBalancerName,LoadBalancerArn]' --output table
  echo ""
  echo "Set ALB_ARN_SUFFIX manually and re-run, or enter the ARN suffix now."
  echo "Format: app/LOAD-BALANCER-NAME/HEX"
  read -rp "ALB ARN suffix: " ALB_ARN_SUFFIX
else
  # Extract suffix: everything after "loadbalancer/"
  ALB_ARN_SUFFIX=$(echo "$ALB_ARN" | sed 's|.*:loadbalancer/||')
  ok "ALB: $ALB_ARN_SUFFIX"
fi

# ---------------------------------------------------------------------------
# Step 1: Create SNS Topic
# ---------------------------------------------------------------------------
log "Creating SNS topic for alarm notifications..."

TOPIC_ARN=$(aws sns create-topic \
  --name "clearpath-prod-alarms" \
  --region "$REGION" \
  --query 'TopicArn' \
  --output text)

ok "Topic: $TOPIC_ARN"

# Subscribe email (idempotent — won't duplicate)
aws sns subscribe \
  --topic-arn "$TOPIC_ARN" \
  --protocol email \
  --notification-endpoint "$ALERT_EMAIL" \
  --region "$REGION" > /dev/null

ok "Subscribed: $ALERT_EMAIL (check your inbox and CONFIRM the subscription)"

# ---------------------------------------------------------------------------
# Step 2: ALB Alarms
# ---------------------------------------------------------------------------
log "Creating ALB alarms..."

# 2a. ALB 5xx errors — require 2 of 3 periods to avoid transient-burst pages
aws cloudwatch put-metric-alarm \
  --alarm-name "clearpath-alb-5xx-errors" \
  --alarm-description "ALB 5xx > 5 for 2 of 3 periods — sustained, not single bursts" \
  --namespace "AWS/ApplicationELB" \
  --metric-name "HTTPCode_ELB_5XX_Count" \
  --dimensions "Name=LoadBalancer,Value=$ALB_ARN_SUFFIX" \
  --statistic Sum \
  --period 300 \
  --evaluation-periods 3 \
  --datapoints-to-alarm 2 \
  --threshold 5 \
  --comparison-operator GreaterThanThreshold \
  --treat-missing-data notBreaching \
  --alarm-actions "$TOPIC_ARN" \
  --ok-actions "$TOPIC_ARN" \
  --region "$REGION"
ok "clearpath-alb-5xx-errors (>5 for 2-of-3 periods)"

# 2b. Backend 5xx errors — 2 of 3 periods to match ALB alarm hysteresis
aws cloudwatch put-metric-alarm \
  --alarm-name "clearpath-target-5xx-errors" \
  --alarm-description "Backend 5xx > 10 for 2 of 3 periods" \
  --namespace "AWS/ApplicationELB" \
  --metric-name "HTTPCode_Target_5XX_Count" \
  --dimensions "Name=TargetGroup,Value=$TG_ARN_SUFFIX" "Name=LoadBalancer,Value=$ALB_ARN_SUFFIX" \
  --statistic Sum \
  --period 300 \
  --evaluation-periods 3 \
  --datapoints-to-alarm 2 \
  --threshold 10 \
  --comparison-operator GreaterThanThreshold \
  --treat-missing-data notBreaching \
  --alarm-actions "$TOPIC_ARN" \
  --ok-actions "$TOPIC_ARN" \
  --region "$REGION"
ok "clearpath-target-5xx-errors (>10 for 2-of-3 periods)"

# 2c. Unhealthy targets — backend is down or failing health checks
aws cloudwatch put-metric-alarm \
  --alarm-name "clearpath-unhealthy-targets" \
  --alarm-description "One or more backend targets are failing ALB health checks" \
  --namespace "AWS/ApplicationELB" \
  --metric-name "UnHealthyHostCount" \
  --dimensions "Name=TargetGroup,Value=$TG_ARN_SUFFIX" "Name=LoadBalancer,Value=$ALB_ARN_SUFFIX" \
  --statistic Maximum \
  --period 60 \
  --evaluation-periods 3 \
  --threshold 1 \
  --comparison-operator GreaterThanOrEqualToThreshold \
  --treat-missing-data notBreaching \
  --alarm-actions "$TOPIC_ARN" \
  --ok-actions "$TOPIC_ARN" \
  --region "$REGION"
ok "clearpath-unhealthy-targets (>=1 for 3min)"

# 2d. High response time
aws cloudwatch put-metric-alarm \
  --alarm-name "clearpath-high-response-time" \
  --alarm-description "Backend average response time exceeds 5 seconds" \
  --namespace "AWS/ApplicationELB" \
  --metric-name "TargetResponseTime" \
  --dimensions "Name=TargetGroup,Value=$TG_ARN_SUFFIX" "Name=LoadBalancer,Value=$ALB_ARN_SUFFIX" \
  --statistic Average \
  --period 300 \
  --evaluation-periods 2 \
  --threshold 5 \
  --comparison-operator GreaterThanThreshold \
  --treat-missing-data notBreaching \
  --alarm-actions "$TOPIC_ARN" \
  --ok-actions "$TOPIC_ARN" \
  --region "$REGION"
ok "clearpath-high-response-time (>5s avg for 10min)"

# ---------------------------------------------------------------------------
# Step 3: ECS Service Alarms
# ---------------------------------------------------------------------------
log "Creating ECS service alarms..."

# 3a. Backend running task count = 0 (service is DOWN)
aws cloudwatch put-metric-alarm \
  --alarm-name "clearpath-backend-down" \
  --alarm-description "CRITICAL: Backend service has 0 running tasks — application is DOWN" \
  --namespace "AWS/ECS" \
  --metric-name "RunningTaskCount" \
  --dimensions "Name=ClusterName,Value=$CLUSTER" "Name=ServiceName,Value=$BACKEND_SERVICE" \
  --statistic Minimum \
  --period 60 \
  --evaluation-periods 2 \
  --threshold 1 \
  --comparison-operator LessThanThreshold \
  --treat-missing-data breaching \
  --alarm-actions "$TOPIC_ARN" \
  --ok-actions "$TOPIC_ARN" \
  --region "$REGION"
ok "clearpath-backend-down (0 tasks for 2min)"

# 3b. Celery Beat running task count = 0 (scheduled tasks stop)
aws cloudwatch put-metric-alarm \
  --alarm-name "clearpath-celery-beat-down" \
  --alarm-description "CRITICAL: Celery Beat has 0 running tasks — all scheduled tasks have stopped" \
  --namespace "AWS/ECS" \
  --metric-name "RunningTaskCount" \
  --dimensions "Name=ClusterName,Value=$CLUSTER" "Name=ServiceName,Value=$CELERY_BEAT_SERVICE" \
  --statistic Minimum \
  --period 60 \
  --evaluation-periods 3 \
  --threshold 1 \
  --comparison-operator LessThanThreshold \
  --treat-missing-data breaching \
  --alarm-actions "$TOPIC_ARN" \
  --ok-actions "$TOPIC_ARN" \
  --region "$REGION"
ok "clearpath-celery-beat-down (0 tasks for 3min)"

# 3c. Celery workers all down
aws cloudwatch put-metric-alarm \
  --alarm-name "clearpath-celery-workers-down" \
  --alarm-description "All Celery workers are down — async tasks are not being processed" \
  --namespace "AWS/ECS" \
  --metric-name "RunningTaskCount" \
  --dimensions "Name=ClusterName,Value=$CLUSTER" "Name=ServiceName,Value=$CELERY_SERVICE" \
  --statistic Minimum \
  --period 60 \
  --evaluation-periods 3 \
  --threshold 1 \
  --comparison-operator LessThanThreshold \
  --treat-missing-data breaching \
  --alarm-actions "$TOPIC_ARN" \
  --ok-actions "$TOPIC_ARN" \
  --region "$REGION"
ok "clearpath-celery-workers-down (0 tasks for 3min)"

# 3d. Backend CPU > 85%
aws cloudwatch put-metric-alarm \
  --alarm-name "clearpath-backend-high-cpu" \
  --alarm-description "Backend CPU utilization is high — consider scaling or investigating" \
  --namespace "AWS/ECS" \
  --metric-name "CPUUtilization" \
  --dimensions "Name=ClusterName,Value=$CLUSTER" "Name=ServiceName,Value=$BACKEND_SERVICE" \
  --statistic Average \
  --period 300 \
  --evaluation-periods 3 \
  --threshold 85 \
  --comparison-operator GreaterThanThreshold \
  --treat-missing-data notBreaching \
  --alarm-actions "$TOPIC_ARN" \
  --ok-actions "$TOPIC_ARN" \
  --region "$REGION"
ok "clearpath-backend-high-cpu (>85% for 15min)"

# 3e. Backend Memory > 85%
aws cloudwatch put-metric-alarm \
  --alarm-name "clearpath-backend-high-memory" \
  --alarm-description "Backend memory utilization is high — risk of OOM kill" \
  --namespace "AWS/ECS" \
  --metric-name "MemoryUtilization" \
  --dimensions "Name=ClusterName,Value=$CLUSTER" "Name=ServiceName,Value=$BACKEND_SERVICE" \
  --statistic Average \
  --period 300 \
  --evaluation-periods 3 \
  --threshold 85 \
  --comparison-operator GreaterThanThreshold \
  --treat-missing-data notBreaching \
  --alarm-actions "$TOPIC_ARN" \
  --ok-actions "$TOPIC_ARN" \
  --region "$REGION"
ok "clearpath-backend-high-memory (>85% for 15min)"

# 3f. Celery workers CPU > 85%
aws cloudwatch put-metric-alarm \
  --alarm-name "clearpath-celery-high-cpu" \
  --alarm-description "Celery workers CPU is high — auto-scaling may not be keeping up" \
  --namespace "AWS/ECS" \
  --metric-name "CPUUtilization" \
  --dimensions "Name=ClusterName,Value=$CLUSTER" "Name=ServiceName,Value=$CELERY_SERVICE" \
  --statistic Average \
  --period 300 \
  --evaluation-periods 3 \
  --threshold 85 \
  --comparison-operator GreaterThanThreshold \
  --treat-missing-data notBreaching \
  --alarm-actions "$TOPIC_ARN" \
  --ok-actions "$TOPIC_ARN" \
  --region "$REGION"
ok "clearpath-celery-high-cpu (>85% for 15min)"

# ---------------------------------------------------------------------------
# Step 4: RDS Alarms
# ---------------------------------------------------------------------------
log "Creating RDS alarms..."

# 4a. RDS CPU > 80%
aws cloudwatch put-metric-alarm \
  --alarm-name "clearpath-rds-high-cpu" \
  --alarm-description "RDS CPU utilization is high — queries may be slow" \
  --namespace "AWS/RDS" \
  --metric-name "CPUUtilization" \
  --dimensions "Name=DBInstanceIdentifier,Value=$RDS_INSTANCE" \
  --statistic Average \
  --period 300 \
  --evaluation-periods 3 \
  --threshold 80 \
  --comparison-operator GreaterThanThreshold \
  --treat-missing-data notBreaching \
  --alarm-actions "$TOPIC_ARN" \
  --ok-actions "$TOPIC_ARN" \
  --region "$REGION"
ok "clearpath-rds-high-cpu (>80% for 15min)"

# 4b. RDS Freeable Memory < 200 MB (200,000,000 bytes)
# db.t3.medium has 4 GB — alert when below 200 MB
aws cloudwatch put-metric-alarm \
  --alarm-name "clearpath-rds-low-memory" \
  --alarm-description "RDS freeable memory is critically low — risk of OOM and swap thrashing" \
  --namespace "AWS/RDS" \
  --metric-name "FreeableMemory" \
  --dimensions "Name=DBInstanceIdentifier,Value=$RDS_INSTANCE" \
  --statistic Average \
  --period 300 \
  --evaluation-periods 2 \
  --threshold 200000000 \
  --comparison-operator LessThanThreshold \
  --treat-missing-data breaching \
  --alarm-actions "$TOPIC_ARN" \
  --ok-actions "$TOPIC_ARN" \
  --region "$REGION"
ok "clearpath-rds-low-memory (<200MB for 10min)"

# 4c. RDS Database Connections > 500
# db.r6g.large max_connections ≈ 700; 7-day peak was 166 so 500 gives real headroom
aws cloudwatch put-metric-alarm \
  --alarm-name "clearpath-rds-high-connections" \
  --alarm-description "RDS connections > 500 for 2 min (of ~700 capacity on r6g.large)" \
  --namespace "AWS/RDS" \
  --metric-name "DatabaseConnections" \
  --dimensions "Name=DBInstanceIdentifier,Value=$RDS_INSTANCE" \
  --statistic Maximum \
  --period 60 \
  --evaluation-periods 2 \
  --threshold 500 \
  --comparison-operator GreaterThanThreshold \
  --treat-missing-data notBreaching \
  --alarm-actions "$TOPIC_ARN" \
  --ok-actions "$TOPIC_ARN" \
  --region "$REGION"
ok "clearpath-rds-high-connections (>500 for 2min — r6g.large capacity ~700)"

# 4d. RDS Swap Usage > 100 MB (was a problem pre-migration)
aws cloudwatch put-metric-alarm \
  --alarm-name "clearpath-rds-swap-usage" \
  --alarm-description "RDS is swapping — indicates memory pressure, consider upgrading instance" \
  --namespace "AWS/RDS" \
  --metric-name "SwapUsage" \
  --dimensions "Name=DBInstanceIdentifier,Value=$RDS_INSTANCE" \
  --statistic Average \
  --period 300 \
  --evaluation-periods 3 \
  --threshold 104857600 \
  --comparison-operator GreaterThanThreshold \
  --treat-missing-data notBreaching \
  --alarm-actions "$TOPIC_ARN" \
  --ok-actions "$TOPIC_ARN" \
  --region "$REGION"
ok "clearpath-rds-swap-usage (>100MB for 15min)"

# 4e. RDS Free Storage Space < 5 GB
aws cloudwatch put-metric-alarm \
  --alarm-name "clearpath-rds-low-storage" \
  --alarm-description "RDS free storage is running low" \
  --namespace "AWS/RDS" \
  --metric-name "FreeStorageSpace" \
  --dimensions "Name=DBInstanceIdentifier,Value=$RDS_INSTANCE" \
  --statistic Average \
  --period 300 \
  --evaluation-periods 1 \
  --threshold 5368709120 \
  --comparison-operator LessThanThreshold \
  --treat-missing-data breaching \
  --alarm-actions "$TOPIC_ARN" \
  --ok-actions "$TOPIC_ARN" \
  --region "$REGION"
ok "clearpath-rds-low-storage (<5GB)"

# ---------------------------------------------------------------------------
# Step 5: ElastiCache Redis Alarms
# ---------------------------------------------------------------------------
log "Creating ElastiCache Redis alarms..."

# 5a. Redis CPU > 80%
aws cloudwatch put-metric-alarm \
  --alarm-name "clearpath-redis-high-cpu" \
  --alarm-description "Redis CPU is high — may affect Celery task throughput and app caching" \
  --namespace "AWS/ElastiCache" \
  --metric-name "CPUUtilization" \
  --dimensions "Name=CacheClusterId,Value=$REDIS_CLUSTER" \
  --statistic Average \
  --period 300 \
  --evaluation-periods 3 \
  --threshold 80 \
  --comparison-operator GreaterThanThreshold \
  --treat-missing-data notBreaching \
  --alarm-actions "$TOPIC_ARN" \
  --ok-actions "$TOPIC_ARN" \
  --region "$REGION"
ok "clearpath-redis-high-cpu (>80% for 15min)"

# 5b. Redis Memory Usage > 80%
aws cloudwatch put-metric-alarm \
  --alarm-name "clearpath-redis-high-memory" \
  --alarm-description "Redis memory usage is high — risk of eviction or OOM" \
  --namespace "AWS/ElastiCache" \
  --metric-name "DatabaseMemoryUsagePercentage" \
  --dimensions "Name=CacheClusterId,Value=$REDIS_CLUSTER" \
  --statistic Average \
  --period 300 \
  --evaluation-periods 2 \
  --threshold 80 \
  --comparison-operator GreaterThanThreshold \
  --treat-missing-data notBreaching \
  --alarm-actions "$TOPIC_ARN" \
  --ok-actions "$TOPIC_ARN" \
  --region "$REGION"
ok "clearpath-redis-high-memory (>80% for 10min)"

# 5c. Redis Evictions > 0 (data loss — cache is full)
aws cloudwatch put-metric-alarm \
  --alarm-name "clearpath-redis-evictions" \
  --alarm-description "Redis is evicting keys — cache is full, may cause Celery task loss" \
  --namespace "AWS/ElastiCache" \
  --metric-name "Evictions" \
  --dimensions "Name=CacheClusterId,Value=$REDIS_CLUSTER" \
  --statistic Sum \
  --period 300 \
  --evaluation-periods 1 \
  --threshold 0 \
  --comparison-operator GreaterThanThreshold \
  --treat-missing-data notBreaching \
  --alarm-actions "$TOPIC_ARN" \
  --ok-actions "$TOPIC_ARN" \
  --region "$REGION"
ok "clearpath-redis-evictions (any evictions in 5min)"

# ---------------------------------------------------------------------------
# Step 6: Phase 1 Scaling Alarms
# New alarms that power the pre-scaling plan: DB pool saturation, CPTS
# metric health, p95 latency, dialer lease failures, Celery queue depth.
# ---------------------------------------------------------------------------
log "Creating Phase 1 scaling alarms..."

# 6a. DB pool exhaustion — today's outage would have fired this at 30%+
aws cloudwatch put-metric-alarm \
  --alarm-name "clearpath-db-pool-exhaustion" \
  --alarm-description "Backend DB connection pool > 70% exhausted for 5 min" \
  --namespace "ClarionLabs/Infrastructure" \
  --metric-name "DBPoolExhaustionPct" \
  --dimensions "Name=Cluster,Value=$CLUSTER" \
  --statistic Maximum \
  --period 60 \
  --evaluation-periods 5 \
  --threshold 70 \
  --comparison-operator GreaterThanThreshold \
  --treat-missing-data notBreaching \
  --alarm-actions "$TOPIC_ARN" \
  --ok-actions "$TOPIC_ARN" \
  --region "$REGION"
ok "clearpath-db-pool-exhaustion (>70% for 5min)"

# 6b. Pool metric staleness — catch publisher breakage
aws cloudwatch put-metric-alarm \
  --alarm-name "clearpath-db-pool-metric-stale" \
  --alarm-description "DBPoolExhaustionPct missing for 30 min — publisher broken" \
  --namespace "ClarionLabs/Infrastructure" \
  --metric-name "DBPoolExhaustionPct" \
  --dimensions "Name=Cluster,Value=$CLUSTER" \
  --statistic SampleCount \
  --period 300 \
  --evaluation-periods 6 \
  --threshold 1 \
  --comparison-operator LessThanThreshold \
  --treat-missing-data breaching \
  --alarm-actions "$TOPIC_ARN" \
  --ok-actions "$TOPIC_ARN" \
  --region "$REGION"
ok "clearpath-db-pool-metric-stale (no samples for 30min)"

# 6c. RDS CPU pre-emptive warning (complements existing 80% critical)
aws cloudwatch put-metric-alarm \
  --alarm-name "clearpath-rds-cpu-warn" \
  --alarm-description "RDS CPU > 70% for 5 min — pre-emptive warning before 80% critical" \
  --namespace "AWS/RDS" \
  --metric-name "CPUUtilization" \
  --dimensions "Name=DBInstanceIdentifier,Value=$RDS_INSTANCE" \
  --statistic Average \
  --period 60 \
  --evaluation-periods 5 \
  --threshold 70 \
  --comparison-operator GreaterThanThreshold \
  --treat-missing-data notBreaching \
  --alarm-actions "$TOPIC_ARN" \
  --ok-actions "$TOPIC_ARN" \
  --region "$REGION"
ok "clearpath-rds-cpu-warn (>70% for 5min)"

# 6d. ALB p95 latency (complements existing Average alarm which hides spikes)
aws cloudwatch put-metric-alarm \
  --alarm-name "clearpath-alb-p95-latency" \
  --alarm-description "ALB TargetResponseTime p95 > 2s for 5 min" \
  --namespace "AWS/ApplicationELB" \
  --metric-name "TargetResponseTime" \
  --dimensions "Name=TargetGroup,Value=$TG_ARN_SUFFIX" "Name=LoadBalancer,Value=$ALB_ARN_SUFFIX" \
  --extended-statistic "p95" \
  --period 60 \
  --evaluation-periods 5 \
  --threshold 2.0 \
  --comparison-operator GreaterThanThreshold \
  --treat-missing-data notBreaching \
  --alarm-actions "$TOPIC_ARN" \
  --ok-actions "$TOPIC_ARN" \
  --region "$REGION"
ok "clearpath-alb-p95-latency (p95 > 2s for 5min)"

# 6e. CPTS queue depth metric staleness — CURRENTLY BROKEN, 0 for 24h
# Created with --alarm-actions suppressed initially so we don't page on a
# known-broken upstream metric. Re-enable with:
#   aws cloudwatch enable-alarm-actions --alarm-names clearpath-cpts-celery-queue-metric-stale
# after the CPTS team fixes CPTS/CeleryQueue.CeleryQueueDepth emission.
aws cloudwatch put-metric-alarm \
  --alarm-name "clearpath-cpts-celery-queue-metric-stale" \
  --alarm-description "CPTS CeleryQueueDepth metric missing for 30 min — autoscaling signal broken (actions disabled until CPTS fixes emission)" \
  --namespace "CPTS/CeleryQueue" \
  --metric-name "CeleryQueueDepth" \
  --statistic SampleCount \
  --period 300 \
  --evaluation-periods 6 \
  --threshold 1 \
  --comparison-operator LessThanThreshold \
  --treat-missing-data breaching \
  --region "$REGION"
aws cloudwatch disable-alarm-actions \
  --alarm-names "clearpath-cpts-celery-queue-metric-stale" \
  --region "$REGION"
ok "clearpath-cpts-celery-queue-metric-stale (actions DISABLED — re-enable when CPTS emits metric)"

# 6f. Celery queue depth (post-split we'll dimension this by queue name)
aws cloudwatch put-metric-alarm \
  --alarm-name "clearpath-celery-queue-depth" \
  --alarm-description "Celery queue depth > 100 for 5 min" \
  --namespace "ClarionLabs/Celery" \
  --metric-name "CeleryQueueDepth" \
  --statistic Maximum \
  --period 60 \
  --evaluation-periods 5 \
  --threshold 100 \
  --comparison-operator GreaterThanThreshold \
  --treat-missing-data notBreaching \
  --alarm-actions "$TOPIC_ARN" \
  --ok-actions "$TOPIC_ARN" \
  --region "$REGION"
ok "clearpath-celery-queue-depth (>100 for 5min)"

# 6g. Celery task failures
aws cloudwatch put-metric-alarm \
  --alarm-name "clearpath-celery-task-failures" \
  --alarm-description "Celery task failures > 20 in 5 min" \
  --namespace "ClarionLabs/Celery" \
  --metric-name "TaskFailures" \
  --statistic Sum \
  --period 300 \
  --evaluation-periods 1 \
  --threshold 20 \
  --comparison-operator GreaterThanThreshold \
  --treat-missing-data notBreaching \
  --alarm-actions "$TOPIC_ARN" \
  --ok-actions "$TOPIC_ARN" \
  --region "$REGION"
ok "clearpath-celery-task-failures (>20 in 5min)"

# 6h. Dialer session lease failures — canary for scale events + Redis health
aws cloudwatch put-metric-alarm \
  --alarm-name "clearpath-dialer-lease-failures" \
  --alarm-description "Dialer session lease failures > 5/min — scale event or Redis issue" \
  --namespace "ClarionLabs/Dialer" \
  --metric-name "DialerSessionLeaseFailures" \
  --statistic Sum \
  --period 60 \
  --evaluation-periods 2 \
  --threshold 5 \
  --comparison-operator GreaterThanThreshold \
  --treat-missing-data notBreaching \
  --alarm-actions "$TOPIC_ARN" \
  --ok-actions "$TOPIC_ARN" \
  --region "$REGION"
ok "clearpath-dialer-lease-failures (>5 per min for 2min)"

log "Creating CloudWatch dashboard..."

DASHBOARD_BODY=$(cat <<'DASHBOARD_EOF'
{
  "widgets": [
    {
      "type": "text",
      "x": 0, "y": 0, "width": 24, "height": 1,
      "properties": {
        "markdown": "# ClearPath Production — ECS Monitoring Dashboard"
      }
    },
    {
      "type": "text",
      "x": 0, "y": 1, "width": 24, "height": 1,
      "properties": {
        "markdown": "## ALB & Traffic"
      }
    },
    {
      "type": "metric",
      "x": 0, "y": 2, "width": 8, "height": 6,
      "properties": {
        "title": "ALB Request Count",
        "metrics": [
          ["AWS/ApplicationELB", "RequestCount", "LoadBalancer", "ALB_ARN_SUFFIX_PLACEHOLDER", { "stat": "Sum", "period": 60 }]
        ],
        "view": "timeSeries",
        "region": "us-east-2",
        "period": 60
      }
    },
    {
      "type": "metric",
      "x": 8, "y": 2, "width": 8, "height": 6,
      "properties": {
        "title": "ALB Error Rates (5xx)",
        "metrics": [
          ["AWS/ApplicationELB", "HTTPCode_ELB_5XX_Count", "LoadBalancer", "ALB_ARN_SUFFIX_PLACEHOLDER", { "stat": "Sum", "period": 60, "label": "ALB 5xx", "color": "#d62728" }],
          ["AWS/ApplicationELB", "HTTPCode_Target_5XX_Count", "TargetGroup", "TG_ARN_SUFFIX_PLACEHOLDER", "LoadBalancer", "ALB_ARN_SUFFIX_PLACEHOLDER", { "stat": "Sum", "period": 60, "label": "Target 5xx", "color": "#ff7f0e" }]
        ],
        "view": "timeSeries",
        "region": "us-east-2",
        "period": 60
      }
    },
    {
      "type": "metric",
      "x": 16, "y": 2, "width": 8, "height": 6,
      "properties": {
        "title": "Response Time (avg)",
        "metrics": [
          ["AWS/ApplicationELB", "TargetResponseTime", "TargetGroup", "TG_ARN_SUFFIX_PLACEHOLDER", "LoadBalancer", "ALB_ARN_SUFFIX_PLACEHOLDER", { "stat": "Average", "period": 60 }],
          ["...", { "stat": "p99", "period": 60, "label": "p99", "color": "#d62728" }]
        ],
        "view": "timeSeries",
        "region": "us-east-2",
        "period": 60,
        "yAxis": { "left": { "min": 0 } }
      }
    },
    {
      "type": "metric",
      "x": 0, "y": 8, "width": 8, "height": 6,
      "properties": {
        "title": "Healthy / Unhealthy Targets",
        "metrics": [
          ["AWS/ApplicationELB", "HealthyHostCount", "TargetGroup", "TG_ARN_SUFFIX_PLACEHOLDER", "LoadBalancer", "ALB_ARN_SUFFIX_PLACEHOLDER", { "stat": "Average", "period": 60, "color": "#2ca02c" }],
          ["AWS/ApplicationELB", "UnHealthyHostCount", "TargetGroup", "TG_ARN_SUFFIX_PLACEHOLDER", "LoadBalancer", "ALB_ARN_SUFFIX_PLACEHOLDER", { "stat": "Average", "period": 60, "color": "#d62728" }]
        ],
        "view": "timeSeries",
        "region": "us-east-2",
        "period": 60
      }
    },
    {
      "type": "text",
      "x": 0, "y": 14, "width": 24, "height": 1,
      "properties": {
        "markdown": "## ECS Services"
      }
    },
    {
      "type": "metric",
      "x": 0, "y": 15, "width": 12, "height": 6,
      "properties": {
        "title": "ECS CPU Utilization",
        "metrics": [
          ["AWS/ECS", "CPUUtilization", "ClusterName", "clearpath-prod", "ServiceName", "clearpath-backend", { "stat": "Average", "period": 60, "label": "Backend" }],
          ["...", "clearpath-celery", { "stat": "Average", "period": 60, "label": "Celery Workers" }],
          ["...", "clearpath-celery-beat", { "stat": "Average", "period": 60, "label": "Celery Beat" }],
          ["...", "clearpath-frontend", { "stat": "Average", "period": 60, "label": "Frontend" }]
        ],
        "view": "timeSeries",
        "region": "us-east-2",
        "period": 60,
        "yAxis": { "left": { "min": 0, "max": 100 } }
      }
    },
    {
      "type": "metric",
      "x": 12, "y": 15, "width": 12, "height": 6,
      "properties": {
        "title": "ECS Memory Utilization",
        "metrics": [
          ["AWS/ECS", "MemoryUtilization", "ClusterName", "clearpath-prod", "ServiceName", "clearpath-backend", { "stat": "Average", "period": 60, "label": "Backend" }],
          ["...", "clearpath-celery", { "stat": "Average", "period": 60, "label": "Celery Workers" }],
          ["...", "clearpath-celery-beat", { "stat": "Average", "period": 60, "label": "Celery Beat" }],
          ["...", "clearpath-frontend", { "stat": "Average", "period": 60, "label": "Frontend" }]
        ],
        "view": "timeSeries",
        "region": "us-east-2",
        "period": 60,
        "yAxis": { "left": { "min": 0, "max": 100 } }
      }
    },
    {
      "type": "metric",
      "x": 0, "y": 21, "width": 12, "height": 6,
      "properties": {
        "title": "ECS Running Task Count",
        "metrics": [
          ["AWS/ECS", "RunningTaskCount", "ClusterName", "clearpath-prod", "ServiceName", "clearpath-backend", { "stat": "Average", "period": 60, "label": "Backend (expect 1)" }],
          ["...", "clearpath-celery", { "stat": "Average", "period": 60, "label": "Celery Workers (1-4)" }],
          ["...", "clearpath-celery-beat", { "stat": "Average", "period": 60, "label": "Beat (expect 1)" }],
          ["...", "clearpath-frontend", { "stat": "Average", "period": 60, "label": "Frontend (expect 1)" }]
        ],
        "view": "timeSeries",
        "region": "us-east-2",
        "period": 60,
        "yAxis": { "left": { "min": 0 } }
      }
    },
    {
      "type": "text",
      "x": 0, "y": 27, "width": 24, "height": 1,
      "properties": {
        "markdown": "## RDS PostgreSQL"
      }
    },
    {
      "type": "metric",
      "x": 0, "y": 28, "width": 8, "height": 6,
      "properties": {
        "title": "RDS CPU Utilization",
        "metrics": [
          ["AWS/RDS", "CPUUtilization", "DBInstanceIdentifier", "clarion-postgres", { "stat": "Average", "period": 60 }]
        ],
        "view": "timeSeries",
        "region": "us-east-2",
        "period": 60,
        "yAxis": { "left": { "min": 0, "max": 100 } },
        "annotations": {
          "horizontal": [{ "value": 80, "color": "#d62728", "label": "Alarm threshold" }]
        }
      }
    },
    {
      "type": "metric",
      "x": 8, "y": 28, "width": 8, "height": 6,
      "properties": {
        "title": "RDS Freeable Memory (MB)",
        "metrics": [
          ["AWS/RDS", "FreeableMemory", "DBInstanceIdentifier", "clarion-postgres", { "stat": "Average", "period": 60, "label": "Freeable Memory" }]
        ],
        "view": "timeSeries",
        "region": "us-east-2",
        "period": 60,
        "yAxis": { "left": { "min": 0 } },
        "annotations": {
          "horizontal": [{ "value": 200000000, "color": "#d62728", "label": "Alarm (<200MB)" }]
        }
      }
    },
    {
      "type": "metric",
      "x": 16, "y": 28, "width": 8, "height": 6,
      "properties": {
        "title": "RDS Database Connections",
        "metrics": [
          ["AWS/RDS", "DatabaseConnections", "DBInstanceIdentifier", "clarion-postgres", { "stat": "Maximum", "period": 60 }]
        ],
        "view": "timeSeries",
        "region": "us-east-2",
        "period": 60,
        "yAxis": { "left": { "min": 0 } },
        "annotations": {
          "horizontal": [
            { "value": 500, "color": "#ff7f0e", "label": "Alarm threshold" },
            { "value": 700, "color": "#d62728", "label": "max_connections (r6g.large)" }
          ]
        }
      }
    },
    {
      "type": "metric",
      "x": 0, "y": 34, "width": 12, "height": 6,
      "properties": {
        "title": "RDS Swap Usage & Read/Write IOPS",
        "metrics": [
          ["AWS/RDS", "SwapUsage", "DBInstanceIdentifier", "clarion-postgres", { "stat": "Average", "period": 60, "label": "Swap Usage", "yAxis": "left" }],
          ["AWS/RDS", "ReadIOPS", "DBInstanceIdentifier", "clarion-postgres", { "stat": "Average", "period": 60, "label": "Read IOPS", "yAxis": "right" }],
          ["AWS/RDS", "WriteIOPS", "DBInstanceIdentifier", "clarion-postgres", { "stat": "Average", "period": 60, "label": "Write IOPS", "yAxis": "right" }]
        ],
        "view": "timeSeries",
        "region": "us-east-2",
        "period": 60
      }
    },
    {
      "type": "metric",
      "x": 12, "y": 34, "width": 12, "height": 6,
      "properties": {
        "title": "RDS Free Storage Space (GB)",
        "metrics": [
          ["AWS/RDS", "FreeStorageSpace", "DBInstanceIdentifier", "clarion-postgres", { "stat": "Average", "period": 60 }]
        ],
        "view": "timeSeries",
        "region": "us-east-2",
        "period": 60,
        "yAxis": { "left": { "min": 0 } },
        "annotations": {
          "horizontal": [{ "value": 5368709120, "color": "#d62728", "label": "Alarm (<5GB)" }]
        }
      }
    },
    {
      "type": "text",
      "x": 0, "y": 40, "width": 24, "height": 1,
      "properties": {
        "markdown": "## ElastiCache Redis"
      }
    },
    {
      "type": "metric",
      "x": 0, "y": 41, "width": 8, "height": 6,
      "properties": {
        "title": "Redis CPU Utilization",
        "metrics": [
          ["AWS/ElastiCache", "CPUUtilization", "CacheClusterId", "clearpath-redis", { "stat": "Average", "period": 60 }]
        ],
        "view": "timeSeries",
        "region": "us-east-2",
        "period": 60,
        "yAxis": { "left": { "min": 0, "max": 100 } }
      }
    },
    {
      "type": "metric",
      "x": 8, "y": 41, "width": 8, "height": 6,
      "properties": {
        "title": "Redis Memory Usage %",
        "metrics": [
          ["AWS/ElastiCache", "DatabaseMemoryUsagePercentage", "CacheClusterId", "clearpath-redis", { "stat": "Average", "period": 60 }]
        ],
        "view": "timeSeries",
        "region": "us-east-2",
        "period": 60,
        "yAxis": { "left": { "min": 0, "max": 100 } }
      }
    },
    {
      "type": "metric",
      "x": 16, "y": 41, "width": 8, "height": 6,
      "properties": {
        "title": "Redis Connections & Evictions",
        "metrics": [
          ["AWS/ElastiCache", "CurrConnections", "CacheClusterId", "clearpath-redis", { "stat": "Average", "period": 60, "label": "Connections" }],
          ["AWS/ElastiCache", "Evictions", "CacheClusterId", "clearpath-redis", { "stat": "Sum", "period": 60, "label": "Evictions", "color": "#d62728", "yAxis": "right" }]
        ],
        "view": "timeSeries",
        "region": "us-east-2",
        "period": 60
      }
    },
    {
      "type": "text",
      "x": 0, "y": 47, "width": 24, "height": 1,
      "properties": {
        "markdown": "## Scaling Signals (Phase 1)"
      }
    },
    {
      "type": "metric",
      "x": 0, "y": 48, "width": 8, "height": 6,
      "properties": {
        "title": "DB Pool Exhaustion % (by service)",
        "metrics": [
          ["ClarionLabs/Infrastructure", "DBPoolExhaustionPct", "Cluster", "clearpath-prod", { "stat": "Maximum", "period": 60, "label": "All (cluster)" }],
          ["...", "ServiceName", "clearpath-backend", { "stat": "Maximum", "period": 60, "label": "backend" }],
          ["...", "clearpath-celery", { "stat": "Maximum", "period": 60, "label": "celery" }]
        ],
        "view": "timeSeries",
        "region": "us-east-2",
        "period": 60,
        "yAxis": { "left": { "min": 0, "max": 100 } },
        "annotations": {
          "horizontal": [{ "value": 70, "color": "#d62728", "label": "Alarm threshold" }]
        }
      }
    },
    {
      "type": "metric",
      "x": 8, "y": 48, "width": 8, "height": 6,
      "properties": {
        "title": "Celery Queue Depth",
        "metrics": [
          ["ClarionLabs/Celery", "CeleryQueueDepth", { "stat": "Maximum", "period": 60, "label": "ClarionLabs" }],
          ["CPTS/CeleryQueue", "CeleryQueueDepth", { "stat": "Maximum", "period": 60, "label": "CPTS" }]
        ],
        "view": "timeSeries",
        "region": "us-east-2",
        "period": 60,
        "yAxis": { "left": { "min": 0 } },
        "annotations": {
          "horizontal": [{ "value": 100, "color": "#d62728", "label": "Alarm threshold" }]
        }
      }
    },
    {
      "type": "metric",
      "x": 16, "y": 48, "width": 8, "height": 6,
      "properties": {
        "title": "Dialer Session Lease Failures",
        "metrics": [
          ["ClarionLabs/Dialer", "DialerSessionLeaseFailures", { "stat": "Sum", "period": 60 }]
        ],
        "view": "timeSeries",
        "region": "us-east-2",
        "period": 60,
        "yAxis": { "left": { "min": 0 } },
        "annotations": {
          "horizontal": [{ "value": 5, "color": "#d62728", "label": "Alarm (5/min)" }]
        }
      }
    },
    {
      "type": "text",
      "x": 0, "y": 54, "width": 24, "height": 1,
      "properties": {
        "markdown": "## Application Logs (Recent Errors)"
      }
    },
    {
      "type": "log",
      "x": 0, "y": 55, "width": 24, "height": 6,
      "properties": {
        "query": "SOURCE '/ecs/clearpath-backend' | filter @message like /(?i)(error|exception|traceback|critical)/ | fields @timestamp, @message | sort @timestamp desc | limit 50",
        "region": "us-east-2",
        "title": "Backend Errors (last 50)",
        "view": "table"
      }
    },
    {
      "type": "log",
      "x": 0, "y": 61, "width": 24, "height": 6,
      "properties": {
        "query": "SOURCE '/ecs/clearpath-celery' | filter @message like /(?i)(error|exception|traceback|critical|task.*fail)/ | fields @timestamp, @message | sort @timestamp desc | limit 50",
        "region": "us-east-2",
        "title": "Celery Errors (last 50)",
        "view": "table"
      }
    }
  ]
}
DASHBOARD_EOF
)

# Replace placeholders with actual values
DASHBOARD_BODY=$(echo "$DASHBOARD_BODY" | sed "s|ALB_ARN_SUFFIX_PLACEHOLDER|$ALB_ARN_SUFFIX|g")
DASHBOARD_BODY=$(echo "$DASHBOARD_BODY" | sed "s|TG_ARN_SUFFIX_PLACEHOLDER|$TG_ARN_SUFFIX|g")

aws cloudwatch put-dashboard \
  --dashboard-name "ClearPath-Production" \
  --dashboard-body "$DASHBOARD_BODY" \
  --region "$REGION"

ok "Dashboard: ClearPath-Production"

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------
log "Setup complete!"

echo ""
echo "  Alarms created (27 total):"
echo "    ALB:     alb-5xx-errors, target-5xx-errors, unhealthy-targets,"
echo "             high-response-time, alb-p95-latency"
echo "    ECS:     backend-down, celery-beat-down, celery-workers-down,"
echo "             backend-high-cpu, backend-high-memory, celery-high-cpu"
echo "    RDS:     rds-high-cpu, rds-cpu-warn, rds-low-memory,"
echo "             rds-high-connections, rds-swap-usage, rds-low-storage"
echo "    Redis:   redis-high-cpu, redis-high-memory, redis-evictions"
echo "    Scaling: db-pool-exhaustion, db-pool-metric-stale,"
echo "             celery-queue-depth, celery-task-failures,"
echo "             cpts-celery-queue-metric-stale, dialer-lease-failures"
echo ""
echo "  SNS Topic: $TOPIC_ARN"
echo "  Dashboard: https://us-east-2.console.aws.amazon.com/cloudwatch/home?region=us-east-2#dashboards/dashboard/ClearPath-Production"
echo ""
echo -e "  \033[1;33m⚠ IMPORTANT: Check $ALERT_EMAIL and CONFIRM the SNS subscription!\033[0m"
echo -e "  \033[1;33m  Alarms will NOT send notifications until the subscription is confirmed.\033[0m"
echo ""
