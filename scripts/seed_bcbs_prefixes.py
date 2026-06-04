"""Seed canonical BCBS alpha-prefix mappings into bcbs_prefix_mappings.

Loads the curated in-code BCBS_ALPHA_PREFIX_MAP into the table as the canonical
(source='manual', confidence=100) layer that BcbsPrefixResolver reads first.
Observation-learned rows are never clobbered (INSERT ... ON CONFLICT DO NOTHING).

Idempotent — safe to re-run. Run on deploy after migration 218:
    docker exec clearpath-backend python scripts/seed_bcbs_prefixes.py
    # ECS one-off: python /app/scripts/seed_bcbs_prefixes.py

The actual seed logic lives in app.services.smart_payer_service.seed_canonical_prefixes
so the quarterly refresh task can reuse it; this script is a thin CLI wrapper.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.services.smart_payer_service import seed_canonical_prefixes


def main() -> None:
    from app.db.session import SessionLocal

    db = SessionLocal()
    try:
        summary = seed_canonical_prefixes(db)
        db.commit()
        print(
            f"Seeded canonical BCBS prefixes: {summary['inserted']} inserted, "
            f"{summary['total'] - summary['inserted']} already present "
            f"({summary['total']} total)."
        )
    finally:
        db.close()


if __name__ == "__main__":
    main()
