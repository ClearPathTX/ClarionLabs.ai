"""
B.E.N. Eligibility Tasks

Celery tasks for B.E.N. — currently scoped to quarterly BCBS alpha-prefix
maintenance only (read-mostly; never re-runs 270/271 against Stedi).

HISTORY: 2026-05-26 — removed `auto_reverify_census`, `send_coverage_lapse_alerts`,
and `process_batch_eligibility`. Those tasks re-ran 270/271 against Stedi
without explicit rep authorization, which produced support tickets where reps
reported "the BEN tool is changing my work." The auto-reverify beat schedule
had been disabled then re-enabled multiple times via config edits; deleting
the task functions themselves ensures it cannot be turned back on by editing
only a schedule file. If automated re-verification is genuinely needed in the
future, add it back behind an explicit per-org opt-in flag, with rate limits
and rep-attribution. Do NOT just restore from git history.

2026-06-04 — removed `check_expiring_coverage` (weekly coverage-lapse alert) at
the team's request.
"""

from typing import List, Dict, Any
from loguru import logger

from app.workers.celery_app import celery_app
from app.db.session import get_unscoped_session

# Observation-learned rows seen at least this many times are surfaced as
# candidates for human promotion to canonical (source='manual'). Mirrors the
# routing trust floor in smart_payer_service so "trusted for routing" and
# "ready for review" stay aligned.
_PROMOTION_SEEN_MIN = 2


# check_expiring_coverage REMOVED 2026-06-04 — the weekly coverage-lapse alert
# was retired at the team's request ("we do not want to use that anymore at all").
# Task code deleted entirely (mirroring auto_reverify_census / process_batch_
# eligibility above) so it can't be re-enabled by editing only a beat schedule.
# Beat entries (celery_app.py + task_manager.py) and the sync-monitor entry were
# removed in the same change. If coverage-expiry alerting is wanted again, rebuild
# it behind an explicit opt-in with null-safe patient/policy handling — the prior
# version dereferenced check.patient/check.policy without guarding orphaned rows.


def _fetch_external_prefix_sources() -> List[Dict[str, Any]]:
    """Pull BCBS alpha-prefix → home plan rows from public sources.

    Extension point for the quarterly refresh (ClickUp 86e1g2x35). v1 returns an
    empty list: when a real source (provider-manual scrape / GitHub aggregator)
    is wired here, return dicts shaped like
    {"prefix": "XJJ", "home_plan_name": "...", "state": "FL", "source": "<url>"}.
    The refresh task only DIFFS and REPORTS these for human review — it never
    auto-applies them, so a flaky or wrong source can't corrupt routing.
    """
    return []


@celery_app.task(name='app.workers.ben_eligibility_tasks.refresh_bcbs_prefix_mappings')
def refresh_bcbs_prefix_mappings():
    """Quarterly maintenance for the BCBS alpha-prefix table. Read-mostly.

    1. Self-heals the canonical seed (idempotent insert of any in-code prefixes
       missing from the table).
    2. Surfaces observation-learned rows ready for human promotion to canonical.
    3. Diffs external public sources against the table and reports additions /
       conflicts for human review — does NOT auto-apply them.

    Emits a structured report to the log and returns it (for the Celery result
    backend / manual inspection). Never mutates routing data beyond the canonical
    self-heal.

    NOTE (2026-05-29): the live-271 self-heal (smart_payer_service.record_learned_
    mapping) now corrects 'reference' (curated CSV) rows directly when a response
    disagrees, so reference↔271 conflicts resolve automatically and no longer wait
    on this quarterly review. Only the hand-verified seed ('manual'/'seed') is
    immutable. Job 2's promotion candidates therefore include corrected 'learned'
    rows that originated as wrong 'reference' entries.
    """
    from sqlalchemy import text

    logger.info("BCBS prefix refresh: starting quarterly maintenance")
    db = get_unscoped_session()
    try:
        from app.services.smart_payer_service import (
            seed_canonical_prefixes,
            BCBS_ALPHA_PREFIX_MAP,
        )

        # 1. Self-heal canonical seed (idempotent; won't clobber learned rows).
        seed_summary = seed_canonical_prefixes(db)
        db.commit()

        # 2. Promotion candidates: learned/observed rows with enough corroboration
        #    that a human should consider promoting to canonical.
        promo_rows = db.execute(
            text(
                """
                SELECT prefix, home_plan_name, home_plan_state, stedi_payer_id,
                       seen_count, confidence
                FROM bcbs_prefix_mappings
                WHERE source NOT IN ('manual', 'seed')
                  AND seen_count >= :min_seen
                ORDER BY seen_count DESC
                """
            ),
            {"min_seen": _PROMOTION_SEEN_MIN},
        ).fetchall()
        promotion_candidates = [
            {
                "prefix": r[0],
                "home_plan_name": r[1],
                "state": r[2],
                "stedi_payer_id": r[3],
                "seen_count": r[4],
                "confidence": r[5],
            }
            for r in promo_rows
        ]

        # 3. External source diff (report-only; never auto-applied).
        existing_prefixes = {
            row[0]
            for row in db.execute(text("SELECT prefix FROM bcbs_prefix_mappings")).fetchall()
        }
        external_additions = [
            row for row in _fetch_external_prefix_sources()
            if row.get("prefix") and row["prefix"] not in existing_prefixes
        ]

        report = {
            "canonical_seeded_now": seed_summary["inserted"],
            "canonical_total": seed_summary["total"],
            "promotion_candidate_count": len(promotion_candidates),
            "promotion_candidates": promotion_candidates,
            "external_additions_for_review": external_additions,
        }
        logger.info(
            "BCBS prefix refresh complete: "
            f"{seed_summary['inserted']} canonical rows self-healed, "
            f"{len(promotion_candidates)} promotion candidates, "
            f"{len(external_additions)} external additions to review "
            "(NOT auto-applied)."
        )
        if promotion_candidates:
            logger.info(f"BCBS prefix promotion candidates: {promotion_candidates}")
        return report

    except Exception as e:
        logger.error(f"Error in BCBS prefix refresh: {e}")
        try:
            db.rollback()
        except Exception:
            pass
        raise
    finally:
        db.close()
