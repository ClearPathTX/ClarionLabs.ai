"""
Synthetic load test for the Phase 1/2 scaling deploy.

Fires realistic read-only dialer dashboard traffic from N concurrent virtual
reps against prod, then reports per-endpoint latency + status-code breakdown.

Safe endpoints only: no Twilio calls, no writes. Exercises the DB pool,
Redis cache layer, rate limiter, and cross-worker WebSocket-free paths.

Run: python scripts/load_test_scaling.py <jwt> [--vus 5] [--duration 600]
"""
from __future__ import annotations

import argparse
import asyncio
import statistics
import sys
import time
from collections import defaultdict

import aiohttp

BASE_URL = "https://api.clarionlabs.ai"

# (method, path, weight, label)
# weight = relative pick probability. Shape mirrors what a rep's browser
# actually sends during a 10-minute session on the dialer page.
ENDPOINTS = [
    ("GET", "/auto-dialer/my/status", 8, "status"),
    ("GET", "/auto-dialer/my/config", 2, "config"),
    ("GET", "/auto-dialer/my/age-group-stats", 3, "age-stats"),
    ("GET", "/auto-dialer/my/salesforce-lead-statuses", 3, "sf-statuses"),
    ("GET", "/power-dialer-leads/?limit=50", 2, "leads"),
    ("GET", "/notifications/stats", 2, "notif-stats"),
    ("GET", "/crm/analytics/overview", 1, "crm-kpis"),
]


def _pick_endpoint(rng_state: list[int]) -> tuple[str, str, str]:
    # Round-robin through a weighted shuffle so we don't rely on `random`
    total = sum(w for _, _, w, _ in ENDPOINTS)
    i = rng_state[0] % total
    rng_state[0] += 1
    acc = 0
    for method, path, w, label in ENDPOINTS:
        acc += w
        if i < acc:
            return method, path, label
    return ENDPOINTS[0][0], ENDPOINTS[0][1], ENDPOINTS[0][3]


async def virtual_user(
    vu_id: int,
    session: aiohttp.ClientSession,
    token: str,
    duration: float,
    req_per_sec: float,
    results: dict,
    start_ts: float,
    stop_event: asyncio.Event,
):
    headers = {"Authorization": f"Bearer {token}", "X-Load-Test": "scaling-2026-04-20"}
    rng = [vu_id * 101]
    interval = 1.0 / req_per_sec
    next_tick = time.monotonic()

    while not stop_event.is_set() and (time.monotonic() - start_ts) < duration:
        method, path, label = _pick_endpoint(rng)
        req_started = time.monotonic()
        status = 0
        err = None
        try:
            async with session.request(
                method, BASE_URL + path, headers=headers, timeout=aiohttp.ClientTimeout(total=15)
            ) as resp:
                status = resp.status
                await resp.read()  # drain body so connection can return to pool
        except asyncio.TimeoutError:
            err = "timeout"
        except aiohttp.ClientError as e:
            err = f"client:{type(e).__name__}"
        except Exception as e:
            err = f"other:{type(e).__name__}"

        latency_ms = (time.monotonic() - req_started) * 1000
        bucket = results[label]
        bucket["count"] += 1
        bucket["latency"].append(latency_ms)
        bucket["status"][status] = bucket["status"].get(status, 0) + 1
        if err:
            bucket["errors"][err] = bucket["errors"].get(err, 0) + 1
        if status >= 500:
            results["_global"]["5xx"] += 1
        if status == 429:
            results["_global"]["429"] += 1

        # pacing
        next_tick += interval
        sleep_for = next_tick - time.monotonic()
        if sleep_for > 0:
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=sleep_for)
            except asyncio.TimeoutError:
                pass
        else:
            # behind schedule — just yield
            await asyncio.sleep(0)


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    sorted_v = sorted(values)
    k = int(round((p / 100) * (len(sorted_v) - 1)))
    return sorted_v[k]


def _format_report(results: dict, elapsed: float) -> str:
    lines = [
        "",
        "=" * 78,
        f"Load test complete — {elapsed:.1f}s elapsed",
        "=" * 78,
        "",
        f"{'endpoint':<14} {'count':>6} {'p50':>7} {'p95':>7} {'p99':>7} {'max':>7}  status-codes",
        "-" * 78,
    ]
    total_count = 0
    total_5xx = 0
    for label, bucket in results.items():
        if label.startswith("_"):
            continue
        lat = bucket["latency"]
        if not lat:
            continue
        total_count += bucket["count"]
        total_5xx += sum(c for s, c in bucket["status"].items() if s >= 500)
        status_str = " ".join(f"{s}:{c}" for s, c in sorted(bucket["status"].items()))
        if bucket["errors"]:
            status_str += " " + " ".join(f"err:{k}={v}" for k, v in bucket["errors"].items())
        lines.append(
            f"{label:<14} {bucket['count']:>6} "
            f"{_percentile(lat, 50):>6.0f}ms {_percentile(lat, 95):>6.0f}ms "
            f"{_percentile(lat, 99):>6.0f}ms {max(lat):>6.0f}ms  {status_str}"
        )
    g = results["_global"]
    lines += [
        "-" * 78,
        f"TOTAL requests: {total_count}   5xx: {g['5xx']}   429: {g['429']}",
        f"Throughput: {total_count / elapsed:.1f} req/s",
        "=" * 78,
    ]
    return "\n".join(lines)


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("token", help="JWT access token")
    parser.add_argument("--vus", type=int, default=5, help="Virtual users (default 5)")
    parser.add_argument("--duration", type=int, default=600, help="Run duration in seconds (default 600)")
    parser.add_argument("--rps-per-vu", type=float, default=2.0, help="Requests/sec per VU (default 2)")
    args = parser.parse_args()

    results: dict = defaultdict(
        lambda: {"count": 0, "latency": [], "status": {}, "errors": {}}
    )
    results["_global"] = {"5xx": 0, "429": 0}

    connector = aiohttp.TCPConnector(limit=200, ttl_dns_cache=300)
    timeout = aiohttp.ClientTimeout(total=30)
    stop_event = asyncio.Event()
    start_ts = time.monotonic()

    print(f"Starting load test: {args.vus} VUs × {args.rps_per_vu} req/s × {args.duration}s")
    print(f"Target: {BASE_URL}")
    print(f"Expected: ~{int(args.vus * args.rps_per_vu * args.duration)} total requests")
    print()

    async with aiohttp.ClientSession(connector=connector, timeout=timeout) as session:
        tasks = [
            asyncio.create_task(
                virtual_user(
                    vu_id, session, args.token, args.duration, args.rps_per_vu,
                    results, start_ts, stop_event,
                )
            )
            for vu_id in range(args.vus)
        ]
        # Progress ticker
        try:
            while True:
                await asyncio.sleep(30)
                elapsed = time.monotonic() - start_ts
                if elapsed >= args.duration:
                    break
                total = sum(
                    b["count"] for k, b in results.items() if not k.startswith("_")
                )
                print(
                    f"  [{elapsed:5.0f}s] {total} reqs, "
                    f"5xx={results['_global']['5xx']} 429={results['_global']['429']}"
                )
        except KeyboardInterrupt:
            print("\nInterrupted — stopping VUs...")
            stop_event.set()

        await asyncio.gather(*tasks, return_exceptions=True)

    elapsed = time.monotonic() - start_ts
    print(_format_report(results, elapsed))
    return 1 if results["_global"]["5xx"] > 0 else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
