"""
Canonical set of outcome values written to `dialer_call_attempts.outcome`.

These constants are the single source of truth for which raw outcome strings
count as "answered" vs "transferred" across the analytics, daily-stats, and
recalc pipelines. Any code that aggregates `outcome` should use these
instead of hardcoded tuples.

What counts as a "transfer" in reporting
----------------------------------------
A transfer is a **rep-initiated handoff of a live call** (blind transfer via
`/my/transfer` or warm transfer via `/my/complete-warm-transfer`). Both
paths write `outcome='external_transfer'`. That string is the *only* signal
for the Reports dashboard.

Historical / legacy values NOT counted as transfers:
  - `transferred`, `transferred_not_claimed`: CTM-handoff path used before
    2026-04-15. CTM handoff is not a transfer in the product sense the user
    cares about (rep was never on the call).
  - `transfer_success = True` with outcome != 'external_transfer': this
    flag is set by webhook handlers when Twilio bridged the dialer's lead
    leg to the rep's browser leg (i.e. "the rep got connected to the
    call"). That's an *answer*, not a transfer.

`ANSWERED_OUTCOMES` retains the legacy values so historical "answered"
counts stay continuous.
"""
from sqlalchemy import case

# Rep-initiated transfer (blind or warm). This is the value written by both
# `/my/transfer` → `/webhook/rep-transfer-complete` and
# `/my/complete-warm-transfer`. Reporting code MUST filter on exactly this.
TRANSFER_OUTCOME = 'external_transfer'

# Legacy CTM-handoff values. Kept for ANSWERED_OUTCOMES continuity (these
# rows still represent calls a customer picked up) but NOT counted as
# transfers in reporting.
LEGACY_CTM_OUTCOMES = ('transferred', 'transferred_not_claimed')

# Back-compat alias — old name some callers still import. Includes the
# canonical transfer outcome plus the legacy CTM values so any code that
# still uses this constant for "answered" accounting keeps working.
TRANSFERRED_OUTCOMES = (TRANSFER_OUTCOME,) + LEGACY_CTM_OUTCOMES

# The call was picked up (human or machine — includes all transfers).
ANSWERED_OUTCOMES = TRANSFERRED_OUTCOMES + ('completed', 'answered')


def is_transfer_case(model):
    """
    SQLAlchemy CASE expression that returns 1 when a DialerCallAttempt row
    represents a rep-initiated transfer (blind or warm), 0 otherwise.

    Definition: `outcome = 'external_transfer'`. Legacy CTM-handoff outcomes
    and the `transfer_success` boolean (which marks "dialer bridged lead to
    rep" — i.e. an answer, not a transfer) are intentionally excluded.

    Args:
        model: SQLAlchemy model class (DialerCallAttemptDB or a query alias).
    """
    return case(
        (model.outcome == TRANSFER_OUTCOME, 1),
        else_=0,
    )

# Minimum talk_time (seconds) for a call to count as a real, connected
# conversation. Used in two places:
#   1. Voicemail heuristic — if the rep was bridged but talk_time <
#      MIN_TALK_SECONDS, outcome is written as 'voicemail' (rep heard a
#      voicemail greeting and bailed). See webhooks.py transfer-complete
#      handler and auto_dialer_service.handle_call_status completed branch.
#   2. Connected-calls KPI — only talks of >= MIN_TALK_SECONDS count toward
#      "truly connected" in dialer_analytics_service.
# 12s was chosen to filter out voicemail greetings (reps typically hang up
# within ~10s of hearing the greeting start) while still counting brief
# legitimate calls (e.g. "not interested, bye").
MIN_TALK_SECONDS = 12
