Rep Analytics Tracking - Database & Backend Implementation Plan
Goal
Add comprehensive rep activity tracking and analytics to the power dialer system. Track rep logged-in time, per-call attempt history, true "connected" calls (claim = connected), daily stats, and session events. Database + backend only (no UI).

New Database Tables (3 tables + 1 column addition)
Table 1: dialer_call_attempts — Persistent per-call-attempt history
Every call placed by the dialer is recorded permanently. This is the core analytics table.

Column	Type	Notes
id	BigInteger, PK	Auto-increment
rep_id	Integer, NOT NULL	Who placed the call
lead_id	Integer, NOT NULL	Which lead was called
call_sid	String(50), UNIQUE	Twilio call SID
attempt_number	Integer	Which attempt for this lead (1, 2, 3...)
from_number	String(50)	Caller ID (local presence number)
to_number	String(50)	Lead's phone number
outcome	String(30)	dialing, answered, no_answer, voicemail, busy, failed, screening, completed
disposition	String(30), nullable	Post-call: claimed, kept_in_dialer, auto_dnc, null
started_at	DateTime(TZ), NOT NULL	When Twilio call was placed
answered_at	DateTime(TZ), nullable	When AMD detected human
rep_connected_at	DateTime(TZ), nullable	When rep answered transfer
ended_at	DateTime(TZ), nullable	When call ended
duration_seconds	Integer, nullable	Total call duration from Twilio
was_transferred	Boolean, default=False	AMD detected human?
rep_connected	Boolean, default=False	Rep actually answered?
decision_at	DateTime(TZ), nullable	When rep clicked claim/keep
lead_age_hours	Float, nullable	Lead age at time of call
age_group	String(20), nullable	new/recent/older/stale
facility_name	String(255), nullable	Denormalized for reporting
lead_name	String(255), nullable	Denormalized
lead_state	String(10), nullable	Denormalized
ringing_at	DateTime(TZ), nullable	When Twilio reported "ringing"
ring_time_seconds	Integer, nullable	How long lead's phone rang before answer (ringing_at → answered_at)
wait_time_seconds	Integer, nullable	Rep idle time: call placed → rep connected, or full call duration if no connection (started_at → rep_connected_at or ended_at)
talk_time_seconds	Integer, nullable	Actual rep-lead conversation time (rep_connected_at → ended_at)
campaign_name	String(500), nullable	Denormalized
created_at	DateTime, default=utcnow	Record creation
Indexes:

ix_call_attempts_rep_date → (rep_id, started_at) — per-rep daily queries
ix_call_attempts_lead → (lead_id, attempt_number) — per-lead history
ix_call_attempts_call_sid → call_sid (UNIQUE)
ix_call_attempts_started_at → started_at — date range queries
ix_call_attempts_outcome → outcome — filtering
ix_call_attempts_facility_date → (facility_name, started_at) — facility analytics
Table 2: rep_session_events — Login/logout/pause/resume event log
Every session state change is logged. Used to calculate total active time, pause time, session count.

Column	Type	Notes
id	BigInteger, PK	Auto-increment
rep_id	Integer, NOT NULL	Which rep
event_type	String(20), NOT NULL	start, stop, pause, resume
event_at	DateTime(TZ), NOT NULL	When the event occurred
session_db_id	Integer, nullable	FK to rep_dialer_sessions.id
metadata	JSONB, nullable	Extra context (age_group, facilities, etc.)
created_at	DateTime, default=utcnow	Record creation
Indexes:

ix_session_events_rep_date → (rep_id, event_at) — per-rep session history
ix_session_events_type → event_type
ix_session_events_event_at → event_at — date range queries
Table 3: rep_daily_stats — Daily aggregated metrics per rep
One row per rep per day. Updated in real-time as calls complete. Preserves historical data permanently.

Column	Type	Notes
id	BigInteger, PK	Auto-increment
rep_id	Integer, NOT NULL	Which rep
stats_date	Date, NOT NULL	Calendar date (UTC)
total_calls	Integer, default=0	All call attempts... Read more
Now

Add an Emoji, Sticker, or GIF

