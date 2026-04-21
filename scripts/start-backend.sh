#!/bin/bash
# Dual-process backend entrypoint for ECS.
# Port 8000: API worker (fast endpoints — dashboard, CRM, dialer, webhooks)
# Port 8001: LLM worker (long-running — /llm, /meta-analyst)
#
# Nginx routes by path prefix to isolate LLM calls from fast API traffic.
# If either process dies, the script kills the other and exits non-zero
# so ECS restarts the task.
#
# --- Phase 2: multi-worker support ---
# API_WORKERS env var controls uvicorn --workers for app.main. Default 2.
# Setting to 1 gives the original single-worker behaviour and is the
# emergency rollback path. Raising past 2 requires:
#   - Task size ≥ 2 vCPU / 4GB (Phase 3) so workers don't OOM each other
#   - All Phase 2 per-process state migrations shipped and bake-tested
# Never set --workers > 1 without Phase 2 in place — see
# app/routes/admin_ws_api.py + scripts/check_no_module_state.py for why.

set -e

API_WORKERS="${API_WORKERS:-2}"
echo "[start-backend] Starting API worker on port 8000 with ${API_WORKERS} uvicorn worker(s)..."
uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers "${API_WORKERS}" &
API_PID=$!

echo "[start-backend] Starting LLM worker on port 8001..."
uvicorn app.llm_app:app --host 0.0.0.0 --port 8001 &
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
