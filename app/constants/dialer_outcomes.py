"""
Canonical set of outcome values written to `dialer_call_attempts.outcome`.

These constants are the single source of truth for which raw outcome strings
count as "answered" vs "transferred" across the analytics, daily-stats, and
recalc pipelines. Any code that aggregates `outcome` should use these
instead of hardcoded tuples.

Historical note: `transferred` and `transferred_not_claimed` were written
by dialer code prior to 2026-04-15 (commit 9769b29). Post-2026-04-15, new
calls that reach a rep are finalized as `completed`. The legacy values
are still observed in historical rows and must continue to be counted.
"""

# A transfer event happened (dialer handed the call off to a rep).
TRANSFERRED_OUTCOMES = ('transferred', 'external_transfer', 'transferred_not_claimed')

# The call was picked up (human or machine — includes all transfers).
ANSWERED_OUTCOMES = TRANSFERRED_OUTCOMES + ('completed', 'answered')

# Minimum talk_time (seconds) for a call to count as a real, connected
# conversation. Answered-but-below-threshold calls are treated as "dead air".
MIN_TALK_SECONDS = 5
