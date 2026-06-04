#!/usr/bin/env python3
"""
Refresh per-rep dialer caller-ID numbers in Redis.

Background
----------
The per-state Local Presence numbers live in DialerConfig.area_code_numbers
(app/models/auto_dialer_schemas.py) and are the source of truth for any NEW
dialer session. But each rep's active/last session also has a *persisted copy*
of its DialerConfig in Redis (dialer:session:<rep_id>:config). Those copies
keep the OLD numbers until the rep next starts a fresh session.

After a number swap (DID activation batch 06.03.2026), this script rewrites the
caller-ID fields of every existing per-rep Redis config to the new canonical
values so the change takes effect immediately, without waiting for each rep to
restart. Only the number fields are touched — every other per-rep setting
(rep_phone_number, calls_per_minute, hours, etc.) is preserved.

Fields synced (from the live DialerConfig() default):
  - area_code_numbers   (per-state caller-ID map)
  - default_from_number (used when no area-code/state match)

Safety
------
- Reads the canonical values from DialerConfig() so it can never drift from the
  schema that new sessions use.
- Idempotent: re-running rewrites the same values.
- Dry-run by default; pass --execute to write.

Usage
-----
docker exec clearpath-backend python scripts/refresh_dialer_redis_numbers.py            # dry-run
docker exec clearpath-backend python scripts/refresh_dialer_redis_numbers.py --execute   # apply
"""

import argparse
import json
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from loguru import logger

from app.models.auto_dialer_schemas import DialerConfig
from app.services.dialer_redis_store import get_dialer_store

CONFIG_KEY_SUFFIX = ":config"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Apply the change. Without this flag the script only reports (dry-run).",
    )
    args = parser.parse_args()

    canonical = DialerConfig()
    new_acn = canonical.area_code_numbers
    new_default = canonical.default_from_number
    logger.info(
        f"Canonical: {len(new_acn)} area codes, default_from_number={new_default}"
    )

    store = get_dialer_store()
    client = store.client
    if not client:
        logger.error("No Redis client available — aborting.")
        sys.exit(1)

    # Per-rep config keys: dialer:session:<rep_id>:config
    keys = sorted(
        k.decode() if isinstance(k, (bytes, bytearray)) else k
        for k in client.scan_iter(match="dialer:session:*:config", count=1000)
    )
    logger.info(f"Found {len(keys)} per-rep dialer config(s) in Redis.")

    updated = 0
    unchanged = 0
    for key in keys:
        raw = client.get(key)
        if not raw:
            continue
        try:
            cfg = json.loads(raw)
        except Exception as e:
            logger.warning(f"{key}: not valid JSON ({e}) — skipping")
            continue

        old_acn = cfg.get("area_code_numbers") or {}
        old_default = cfg.get("default_from_number")
        needs = old_acn != new_acn or old_default != new_default

        if not needs:
            unchanged += 1
            continue

        logger.info(
            f"{key}: acn {len(old_acn)}->{len(new_acn)}, "
            f"default {old_default}->{new_default}"
        )

        if not args.execute:
            continue

        cfg["area_code_numbers"] = new_acn
        cfg["default_from_number"] = new_default
        # Preserve the original key's TTL if one is set.
        ttl = client.ttl(key)
        client.set(key, json.dumps(cfg))
        if ttl and ttl > 0:
            client.expire(key, ttl)
        updated += 1

    if not args.execute:
        to_change = len(keys) - unchanged
        logger.info(
            f"DRY-RUN — {to_change} config(s) would be updated, "
            f"{unchanged} already current. Re-run with --execute to apply."
        )
    else:
        logger.info(f"Updated {updated} config(s); {unchanged} already current.")


if __name__ == "__main__":
    main()
