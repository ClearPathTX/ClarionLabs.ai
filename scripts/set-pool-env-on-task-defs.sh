#!/bin/bash
# Register new task-definition revisions with DB_POOL_SIZE / DB_MAX_OVERFLOW
# overrides for the Celery services. Backend keeps the code defaults (15/15).
#
# Rationale: FastAPI backend runs 1 uvicorn worker per task (multi-worker
# unlocked in Phase 2). Celery runs prefork with --concurrency=3 or 4, so
# each worker process opens its own pool. We use tighter per-process pools
# on Celery so the total footprint fits within ~700 RDS max_connections.
#
# Budget at max fan-out on RDS r6g.large:
#   Backend   : 12 tasks × 1 worker × (15+15) = 360 max
#   Celery    : 10 tasks × 4 workers × (3+5)  = 320 max
#   CPTS celery: 15 tasks × 4 workers × (2+3) = 300 max
#   Beat/overhead/superuser                    ~50
#   Total peak                                 ~1030 (overflow ~cold)
#
# Usage (idempotent — registers a new task def revision each run):
#   AWS_PROFILE=AdministratorAccess-101248947959 ./scripts/set-pool-env-on-task-defs.sh
#   ./scripts/set-pool-env-on-task-defs.sh --dry-run

set -euo pipefail

REGION="us-east-2"
DRY_RUN=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --profile) export AWS_PROFILE="$2"; shift 2 ;;
    --dry-run) DRY_RUN=1; shift ;;
    *) echo "Unknown option: $1"; exit 1 ;;
  esac
done

TMP=$(mktemp -d)
trap "rm -rf $TMP" EXIT

# $1 = task def family, $2 = pool size, $3 = max overflow
register_with_pool_env() {
  local family="$1"
  local pool_size="$2"
  local overflow="$3"
  local output_file="$TMP/${family}-new.json"

  echo "--- $family  (DB_POOL_SIZE=$pool_size, DB_MAX_OVERFLOW=$overflow) ---"

  aws ecs describe-task-definition \
    --task-definition "$family" \
    --region "$REGION" \
    --query "taskDefinition" \
    --output json > "$TMP/$family-current.json"

  # Strip response-only fields and inject/replace pool env vars
  # Prefer python3 but fall back to python for Git Bash on Windows
  PY_BIN="$(command -v python3 || command -v python)"
  "$PY_BIN" - "$TMP/$family-current.json" "$pool_size" "$overflow" "$output_file" <<'PY'
import json, sys
src, pool_size, overflow, dst = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
with open(src) as f:
    td = json.load(f)

# Drop read-only fields that register-task-definition rejects
for k in ('taskDefinitionArn','revision','status','requiresAttributes',
          'compatibilities','registeredAt','registeredBy','deregisteredAt'):
    td.pop(k, None)

for c in td.get('containerDefinitions', []):
    env = c.setdefault('environment', [])
    new_env = {e['name']: e['value'] for e in env if e.get('name')}
    new_env['DB_POOL_SIZE'] = pool_size
    new_env['DB_MAX_OVERFLOW'] = overflow
    # Make sure SERVICE_NAME + ENVIRONMENT are set for the pool-metrics task
    new_env.setdefault('ENVIRONMENT', 'production')
    new_env.setdefault('SERVICE_NAME', c.get('name', 'unknown'))
    c['environment'] = [{'name': k, 'value': v} for k, v in sorted(new_env.items())]

with open(dst, 'w') as f:
    json.dump(td, f, indent=2)
PY

  if [[ $DRY_RUN -eq 1 ]]; then
    echo "  [dry-run] would register revision from $output_file"
    return
  fi

  # On Git Bash for Windows, AWS CLI doesn't understand /tmp paths —
  # resolve to a Windows-style path when we detect MSYS.
  local file_uri="file://$output_file"
  if [[ -n "${MSYSTEM:-}" ]] && command -v cygpath >/dev/null 2>&1; then
    file_uri="file://$(cygpath -w "$output_file" | tr '\\' '/')"
  fi

  local new_arn
  new_arn=$(aws ecs register-task-definition \
    --region "$REGION" \
    --cli-input-json "$file_uri" \
    --query "taskDefinition.taskDefinitionArn" \
    --output text)
  echo "  ✓ registered $new_arn"
}

register_with_pool_env "clearpath-celery"       "3" "5"
register_with_pool_env "clarion-celery-worker"  "2" "3"

echo
echo "Done. To activate these revisions, update the corresponding ECS services"
echo "with --task-definition pointing at the new ARNs printed above, or redeploy"
echo "via scripts/deploy-ecs.sh."
