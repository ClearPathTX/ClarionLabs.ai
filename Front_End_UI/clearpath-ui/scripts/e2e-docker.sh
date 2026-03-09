#!/usr/bin/env bash
# Run Playwright E2E tests inside Docker for cross-platform consistency.
#
# Usage:
#   ./scripts/e2e-docker.sh                    # Run all E2E tests
#   ./scripts/e2e-docker.sh update-snapshots   # Regenerate visual baselines
#   ./scripts/e2e-docker.sh visual             # Run only visual regression tests
#   ./scripts/e2e-docker.sh report             # Open last test report

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
IMAGE_NAME="clearpath-playwright"

cd "$PROJECT_DIR"

# Build the Docker image (uses layer cache after first build)
echo "Building Playwright Docker image..."
docker build -f Dockerfile.playwright -t "$IMAGE_NAME" .

# Common docker run args:
#   - Mount e2e/ so snapshots and reports are written back to host
#   - Mount playwright-report/ for HTML reports
DOCKER_RUN="docker run --rm
  -v ${PROJECT_DIR}/e2e:/app/e2e
  -v ${PROJECT_DIR}/playwright-report:/app/playwright-report
  -v ${PROJECT_DIR}/test-results:/app/test-results
  -e CI=true
  ${IMAGE_NAME}"

case "${1:-run}" in
  update-snapshots)
    echo "Regenerating visual regression baselines (Linux)..."
    $DOCKER_RUN npx playwright test e2e/tests/visual/ --update-snapshots
    echo ""
    echo "Done! New baselines written to e2e/tests/visual/visual-regression.spec.ts-snapshots/"
    echo "Old -win32.png baselines can be deleted."
    ;;
  visual)
    echo "Running visual regression tests..."
    $DOCKER_RUN npx playwright test e2e/tests/visual/
    ;;
  report)
    echo "Opening last test report..."
    npx playwright show-report
    ;;
  run|"")
    echo "Running all E2E tests..."
    $DOCKER_RUN npx playwright test
    ;;
  *)
    echo "Unknown command: $1"
    echo "Usage: $0 {run|update-snapshots|visual|report}"
    exit 1
    ;;
esac
