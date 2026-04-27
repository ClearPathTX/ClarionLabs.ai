#!/bin/bash
# Dual-process backend entrypoint for ECS.
# Port 8000: API worker (fast endpoints — dashboard, CRM, dialer, webhooks)
# Port 8001: LLM worker (long-running — /llm, /meta-analyst)
#
# Nginx routes by path prefix to isolate LLM calls from fast API traffic.
# If either process dies, the script kills the other and exits non-zero
# so ECS restarts the task.
#
# --- API_WORKERS: pinned to 1 ---
# The dialer requires a single uvicorn worker per task. Three separate
# attempts at multi-worker (Jan 2026, Mar 2026, Apr 2026 Phase 2) have
# all broken the dialer in production — claim modal missing, REP ACTIVE
# card stuck, cross-worker WS delivery unreliable. Root causes were
# never fully isolated before rollback, so "per-process state was
# audited" is not sufficient evidence that multi-worker is safe.
#
# Scale horizontally (more ECS tasks) instead — autoscaling goes 4-12
# tasks and that has been stable for months.
#
# Before attempting multi-worker again: ship a /health/pubsub endpoint,
# convert admin_ws_api to loguru so pub/sub logs are visible, emit
# DialerEventsPublished/Dispatched CloudWatch metrics, then stage-bake
# ≥24h with real rep traffic. Do not simply flip API_WORKERS.

set -e

API_WORKERS="${API_WORKERS:-1}"
LLM_WORKERS="${LLM_WORKERS:-2}"

echo "[start-backend] Starting API worker on port 8000 with ${API_WORKERS} uvicorn worker(s)..."
uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers "${API_WORKERS}" &
API_PID=$!

echo "[start-backend] Starting LLM worker on port 8001 (${LLM_WORKERS} workers)..."
uvicorn app.llm_app:app --host 0.0.0.0 --port 8001 --workers "$LLM_WORKERS" &
LLM_PID=$!

# Forward SIGTERM/SIGINT to both processes (ECS sends SIGTERM on stop)
cleanup() {
    echo "[start-backend] Received signal, shutting down..."
    kill "$API_PID" "$LLM_PID" 2>/dev/null
    wait "$API_PID" "$LLM_PID" 2>/dev/null
    exit 0
}
trap cleanup SIGTERM SIGINT

# Wait for either process to exit — if one dies, kill the other
wait -n "$API_PID" "$LLM_PID"
EXIT_CODE=$?
echo "[start-backend] A worker exited with code $EXIT_CODE, shutting down..."
kill "$API_PID" "$LLM_PID" 2>/dev/null
wait "$API_PID" "$LLM_PID" 2>/dev/null
exit 1
