"""
Infrastructure metrics collector for load tests.

Polls GET /internal/metrics at a fixed interval and stores snapshots.
Runs as a single instance (fixed_count=1) alongside the regular load
users — it does not generate load itself, just observes.

On test completion, dumps all snapshots to infra_metrics.json.
"""
import atexit
import json
import time
from pathlib import Path

from locust import HttpUser, constant_pacing, events, task
from loguru import logger

from tests.load.common.config import LoadTestConfig

# Module-level snapshot storage — survives class reloading and is
# accessible from both the Locust task and the shutdown listeners.
_snapshots: list[dict] = []
_dumped = False

REPORTS_DIR = Path(__file__).resolve().parents[1] / "reports"


def _write_snapshots():
    """Write collected snapshots to JSON. Safe to call multiple times."""
    global _dumped
    if _dumped or not _snapshots:
        if not _snapshots:
            print("\n[infra_metrics] No snapshots collected — skipping report.")
        return
    _dumped = True

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    output_path = REPORTS_DIR / "infra_metrics.json"

    with open(output_path, "w") as f:
        json.dump(
            {
                "snapshot_count": len(_snapshots),
                "first_ts": _snapshots[0].get("collected_at"),
                "last_ts": _snapshots[-1].get("collected_at"),
                "snapshots": _snapshots,
            },
            f,
            indent=2,
        )

    print(f"\n[infra_metrics] Wrote {len(_snapshots)} snapshots to {output_path}")


class InfraMetricsCollector(HttpUser):
    """Collects infrastructure metrics during load test runs."""

    # Exactly one collector instance regardless of --users
    fixed_count = 1
    # Poll every 15 seconds
    wait_time = constant_pacing(15)
    # Excluded from weight-based user distribution
    weight = 0

    def _auth_headers(self) -> dict:
        api_key = LoadTestConfig.API_KEY
        if api_key:
            return {"Authorization": f"Bearer {api_key}"}
        return {}

    @task
    def collect_metrics(self):
        with self.client.get(
            "/internal/metrics",
            headers=self._auth_headers(),
            name="[infra] GET /internal/metrics",
            catch_response=True,
        ) as response:
            if response.status_code == 404:
                # Endpoint not enabled — treat as success, skip recording
                response.success()
                return
            if response.status_code == 200:
                try:
                    data = response.json()
                    data["collected_at"] = time.time()
                    _snapshots.append(data)
                    response.success()
                except Exception as e:
                    logger.warning(f"Failed to parse metrics JSON: {e}")
                    response.failure(f"Failed to parse metrics JSON: {e}")
            else:
                response.failure(f"Unexpected status {response.status_code}")


@events.quitting.add_listener
def _dump_metrics(environment, **kwargs):
    _write_snapshots()


# Fallback: atexit fires even when Locust's quitting event is skipped.
atexit.register(_write_snapshots)
