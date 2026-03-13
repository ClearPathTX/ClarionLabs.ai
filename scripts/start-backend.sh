#!/bin/bash
# Dual-process backend entrypoint for ECS
# Port 8000: API worker (fast endpoints — dashboard, CRM, dialer, webhooks)
# Port 8001: LLM worker (long-running — /llm, /meta-analyst)
#
# Nginx routes by path prefix to isolate LLM calls from fast API traffic.
# If either process dies, the script kills the other and exits non-zero
# so ECS restarts the task.

set -e

echo "[start-backend] Starting API worker on port 8000..."
uvicorn app.main:app --host 0.0.0.0 --port 8000 &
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
