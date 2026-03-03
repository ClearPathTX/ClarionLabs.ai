"""
Generate a markdown report from infra_metrics.json.

Usage:
    python -m tests.load.reports.generate_infra_report
    python -m tests.load.reports.generate_infra_report --input path/to/infra_metrics.json

Stdlib only — no extra dependencies.
"""
import json
import sys
from pathlib import Path

# Thresholds (mirrored from config to keep this standalone)
DB_POOL_EXHAUSTION_WARNING_PCT = 80
REDIS_HIT_RATE_WARNING_PCT = 90


def _safe_get(snapshot: dict, *keys, default=None):
    """Nested dict access with default."""
    val = snapshot
    for k in keys:
        if isinstance(val, dict):
            val = val.get(k)
        else:
            return default
        if val is None:
            return default
    return val


def _stats(values: list[float]) -> dict:
    """Compute min/avg/max/final for a list of numeric values."""
    if not values:
        return {"min": 0, "avg": 0, "max": 0, "final": 0}
    return {
        "min": round(min(values), 2),
        "avg": round(sum(values) / len(values), 2),
        "max": round(max(values), 2),
        "final": round(values[-1], 2),
    }


def generate_report(input_path: Path, output_path: Path) -> str:
    """Read infra_metrics.json and produce a markdown report."""
    with open(input_path) as f:
        data = json.load(f)

    snapshots = data.get("snapshots", [])
    if not snapshots:
        return "# Infrastructure Metrics Report\n\nNo data collected.\n"

    # --- Collect time-series values ---
    db_checked_out = []
    db_exhaustion = []
    redis_hit_rate = []
    redis_hits = []
    redis_misses = []
    redis_ops = []
    redis_memory = []
    celery_active = []
    celery_reserved = []
    celery_workers = []

    for s in snapshots:
        # DB pool
        co = _safe_get(s, "db_pool", "checked_out")
        if co is not None:
            db_checked_out.append(float(co))
        ep = _safe_get(s, "db_pool", "pool_exhaustion_pct")
        if ep is not None:
            db_exhaustion.append(float(ep))

        # Redis
        hr = _safe_get(s, "redis", "hit_rate_pct")
        if hr is not None:
            redis_hit_rate.append(float(hr))
        h = _safe_get(s, "redis", "keyspace_hits")
        if h is not None:
            redis_hits.append(float(h))
        m = _safe_get(s, "redis", "keyspace_misses")
        if m is not None:
            redis_misses.append(float(m))
        ops = _safe_get(s, "redis", "ops_per_sec")
        if ops is not None:
            redis_ops.append(float(ops))
        mem = _safe_get(s, "redis", "used_memory")
        if mem is not None:
            redis_memory.append(float(mem))

        # Celery
        ca = _safe_get(s, "celery", "total_active")
        if ca is not None:
            celery_active.append(float(ca))
        cr = _safe_get(s, "celery", "total_reserved")
        if cr is not None:
            celery_reserved.append(float(cr))
        wc = _safe_get(s, "celery", "worker_count")
        if wc is not None:
            celery_workers.append(float(wc))

    # --- Compute duration ---
    first_ts = snapshots[0].get("collected_at", snapshots[0].get("timestamp", 0))
    last_ts = snapshots[-1].get("collected_at", snapshots[-1].get("timestamp", 0))
    duration_s = last_ts - first_ts if first_ts and last_ts else 0

    # --- Build report ---
    lines = []
    lines.append("# Infrastructure Metrics Report\n")

    # Summary
    lines.append("## Summary\n")
    lines.append(f"- **Duration:** {duration_s:.0f}s ({duration_s / 60:.1f} min)")
    lines.append(f"- **Samples collected:** {len(snapshots)}")
    lines.append(f"- **Polling interval:** ~15s")

    peak_exhaustion = max(db_exhaustion) if db_exhaustion else 0
    peak_ops = max(redis_ops) if redis_ops else 0
    peak_active = max(celery_active) if celery_active else 0
    lines.append(f"- **Peak DB pool exhaustion:** {peak_exhaustion:.1f}%")
    lines.append(f"- **Peak Redis ops/sec:** {peak_ops:.0f}")
    lines.append(f"- **Peak Celery active tasks:** {peak_active:.0f}")
    lines.append("")

    # DB Pool table
    lines.append("## DB Connection Pool\n")
    co_stats = _stats(db_checked_out)
    ex_stats = _stats(db_exhaustion)
    lines.append("| Metric | Min | Avg | Max | Final |")
    lines.append("|--------|-----|-----|-----|-------|")
    lines.append(f"| Connections checked out | {co_stats['min']} | {co_stats['avg']} | {co_stats['max']} | {co_stats['final']} |")
    lines.append(f"| Pool exhaustion % | {ex_stats['min']} | {ex_stats['avg']} | {ex_stats['max']} | {ex_stats['final']} |")
    lines.append("")

    # Redis table
    lines.append("## Redis Cache\n")
    if redis_hits and redis_misses:
        lines.append("| Metric | Start | End | Delta |")
        lines.append("|--------|-------|-----|-------|")
        lines.append(f"| Keyspace hits | {redis_hits[0]:.0f} | {redis_hits[-1]:.0f} | {redis_hits[-1] - redis_hits[0]:.0f} |")
        lines.append(f"| Keyspace misses | {redis_misses[0]:.0f} | {redis_misses[-1]:.0f} | {redis_misses[-1] - redis_misses[0]:.0f} |")

        hr_stats = _stats(redis_hit_rate)
        ops_stats = _stats(redis_ops)
        mem_stats = _stats(redis_memory)

        lines.append(f"| Hit rate % | {hr_stats['min']} | {hr_stats['avg']} | {hr_stats['max']} |")
        lines.append(f"| Ops/sec | {ops_stats['min']} | {ops_stats['avg']} | {ops_stats['max']} |")

        mem_start_mb = redis_memory[0] / (1024 * 1024) if redis_memory else 0
        mem_end_mb = redis_memory[-1] / (1024 * 1024) if redis_memory else 0
        lines.append(f"| Memory (MB) | {mem_start_mb:.1f} | {mem_end_mb:.1f} | {mem_end_mb - mem_start_mb:+.1f} |")
    else:
        lines.append("_No Redis data collected (endpoint may not have been enabled)._")
    lines.append("")

    # Celery table
    lines.append("## Celery Task Queue\n")
    ca_stats = _stats(celery_active)
    cr_stats = _stats(celery_reserved)
    wc_stats = _stats(celery_workers)
    lines.append("| Metric | Min | Avg | Max |")
    lines.append("|--------|-----|-----|-----|")
    lines.append(f"| Active tasks | {ca_stats['min']} | {ca_stats['avg']} | {ca_stats['max']} |")
    lines.append(f"| Reserved tasks | {cr_stats['min']} | {cr_stats['avg']} | {cr_stats['max']} |")
    lines.append(f"| Worker count | {wc_stats['min']} | {wc_stats['avg']} | {wc_stats['max']} |")
    lines.append("")

    # Alerts
    alerts = []
    if peak_exhaustion > DB_POOL_EXHAUSTION_WARNING_PCT:
        alerts.append(f"- **DB Pool exhaustion** peaked at {peak_exhaustion:.1f}% (threshold: {DB_POOL_EXHAUSTION_WARNING_PCT}%)")

    min_hit_rate = min(redis_hit_rate) if redis_hit_rate else 100
    if min_hit_rate < REDIS_HIT_RATE_WARNING_PCT:
        alerts.append(f"- **Redis hit rate** dropped to {min_hit_rate:.1f}% (threshold: {REDIS_HIT_RATE_WARNING_PCT}%)")

    lines.append("## Alerts\n")
    if alerts:
        for a in alerts:
            lines.append(a)
    else:
        lines.append("No threshold violations detected.")
    lines.append("")

    report = "\n".join(lines)

    with open(output_path, "w") as f:
        f.write(report)

    return report


def main():
    reports_dir = Path(__file__).resolve().parent

    input_path = reports_dir / "infra_metrics.json"
    output_path = reports_dir / "infra_metrics_report.md"

    # Allow --input override
    if "--input" in sys.argv:
        idx = sys.argv.index("--input")
        if idx + 1 < len(sys.argv):
            input_path = Path(sys.argv[idx + 1])

    if not input_path.exists():
        print(f"Error: {input_path} not found. Run a load test first.", file=sys.stderr)
        sys.exit(1)

    report = generate_report(input_path, output_path)
    print(report)
    print(f"\nReport written to {output_path}")


if __name__ == "__main__":
    main()
