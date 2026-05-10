#!/bin/bash
# Pre-merge / pre-push sanity checks. Mirrors the gates that block in CI
# (.github/workflows/test.yml) so a developer can catch failures locally
# before pushing — especially relevant for direct pushes to main, which
# don't trigger PR-status-check enforcement.
#
# Each check is independent — the script keeps going on failure and prints
# a final pass/fail summary. Exit code is non-zero if any check failed.
#
# Usage:
#   ./scripts/preflight.sh             # all checks
#   ./scripts/preflight.sh alembic     # only the alembic heads check
#   ./scripts/preflight.sh frontend    # only the frontend checks
#
# Coverage:
#   1. alembic heads — duplicate-head + dangling-revision detection
#      (caught the 161 collision in PR #236, would have caught the 166
#      collision that took prod down 2026-05-07).
#   2. npm ci        — frontend lockfile in sync with package.json
#      (caught the canvas drift on the same outage).
#   3. tsc -b        — frontend builds in project-references mode
#      (caught the SaaSConnections / CTMIntegration build errors that
#      shipped via direct push to main).

set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

FILTER="${1:-all}"
PASSED=()
FAILED=()

run_check() {
  local name="$1"; shift
  echo ""
  echo "=== $name ==="
  if "$@"; then
    PASSED+=("$name")
  else
    FAILED+=("$name")
  fi
}

# ── 1. alembic heads ────────────────────────────────────────────────────
if [[ "$FILTER" == "all" || "$FILTER" == "alembic" ]]; then
  run_check "alembic heads" python3 scripts/check_alembic_heads.py
fi

# ── 2. npm ci (lockfile sync) ───────────────────────────────────────────
# `npm install --dry-run` is the cheapest reliable way to detect lockfile
# drift without actually rebuilding node_modules. `npm ci` would also
# work but would blow away the existing install on every preflight.
if [[ "$FILTER" == "all" || "$FILTER" == "frontend" || "$FILTER" == "npm" ]]; then
  run_check "frontend lockfile" bash -c '
    cd Front_End_UI/clearpath-ui
    npm ci --dry-run --silent 2>&1 | grep -E "Missing:|Invalid:|EUSAGE" && exit 1
    exit 0
  '
fi

# ── 3. tsc -b (frontend type/build check) ───────────────────────────────
if [[ "$FILTER" == "all" || "$FILTER" == "frontend" || "$FILTER" == "tsc" ]]; then
  run_check "frontend tsc -b" bash -c '
    cd Front_End_UI/clearpath-ui
    npx tsc -b --noEmit
  '
fi

# ── Summary ─────────────────────────────────────────────────────────────
echo ""
echo "=== Preflight summary ==="
if [[ ${#PASSED[@]} -gt 0 ]]; then
  for c in "${PASSED[@]}"; do echo "  PASS  $c"; done
fi
if [[ ${#FAILED[@]} -gt 0 ]]; then
  for c in "${FAILED[@]}"; do echo "  FAIL  $c"; done
fi
echo ""

if [[ ${#FAILED[@]} -gt 0 ]]; then
  echo "${#FAILED[@]} check(s) failed — fix before pushing"
  exit 1
fi
echo "All ${#PASSED[@]} preflight checks passed"
