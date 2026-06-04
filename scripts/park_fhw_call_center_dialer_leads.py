#!/usr/bin/env python3
"""
Cleanup: Park FHW CALL CENTER leads sitting in the power dialer.

Background
----------
Flagler's "FHW CALL CENTER" Meta lead forms were being auto-synced into the
power dialer (sync_single_form_task -> PowerDialerLead, dialer_status='new')
and dialed by reps. These call-center leads must never be in the dialer.

The forms are now blocked at ingestion via _BLOCKED_FORM_IDS in
app/routes/meta_leads_api.py, so NO NEW leads from them will be created. This
script handles the leads already in the dialer: it moves every currently
*callable* FHW CALL CENTER lead to dialer_status='do_not_call' so reps stop
getting them. 'do_not_call' maps to LeadStatus.BLOCKED and is excluded from
every callable/claim query, so this immediately removes them from the queue.

Scope / safety
--------------
- Targets ONLY the two FHW CALL CENTER form_ids below.
- Only flips leads in a *callable* status. Already-worked statuses
  (contacted, claimed, qualified, do_not_call, invalid, ...) are left as-is so
  call history is preserved.
- Idempotent: re-running only touches leads still in a callable status.
- Reversible: this only changes dialer_status; it does not delete rows.

Usage
-----
# Dry-run (default — shows counts, changes nothing)
docker exec clearpath-backend python scripts/park_fhw_call_center_dialer_leads.py

# Execute
docker exec clearpath-backend python scripts/park_fhw_call_center_dialer_leads.py --execute
"""

import argparse
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from datetime import datetime

from loguru import logger
from sqlalchemy import func

from app.db.session import SessionLocal
from app.models.sqlalchemy_models import PowerDialerLead

# FHW CALL CENTER forms — must match _BLOCKED_FORM_IDS in
# app/routes/meta_leads_api.py.
FHW_CALL_CENTER_FORM_IDS = [
    "1708414197274869",  # "4.22.26 | 11QCL | PQ | W/MP | FHW CALL CENTER"
    "1780203946665096",  # "4.22.26 | 11QCL | PQ | No MP | FHW CALL CENTER"
]

# Statuses from which a lead can still be served/claimed for dialing. Anything
# else is already worked and we leave it untouched. Union of the callable sets
# used across auto_dialer (my.py callable_statuses, claim filters, queue loads).
CALLABLE_STATUSES = ["new", "retry", "retry_scheduled", "scheduled", "pending", "queued"]

PARK_STATUS = "do_not_call"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Apply the change. Without this flag the script only reports (dry-run).",
    )
    args = parser.parse_args()

    db = SessionLocal()
    try:
        base = db.query(PowerDialerLead).filter(
            PowerDialerLead.form_id.in_(FHW_CALL_CENTER_FORM_IDS),
        )

        # Report current status breakdown for these forms.
        breakdown = (
            db.query(PowerDialerLead.dialer_status, func.count(PowerDialerLead.id))
            .filter(PowerDialerLead.form_id.in_(FHW_CALL_CENTER_FORM_IDS))
            .group_by(PowerDialerLead.dialer_status)
            .all()
        )
        total = sum(n for _, n in breakdown)
        logger.info(f"FHW CALL CENTER leads in dialer (total={total}):")
        for status, n in sorted(breakdown, key=lambda x: -x[1]):
            logger.info(f"  {status or '(null)'}: {n}")

        callable_q = base.filter(PowerDialerLead.dialer_status.in_(CALLABLE_STATUSES))
        to_park = callable_q.count()
        logger.info(
            f"Callable leads to park as '{PARK_STATUS}': {to_park} "
            f"(statuses: {', '.join(CALLABLE_STATUSES)})"
        )

        if to_park == 0:
            logger.info("Nothing to do — no callable FHW CALL CENTER leads.")
            return

        if not args.execute:
            logger.info("DRY-RUN — no changes made. Re-run with --execute to apply.")
            return

        updated = callable_q.update(
            {
                PowerDialerLead.dialer_status: PARK_STATUS,
                PowerDialerLead.updated_at: datetime.utcnow(),
            },
            synchronize_session=False,
        )
        db.commit()
        logger.info(f"Parked {updated} FHW CALL CENTER lead(s) as '{PARK_STATUS}'.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
