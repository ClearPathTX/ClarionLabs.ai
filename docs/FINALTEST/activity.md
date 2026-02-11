# Activity App — Complete Test Suite

> **Scope**: Every testable feature across backend (models, services, middleware, API endpoints, Celery tasks) and frontend (UI components, API client, routing, state management).
>
> **Prerequisites for all tests**:
> - Admin user account authenticated with valid JWT
> - Non-admin (regular/rep) user account for permission tests
> - Redis running and accessible
> - PostgreSQL `clearpath_app_db` with `user_activities` and `security_events` tables
> - Celery worker running (for background task tests)
> - At least 2 users in the same organization

---

## 1. DATABASE MODELS

### 1.1 UserActivity Model (`user_activities` table)

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 1.1.1 | Create a basic UserActivity record | Insert a record with required fields: `endpoint="/test"`, `method="GET"`, `organization_id=<org_id>` | Record created with auto-incremented BigInteger `id`, `created_at` auto-populated to current UTC time |
| 1.1.2 | All nullable fields accept NULL | Insert record with only `endpoint` and `method`; leave `user_id`, `status_code`, `response_time_ms`, `ip_address`, `user_agent`, `resource_type`, `resource_id`, `extra_data` as NULL | Record created successfully; all nullable columns store NULL |
| 1.1.3 | user_id foreign key references users table | Insert record with `user_id` pointing to a valid user | Record created; `user` relationship accessible |
| 1.1.4 | user_id cascade delete | Delete the user referenced by a UserActivity record | All UserActivity records for that user are cascade-deleted |
| 1.1.5 | organization_id foreign key references organizations table | Insert record with valid `organization_id` | Record created with org association |
| 1.1.6 | organization_id defaults to placeholder | Insert record without specifying `organization_id` | Defaults to `'00000000-0000-4000-a000-000000000001'` |
| 1.1.7 | endpoint field max length 255 | Insert record with `endpoint` of exactly 255 characters | Record created successfully |
| 1.1.8 | endpoint field exceeds max length | Insert record with `endpoint` of 256+ characters | Database error / truncation (depending on DB strictness) |
| 1.1.9 | method field accepts valid HTTP methods | Insert records with `method` = each of GET, POST, PUT, DELETE, PATCH | All records created successfully |
| 1.1.10 | method field max length 10 | Insert record with `method` = "GETTTTTTTT" (10 chars) | Record created |
| 1.1.11 | ip_address supports IPv6 (max 45 chars) | Insert record with `ip_address="2001:0db8:85a3:0000:0000:8a2e:0370:7334"` | Record created; full IPv6 stored |
| 1.1.12 | user_agent truncated to 500 chars | Insert record with `user_agent` of 600 characters | Stored value truncated to 500 characters (handled by service layer) |
| 1.1.13 | extra_data stores valid JSONB | Insert record with `extra_data={"key": "value", "nested": {"a": 1}}` | JSONB stored and retrievable as Python dict |
| 1.1.14 | resource_type accepts expected values | Insert records with `resource_type` = each of 'conversation', 'campaign', 'lead', 'task', 'website', 'recommendation' | All records created |
| 1.1.15 | to_dict() method returns correct format | Call `to_dict()` on a UserActivity instance | Returns dict with keys: id, user_id, endpoint, method, status_code, response_time_ms, ip_address, resource_type, resource_id, created_at (ISO format string) |
| 1.1.16 | Composite index ix_user_activities_user_created exists | Query database indexes | Index on (user_id, created_at) exists |
| 1.1.17 | Composite index ix_user_activities_endpoint_created exists | Query database indexes | Index on (endpoint, created_at) exists |
| 1.1.18 | Composite index ix_user_activities_resource exists | Query database indexes | Index on (resource_type, resource_id, created_at) exists |
| 1.1.19 | Individual indexes exist | Query database indexes | Indexes exist on: id, organization_id, user_id, endpoint, status_code, created_at |

### 1.2 SecurityEvent Model (`security_events` table)

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 1.2.1 | Create a basic SecurityEvent record | Insert with `event_type="failed_login"`, `severity="low"`, `ip_address="1.2.3.4"` | Record created with auto-incremented BigInteger `id`, `is_resolved` defaults to False, `created_at` auto-populated |
| 1.2.2 | All nullable fields accept NULL | Insert with only required fields; leave `user_id`, `user_agent`, `endpoint`, `description`, `event_metadata`, `resolved_at`, `resolved_by`, `resolution_notes` as NULL | Record created successfully |
| 1.2.3 | user_id SET NULL on delete | Delete the user referenced by a SecurityEvent | SecurityEvent.user_id set to NULL; event record preserved |
| 1.2.4 | resolved_by SET NULL on delete | Delete the admin user who resolved an event | SecurityEvent.resolved_by set to NULL; event record preserved |
| 1.2.5 | organization_id defaults to placeholder | Insert without specifying `organization_id` | Defaults to `'00000000-0000-4000-a000-000000000001'` |
| 1.2.6 | ip_address is required (NOT NULL) | Insert record without `ip_address` | Database NOT NULL constraint violation error |
| 1.2.7 | event_type is required (NOT NULL) | Insert record without `event_type` | Database NOT NULL constraint violation error |
| 1.2.8 | severity is required (NOT NULL) | Insert record without `severity` | Database NOT NULL constraint violation error |
| 1.2.9 | is_resolved defaults to False | Insert record without specifying `is_resolved` | `is_resolved` is False |
| 1.2.10 | Resolution fields update together | Set `is_resolved=True`, `resolved_at=<now>`, `resolved_by=<admin_id>`, `resolution_notes="Fixed"` | All four fields stored correctly |
| 1.2.11 | event_metadata stores valid JSONB | Insert with `event_metadata={"email": "test@test.com", "attempt_count": 3}` | JSONB stored and retrievable |
| 1.2.12 | to_dict() method returns correct format | Call `to_dict()` on a SecurityEvent instance | Returns dict with all 14 keys including `metadata` (mapped from `event_metadata`), dates as ISO strings |
| 1.2.13 | Composite indexes exist | Query database indexes | Indexes exist on: (event_type, created_at), (severity, created_at), (ip_address, created_at) |
| 1.2.14 | Individual indexes exist | Query database indexes | Indexes exist on: id, organization_id, user_id, event_type, severity, ip_address, is_resolved, created_at |
| 1.2.15 | `user` relationship works | Access `event.user` on a SecurityEvent with valid user_id | Returns associated User object |
| 1.2.16 | `resolver` relationship works | Access `event.resolver` on a resolved SecurityEvent | Returns the User who resolved it |

### 1.3 EventSeverity Enum

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 1.3.1 | All severity values exist | Check enum members | LOW="low", MEDIUM="medium", HIGH="high", CRITICAL="critical" |
| 1.3.2 | Enum is string-based | Check `isinstance(EventSeverity.LOW, str)` | True |

### 1.4 SecurityEventType Enum

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 1.4.1 | All event types exist | Check enum members | FAILED_LOGIN, RATE_LIMIT_EXCEEDED, SUSPICIOUS_ACTIVITY, NEW_IP_ADDRESS, BULK_EXPORT, ADMIN_ACTION, UNUSUAL_HOURS, ACCOUNT_LOCKED |
| 1.4.2 | Enum values are lowercase snake_case | Check `.value` on each member | "failed_login", "rate_limit_exceeded", "suspicious_activity", "new_ip_address", "bulk_export", "admin_action", "unusual_hours", "account_locked" |

### 1.5 Factory Methods

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 1.5.1 | create_failed_login — severity LOW for attempts 1-2 | Call `SecurityEvent.create_failed_login(ip_address="1.2.3.4", attempt_count=1)` | `severity="low"`, `event_type="failed_login"`, `endpoint="/auth/login"` |
| 1.5.2 | create_failed_login — severity MEDIUM for attempts 3-4 | Call with `attempt_count=3` | `severity="medium"` |
| 1.5.3 | create_failed_login — severity HIGH for attempts 5+ | Call with `attempt_count=5` | `severity="high"` |
| 1.5.4 | create_failed_login — severity HIGH for attempts 10+ | Call with `attempt_count=10` | `severity="high"` |
| 1.5.5 | create_failed_login — description includes attempt count | Call with `attempt_count=3` | `description` contains "Failed login attempt #3" |
| 1.5.6 | create_failed_login — description includes email if provided | Call with `email="user@test.com"` | `description` contains "for user@test.com" |
| 1.5.7 | create_failed_login — description without email | Call without `email` | `description` is "Failed login attempt #1" (no "for" suffix) |
| 1.5.8 | create_failed_login — metadata stores email and attempt_count | Call with `email="a@b.com"`, `attempt_count=4` | `event_metadata={"email": "a@b.com", "attempt_count": 4}` |
| 1.5.9 | create_failed_login — accepts organization_id | Call with `organization_id="org-123"` | `organization_id` set correctly |
| 1.5.10 | create_rate_limit — correct fields | Call `SecurityEvent.create_rate_limit(ip_address="1.2.3.4", endpoint="/api/test", request_count=150, limit=100)` | `event_type="rate_limit_exceeded"`, `severity="medium"`, `endpoint="/api/test"` |
| 1.5.11 | create_rate_limit — description format | Call with `request_count=150`, `limit=100` | `description="Rate limit exceeded: 150 requests (limit: 100)"` |
| 1.5.12 | create_rate_limit — metadata stores counts | Call with `request_count=150`, `limit=100` | `event_metadata={"request_count": 150, "limit": 100}` |

---

## 2. ACTIVITY SERVICE (Redis + PostgreSQL)

### 2.1 Presence Tracking

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 2.1.1 | update_presence sets Redis key | Call `ActivityService.update_presence(user_id=1, current_page="/home", ip_address="1.2.3.4")` | Redis key `presence:1` created with JSON containing user_id, last_seen (ISO), current_page, ip_address |
| 2.1.2 | update_presence sets 120s TTL | Call `update_presence` then check TTL on `presence:1` | TTL is approximately 120 seconds |
| 2.1.3 | update_presence adds to active_users set | Call `update_presence(user_id=1)` | Redis set `active_users` contains "1" |
| 2.1.4 | update_presence defaults current_page to "unknown" | Call `update_presence(user_id=1, current_page=None)` | JSON field `current_page` = "unknown" |
| 2.1.5 | update_presence defaults ip_address to "unknown" | Call `update_presence(user_id=1, ip_address=None)` | JSON field `ip_address` = "unknown" |
| 2.1.6 | update_presence returns True on success | Call with valid args | Returns True |
| 2.1.7 | update_presence returns False when Redis unavailable | Disconnect Redis, then call | Returns False (no crash) |
| 2.1.8 | get_online_users returns list of online user data | Set presence for users 1, 2, 3; then call `get_online_users()` | Returns list of 3 dicts with user_id, last_seen, current_page, ip_address |
| 2.1.9 | get_online_users cleans up expired entries | Set presence for user 1; wait >120s; call `get_online_users()` | Returns empty list; user 1 removed from `active_users` set |
| 2.1.10 | get_online_users returns empty list when Redis unavailable | Disconnect Redis | Returns `[]` |
| 2.1.11 | get_online_users handles invalid JSON gracefully | Manually set `presence:999` to non-JSON string; call `get_online_users()` | Skips invalid entry; does not crash |
| 2.1.12 | get_online_user_count returns correct count | Set presence for 3 users | Returns 3 (uses `SCARD` on `active_users`) |
| 2.1.13 | get_online_user_count returns 0 when no users online | Ensure no presence keys exist | Returns 0 |
| 2.1.14 | get_online_user_count returns 0 when Redis unavailable | Disconnect Redis | Returns 0 |
| 2.1.15 | is_user_online returns True for online user | Set presence for user 1; call `is_user_online(1)` | Returns True |
| 2.1.16 | is_user_online returns False for offline user | Ensure no `presence:99` key exists; call `is_user_online(99)` | Returns False |
| 2.1.17 | is_user_online returns False when Redis unavailable | Disconnect Redis | Returns False |

### 2.2 Rate Limiting

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 2.2.1 | check_rate_limit allows first request | Call `check_rate_limit("1.2.3.4", "auth_login", limit=20, window_seconds=900)` | Returns `(True, 1)` |
| 2.2.2 | check_rate_limit increments counter | Call 5 times with same identifier/endpoint | 5th call returns `(True, 5)` |
| 2.2.3 | check_rate_limit blocks at limit | Call 21 times with `limit=20` | 21st call returns `(False, 21)` |
| 2.2.4 | check_rate_limit sets TTL on first request | Call once; check TTL on `rate_limit:1.2.3.4:auth_login` | TTL is approximately `window_seconds` |
| 2.2.5 | check_rate_limit resets after window expires | Call 20 times; wait for `window_seconds` to expire; call again | Returns `(True, 1)` — counter reset |
| 2.2.6 | check_rate_limit different identifiers are independent | Call 20 times for IP "1.1.1.1"; call once for IP "2.2.2.2" | IP "2.2.2.2" returns `(True, 1)` |
| 2.2.7 | check_rate_limit different endpoints are independent | Call 20 times for endpoint "auth_login"; call once for endpoint "global" | "global" returns `(True, 1)` |
| 2.2.8 | check_rate_limit returns (True, 0) when Redis unavailable | Disconnect Redis | Returns `(True, 0)` — fails open |
| 2.2.9 | get_rate_limit_count returns current count | Increment to 5; call `get_rate_limit_count(identifier, endpoint)` | Returns 5 |
| 2.2.10 | get_rate_limit_count returns 0 for nonexistent key | Call for identifier that has no activity | Returns 0 |

### 2.3 Real-Time Stats

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 2.3.1 | increment_daily_stats increments request counter | Call `increment_daily_stats()` 5 times | Redis key `stats:daily:<today>:requests` = "5" |
| 2.3.2 | increment_daily_stats uses today's date by default | Call without `date_str` | Key contains today's date in YYYY-MM-DD format |
| 2.3.3 | increment_daily_stats accepts custom date | Call with `date_str="2025-01-01"` | Key `stats:daily:2025-01-01:requests` incremented |
| 2.3.4 | increment_daily_stats sets 48h TTL | Call once; check TTL | TTL is approximately 172800 seconds |
| 2.3.5 | track_unique_user adds user to set | Call `track_unique_user(user_id=1)` then `track_unique_user(user_id=2)` | Set `stats:daily:<today>:unique_users` contains "1" and "2" |
| 2.3.6 | track_unique_user deduplicates | Call `track_unique_user(user_id=1)` twice | Set cardinality is 1 |
| 2.3.7 | track_unique_user skips when user_id is None | Call `track_unique_user(user_id=None)` | No error; nothing added to set |
| 2.3.8 | get_daily_stats returns correct counts | Increment 10 requests; track 3 unique users | Returns `{"date": "<today>", "requests": 10, "unique_users": 3}` |
| 2.3.9 | get_daily_stats returns zeros for no data | Call for a date with no activity | Returns `{"date": "<date>", "requests": 0, "unique_users": 0}` |
| 2.3.10 | get_daily_stats returns defaults when Redis unavailable | Disconnect Redis | Returns `{"requests": 0, "unique_users": 0}` |

### 2.4 Activity Logging (PostgreSQL)

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 2.4.1 | log_activity creates record | Call `ActivityService.log_activity(db, user_id=1, endpoint="/test", method="GET")` | Returns UserActivity object; record exists in DB |
| 2.4.2 | log_activity stores all optional fields | Call with `status_code=200`, `response_time_ms=42`, `ip_address="1.2.3.4"`, `user_agent="Chrome"`, `resource_type="conversation"`, `resource_id="123"`, `extra_data={"key": "val"}` | All fields stored correctly |
| 2.4.3 | log_activity truncates user_agent to 500 chars | Call with 600-char user_agent | Stored user_agent is 500 chars |
| 2.4.4 | log_activity handles None user_agent | Call with `user_agent=None` | Stored as NULL |
| 2.4.5 | log_activity returns None on DB error | Pass invalid `user_id` (e.g., references nonexistent user if FK enforced) | Returns None; DB rolled back |
| 2.4.6 | log_activity allows None user_id | Call with `user_id=None` | Record created with NULL user_id (unauthenticated request) |
| 2.4.7 | batch_log_activities inserts multiple records | Call with list of 5 activity dicts | Returns 5; all 5 records in DB |
| 2.4.8 | batch_log_activities returns 0 for empty list | Call with `activities=[]` | Returns 0 |
| 2.4.9 | batch_log_activities rolls back on error | Include one invalid activity in batch | Returns 0; no records inserted (transactional) |

### 2.5 Analytics Queries

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 2.5.1 | get_user_activity returns recent records | Create 10 activities for user 1 (5 today, 5 from 30 days ago); call `get_user_activity(db, user_id=1, days=7)` | Returns only the 5 recent records, ordered by created_at DESC |
| 2.5.2 | get_user_activity respects limit parameter | Create 100 activities; call with `limit=10` | Returns exactly 10 records |
| 2.5.3 | get_user_activity respects days parameter | Create activities 1, 5, 15, and 60 days ago; call with `days=7` | Returns only 2 records (1 and 5 days old) |
| 2.5.4 | get_daily_active_users returns daily counts | Create activities for 3 users on Day 1, 2 users on Day 2 | Returns `[{"date": "Day1", "count": 3}, {"date": "Day2", "count": 2}]` |
| 2.5.5 | get_daily_active_users counts distinct users per day | Create 10 activities for the same user on one day | Returns count of 1 for that day |
| 2.5.6 | get_daily_active_users excludes NULL user_ids | Create activity with `user_id=None` | Not counted in daily active users |
| 2.5.7 | get_top_endpoints returns most popular endpoints | Create 100 requests to "/api/chat", 50 to "/api/leads", 10 to "/api/test" | Returns them in descending order: /api/chat (100), /api/leads (50), /api/test (10) |
| 2.5.8 | get_top_endpoints includes avg_response_ms | Create activities with varying response_time_ms | `avg_response_ms` is calculated correctly, rounded to 2 decimals |
| 2.5.9 | get_top_endpoints respects limit parameter | Create activities for 20 different endpoints; call with `limit=5` | Returns only top 5 |
| 2.5.10 | get_activity_summary returns comprehensive data | Create mixed activity data | Returns dict with: period_days, total_requests, unique_users, avg_response_time_ms, error_rate_percent, daily_active_users (list), top_endpoints (list) |
| 2.5.11 | get_activity_summary calculates error_rate correctly | Create 80 requests with status 200, 20 with status 500 | `error_rate_percent` = 20.0 |
| 2.5.12 | get_activity_summary handles zero requests | No activity data in range | `total_requests=0`, `error_rate_percent=0`, `avg_response_time_ms=None` |
| 2.5.13 | cleanup_old_activities deletes old records | Create activities 100 days ago and 50 days ago; call `cleanup_old_activities(db, retention_days=90)` | Deletes 100-day records; keeps 50-day records; returns count of deleted |
| 2.5.14 | cleanup_old_activities returns 0 when nothing to delete | No records older than retention period | Returns 0 |
| 2.5.15 | cleanup_old_activities rolls back on error | Simulate DB error | Returns 0; DB session rolled back |

---

## 3. SECURITY SERVICE (Redis + PostgreSQL)

### 3.1 Failed Login Tracking

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 3.1.1 | record_failed_login increments counter | Call `record_failed_login("1.2.3.4")` | Returns `(1, False)` |
| 3.1.2 | record_failed_login tracks cumulative attempts | Call 5 times for same IP | 5th call returns `(5, False)` |
| 3.1.3 | record_failed_login blocks at 10 attempts | Call 10 times for same IP | 10th call returns `(10, True)` |
| 3.1.4 | record_failed_login creates blocked_ip key | Call 10 times | Redis key `blocked_ip:1.2.3.4` exists with JSON containing reason, email, attempt_count, blocked_at |
| 3.1.5 | record_failed_login blocked_ip TTL is 900s | Call 10 times; check TTL on `blocked_ip:1.2.3.4` | TTL is approximately 900 seconds |
| 3.1.6 | record_failed_login sets failed_login TTL on first attempt | Call once; check TTL on `failed_login:1.2.3.4` | TTL is approximately 900 seconds |
| 3.1.7 | record_failed_login stores email in block info | Call 10 times with `email="test@test.com"` | Blocked IP JSON has `"email": "test@test.com"` |
| 3.1.8 | record_failed_login returns (1, False) when Redis unavailable | Disconnect Redis | Returns `(1, False)` — fails open |
| 3.1.9 | get_failed_login_count returns current count | Record 5 failed logins; call `get_failed_login_count("1.2.3.4")` | Returns 5 |
| 3.1.10 | get_failed_login_count returns 0 for clean IP | Call for IP with no failures | Returns 0 |
| 3.1.11 | get_failed_login_count returns 0 when Redis unavailable | Disconnect Redis | Returns 0 |
| 3.1.12 | clear_failed_logins resets counter | Record 5 failed logins; call `clear_failed_logins("1.2.3.4")` | Returns True; Redis key `failed_login:1.2.3.4` deleted |
| 3.1.13 | clear_failed_logins returns False when Redis unavailable | Disconnect Redis | Returns False |

### 3.2 IP Blocking

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 3.2.1 | is_ip_blocked returns (False, None) for clean IP | Call `is_ip_blocked("1.2.3.4")` when no block exists | Returns `(False, None)` |
| 3.2.2 | is_ip_blocked returns (True, reason) for blocked IP | Block IP via 10 failed logins; call `is_ip_blocked("1.2.3.4")` | Returns `(True, "too_many_failed_logins")` |
| 3.2.3 | is_ip_blocked returns (False, None) when Redis unavailable | Disconnect Redis | Returns `(False, None)` — fails open |
| 3.2.4 | unblock_ip removes blocked_ip key | Block IP; call `unblock_ip("1.2.3.4")` | Returns True; `blocked_ip:1.2.3.4` key deleted |
| 3.2.5 | unblock_ip also removes failed_login counter | Block IP; call `unblock_ip("1.2.3.4")` | Both `blocked_ip:1.2.3.4` AND `failed_login:1.2.3.4` keys deleted |
| 3.2.6 | unblock_ip returns False when Redis unavailable | Disconnect Redis | Returns False |
| 3.2.7 | Blocked IP auto-unblocks after 15 minutes | Block IP; wait 900+ seconds | `is_ip_blocked` returns `(False, None)` — TTL expired |

### 3.3 Security Event Logging (PostgreSQL)

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 3.3.1 | log_security_event creates record | Call `SecurityService.log_security_event(db, event_type="failed_login", severity="low", ip_address="1.2.3.4")` | Returns SecurityEvent object; record in DB with `is_resolved=False` |
| 3.3.2 | log_security_event stores all optional fields | Call with `user_agent`, `endpoint`, `description`, `metadata`, `user_id`, `organization_id` | All fields stored correctly |
| 3.3.3 | log_security_event truncates user_agent to 500 chars | Call with 600-char user_agent | Stored as 500 chars |
| 3.3.4 | log_security_event returns None on DB error | Simulate DB error | Returns None; DB rolled back |
| 3.3.5 | log_failed_login_event gets count and records | Call `log_failed_login_event(db, ip_address="1.2.3.4", email="a@b.com")` | Redis counter incremented; SecurityEvent created in DB with correct severity |
| 3.3.6 | log_failed_login_event escalates severity automatically | Call 5 times for same IP | First 2 events have severity "low", 3rd-4th have "medium", 5th+ have "high" |
| 3.3.7 | log_failed_login_event blocks IP at 10 attempts | Call 10 times | IP blocked in Redis; 10th event logged |
| 3.3.8 | log_rate_limit_event creates correct event | Call `log_rate_limit_event(db, ip_address="1.2.3.4", endpoint="/api/test", request_count=150, limit=100)` | SecurityEvent with `event_type="rate_limit_exceeded"`, `severity="medium"` |

### 3.4 Security Event Queries

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 3.4.1 | get_security_events returns recent events | Create events 1 day ago and 30 days ago; call with `days=7` | Returns only the 1-day-old event |
| 3.4.2 | get_security_events filters by event_type | Create events of types "failed_login" and "rate_limit_exceeded"; filter by `event_type="failed_login"` | Returns only failed_login events |
| 3.4.3 | get_security_events filters by severity | Create events with "low" and "critical" severity; filter by `severity="critical"` | Returns only critical events |
| 3.4.4 | get_security_events filters by is_resolved | Create 1 resolved and 1 unresolved event; filter `is_resolved=False` | Returns only unresolved event |
| 3.4.5 | get_security_events filters by ip_address | Create events from IPs "1.1.1.1" and "2.2.2.2"; filter by `ip_address="1.1.1.1"` | Returns only events from "1.1.1.1" |
| 3.4.6 | get_security_events filters by organization_id | Create events for org-A and org-B; filter by org-A | Returns only org-A events |
| 3.4.7 | get_security_events respects limit and offset | Create 100 events; call with `limit=10, offset=5` | Returns 10 events starting from 6th most recent |
| 3.4.8 | get_security_events combines multiple filters | Filter by `severity="high"` AND `is_resolved=False` AND `event_type="failed_login"` | Returns only matching events |
| 3.4.9 | get_security_events orders by created_at DESC | Create events at different times | Most recent event is first in list |
| 3.4.10 | get_unresolved_events returns only unresolved | Create 3 resolved and 2 unresolved events | Returns only the 2 unresolved events |
| 3.4.11 | get_unresolved_events filters by severity | Create unresolved events with "low" and "high" severity; filter `severity="high"` | Returns only high-severity unresolved events |
| 3.4.12 | get_unresolved_events respects limit | Create 100 unresolved events; call with `limit=5` | Returns exactly 5 |
| 3.4.13 | get_unresolved_events filters by organization | Create unresolved events in 2 orgs; filter by org-A | Returns only org-A's unresolved events |
| 3.4.14 | get_security_summary returns correct counts | Create: 2 critical, 3 high, 1 medium (resolved), 1 low | Returns total_events=7, total_unresolved=6, by_severity correct, by_type correct, unresolved_by_severity correct |
| 3.4.15 | get_security_summary respects days parameter | Create events 1 day ago and 30 days ago; call with `days=7` | Only counts the 1-day-old event |
| 3.4.16 | get_security_summary scopes by organization | Create events in 2 orgs | Only counts events for the specified org |
| 3.4.17 | resolve_event marks event as resolved | Create unresolved event; call `resolve_event(db, event_id, resolved_by=admin_id)` | `is_resolved=True`, `resolved_at` set to current UTC, `resolved_by` set to admin's ID |
| 3.4.18 | resolve_event stores resolution_notes | Call with `resolution_notes="False alarm"` | `resolution_notes="False alarm"` stored |
| 3.4.19 | resolve_event returns None for nonexistent event_id | Call with `event_id=999999` | Returns None |
| 3.4.20 | resolve_event enforces organization scope | Create event in org-A; try to resolve with org-B context | Returns None (event not found in org-B) |
| 3.4.21 | resolve_event returns updated SecurityEvent | Resolve an event | Returned object has `is_resolved=True`, `resolved_at` populated |
| 3.4.22 | get_top_offending_ips returns IPs sorted by count | Create 5 events from IP "1.1.1.1", 3 from "2.2.2.2", 1 from "3.3.3.3" | Returns list: [{"ip_address": "1.1.1.1", "event_count": 5}, {"ip_address": "2.2.2.2", "event_count": 3}, ...] |
| 3.4.23 | get_top_offending_ips respects limit | Create events from 20 IPs; call with `limit=5` | Returns top 5 only |
| 3.4.24 | get_top_offending_ips respects days | Create events 1 day and 30 days ago; call with `days=7` | Only counts recent events |
| 3.4.25 | get_top_offending_ips scopes by organization | Create events in 2 orgs | Only counts events for specified org |

---

## 4. MIDDLEWARE (ActivityTrackingMiddleware)

### 4.1 Endpoint Exclusion

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 4.1.1 | Excluded endpoint "/" passes through | Make GET request to `/` | Request passes through without activity tracking; no queue entry |
| 4.1.2 | Excluded endpoint "/health" passes through | Make GET request to `/health` | Request passes through untracked |
| 4.1.3 | Excluded endpoint "/docs" passes through | Make GET request to `/docs` | Request passes through untracked |
| 4.1.4 | Excluded endpoint "/redoc" passes through | Make GET request to `/redoc` | Request passes through untracked |
| 4.1.5 | Excluded endpoint "/openapi.json" passes through | Make GET request to `/openapi.json` | Request passes through untracked |
| 4.1.6 | Excluded endpoint "/favicon.ico" passes through | Make GET request to `/favicon.ico` | Request passes through untracked |
| 4.1.7 | Paths starting with "/docs" excluded | Make GET request to `/docs/something` | Request passes through untracked |
| 4.1.8 | Paths starting with "/static" excluded | Make GET request to `/static/file.js` | Request passes through untracked |
| 4.1.9 | Non-excluded endpoint IS tracked | Make GET request to `/api/v1/test` | Activity is queued for batch insert |

### 4.2 IP Extraction

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 4.2.1 | Extracts IP from X-Forwarded-For header | Send request with `X-Forwarded-For: 1.2.3.4, 5.6.7.8` | Extracted IP is "1.2.3.4" (first in chain) |
| 4.2.2 | Extracts IP from X-Real-IP header | Send request with `X-Real-IP: 1.2.3.4` (no X-Forwarded-For) | Extracted IP is "1.2.3.4" |
| 4.2.3 | Falls back to client.host | Send request with no proxy headers | Uses `request.client.host` |
| 4.2.4 | Returns "unknown" when no client info | Send request with no headers and no client | Returns "unknown" |
| 4.2.5 | X-Forwarded-For takes priority over X-Real-IP | Send request with both headers | Uses X-Forwarded-For value |

### 4.3 IP Blocking Enforcement

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 4.3.1 | Blocked IP receives 403 | Block IP "1.2.3.4" in Redis; send request from that IP | Response status 403 with `{"detail": "Access denied: too_many_failed_logins"}` |
| 4.3.2 | Non-blocked IP passes through | Send request from clean IP | Request proceeds normally |
| 4.3.3 | Blocked IP rejection includes reason | Block IP with custom reason; send request | Response detail includes the reason string |

### 4.4 Rate Limiting Enforcement

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 4.4.1 | Login rate limit: 20 per 15 min | Send 21 POST requests to `/auth/login` from same IP | First 20 succeed; 21st returns 429 with `"Too many login attempts. Please try again later."` and `retry_after_seconds: 900` |
| 4.4.2 | Register rate limit: 3 per hour | Send 4 POST requests to `/auth/register` from same IP | First 3 succeed; 4th returns 429 with `"Too many registration attempts. Please try again later."` and `retry_after_seconds: 3600` |
| 4.4.3 | Authenticated API rate limit: 100 per min | Send 101 requests to `/api/v1/test` as authenticated user | First 100 succeed; 101st returns 429 with `"Too many requests. Please slow down."` and `retry_after_seconds: 60` |
| 4.4.4 | Unauthenticated API rate limit: 30 per min | Send 31 requests to `/api/v1/test` without auth | First 30 succeed; 31st returns 429 |
| 4.4.5 | Authenticated uses user-based identifier | Send 100 requests as user 1; send 1 request as user 2 | User 2's request succeeds (separate counters: `user:1` vs `user:2`) |
| 4.4.6 | Unauthenticated uses IP-based identifier | Send 30 requests from IP A; send 1 from IP B | IP B's request succeeds |
| 4.4.7 | Non-API/auth endpoints not rate limited | Send 200 requests to `/some-other-path` | All succeed (no rate limit applied) |

### 4.5 Activity Queuing

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 4.5.1 | Activity data queued to Redis | Make authenticated request; check Redis `activity_queue` | Queue contains JSON with user_id, endpoint, method, status_code, response_time_ms, ip_address, user_agent |
| 4.5.2 | Response time calculated correctly | Make request that takes ~100ms | `response_time_ms` in queue entry is approximately 100 |
| 4.5.3 | user_agent truncated to 500 chars | Send request with 600-char User-Agent header | Queued entry has 500-char user_agent |
| 4.5.4 | Queue failure doesn't break request | Disconnect Redis mid-request | Request still completes successfully; warning logged |

### 4.6 Resource Extraction

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 4.6.1 | Extracts conversation resource | Request to `/conversations/123` | Queued activity has `resource_type="conversation"`, `resource_id="123"` |
| 4.6.2 | Extracts lead resource | Request to `/crm/leads/456` | `resource_type="lead"`, `resource_id="456"` |
| 4.6.3 | Extracts campaign resource | Request to `/campaigns/789/details` | `resource_type="campaign"`, `resource_id="789"` |
| 4.6.4 | Extracts task resource | Request to `/tasks/101` | `resource_type="task"`, `resource_id="101"` |
| 4.6.5 | Extracts website resource | Request to `/websites/202` | `resource_type="website"`, `resource_id="202"` |
| 4.6.6 | Extracts recommendation resource | Request to `/recommendations/303` | `resource_type="recommendation"`, `resource_id="303"` |
| 4.6.7 | UUID resource IDs accepted | Request to `/conversations/550e8400-e29b-41d4-a716-446655440000` | `resource_id="550e8400-e29b-41d4-a716-446655440000"` (36-char UUID) |
| 4.6.8 | Non-resource path returns None | Request to `/auth/login` | No `resource_type` or `resource_id` in queued activity |
| 4.6.9 | Path without ID after resource returns None | Request to `/conversations` (no ID segment) | No resource extracted |
| 4.6.10 | Non-numeric, non-UUID ID returns None | Request to `/conversations/abc` | No resource extracted (not digit, not 36-char) |

### 4.7 Presence & Stats Updates

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 4.7.1 | Presence updated for authenticated users | Make request as user 1 | Redis key `presence:1` created/updated |
| 4.7.2 | Presence NOT updated for unauthenticated requests | Make request without auth | No `presence:*` key created |
| 4.7.3 | Daily stats incremented on every tracked request | Make 5 requests | `stats:daily:<today>:requests` = 5 |
| 4.7.4 | Unique user tracked for authenticated request | Make request as user 1 | User 1 in `stats:daily:<today>:unique_users` set |
| 4.7.5 | Unique user NOT tracked for unauthenticated request | Make request without auth | `unique_users` set unchanged |

---

## 5. API ENDPOINTS

### 5.1 GET /activity/online-users

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 5.1.1 | Returns online users for admin | Log in as admin; set presence for 2 users in same org; call endpoint | 200 with `{"count": 2, "users": [...]}`; each user has user_id, email, full_name, last_seen, current_page, ip_address |
| 5.1.2 | Rejects non-admin user | Log in as regular user; call endpoint | 403 Forbidden |
| 5.1.3 | Rejects unauthenticated request | Call without auth token | 401 Unauthorized |
| 5.1.4 | Only shows users from same organization | Set presence for user in org-A and user in org-B; call as admin of org-A | Only org-A user returned |
| 5.1.5 | Only shows active org members | Set presence for a user with `OrganizationMember.status='inactive'` | That user is NOT returned |
| 5.1.6 | Returns empty list when no users online | No presence keys in Redis | `{"count": 0, "users": []}` |
| 5.1.7 | Response matches OnlineUsersResponse schema | Validate response | Has `count` (int) and `users` (array of OnlineUserResponse) |

### 5.2 GET /activity/online-users/count

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 5.2.1 | Returns count for any authenticated user | Log in as regular user; call endpoint | 200 with `{"count": <n>}` |
| 5.2.2 | Rejects unauthenticated request | Call without auth token | 401 Unauthorized |
| 5.2.3 | Returns 0 when no users online | Clear all presence keys | `{"count": 0}` |

### 5.3 GET /activity/my-activity

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 5.3.1 | Returns current user's own activity | Log in as user 1; create activities for user 1 and user 2; call endpoint | Returns only user 1's activities |
| 5.3.2 | Default days=7 and limit=50 | Call without params; have 100 activities spanning 30 days | Returns max 50 records from last 7 days |
| 5.3.3 | days parameter works (min=1, max=90) | Call with `?days=30` | Returns activities from last 30 days |
| 5.3.4 | days parameter validation: below minimum | Call with `?days=0` | 422 Validation Error (ge=1) |
| 5.3.5 | days parameter validation: above maximum | Call with `?days=91` | 422 Validation Error (le=90) |
| 5.3.6 | limit parameter works (min=1, max=500) | Call with `?limit=5` | Returns max 5 records |
| 5.3.7 | limit parameter validation: below minimum | Call with `?limit=0` | 422 Validation Error |
| 5.3.8 | limit parameter validation: above maximum | Call with `?limit=501` | 422 Validation Error |
| 5.3.9 | Returns empty list when no activity | New user with no activity | Returns `[]` |
| 5.3.10 | Rejects unauthenticated request | Call without auth | 401 |
| 5.3.11 | Response matches ActivityRecordResponse schema | Validate response items | Each has: id, user_id, endpoint, method, status_code, response_time_ms, ip_address, resource_type, resource_id, created_at |

### 5.4 GET /activity/user/{user_id}

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 5.4.1 | Admin can view any user's activity | Log in as admin; call `/activity/user/2` | 200 with user 2's activities |
| 5.4.2 | Non-admin rejected | Log in as regular user; call endpoint | 403 |
| 5.4.3 | days and limit params work | Call with `?days=14&limit=25` | Respects both parameters |
| 5.4.4 | Returns empty list for user with no activity | Call for user with no activity records | Returns `[]` |

### 5.5 GET /activity/user/{user_id}/details

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 5.5.1 | Returns comprehensive profile for valid user | Log in as admin; call for user in same org | 200 with UserDetailedProfileResponse containing 60+ fields |
| 5.5.2 | Returns 404 for user not in same org | Call for user in different org | 404 "User not found" |
| 5.5.3 | Returns 404 for nonexistent user_id | Call with `user_id=999999` | 404 "User not found" |
| 5.5.4 | Returns 404 for inactive org member | Call for user with `OrganizationMember.status='inactive'` | 404 "User not found" |
| 5.5.5 | Non-admin rejected | Log in as regular user | 403 |
| 5.5.6 | Basic Info fields populated | Check response | id, email, full_name, role, is_active, is_superuser, created_at, updated_at, last_login all present |
| 5.5.7 | Facility Info fields populated (when set) | User has facility_name, facility_npi etc. | Fields returned correctly |
| 5.5.8 | Activity Stats: total_requests_all_time correct | User has 500 total activities | `total_requests_all_time=500` |
| 5.5.9 | Activity Stats: total_requests_30_days correct | User has 100 activities in last 30 days | `total_requests_30_days=100` |
| 5.5.10 | Activity Stats: total_requests_7_days correct | User has 30 activities in last 7 days | `total_requests_7_days=30` |
| 5.5.11 | Activity Stats: total_requests_today correct | User has 5 activities today | `total_requests_today=5` |
| 5.5.12 | Activity Stats: first_activity and last_activity correct | Check dates | Match earliest and latest created_at |
| 5.5.13 | Usage Patterns: most_used_endpoints (top 10, 30 days) | User accessed /api/chat 50 times, /api/leads 20 times | Returns sorted list with endpoint and count |
| 5.5.14 | Usage Patterns: peak_activity_hours correct | User has activity at hours 9, 10, 14 | Returns list of {hour, count} sorted by count |
| 5.5.15 | Usage Patterns: avg_requests_per_day correct | 300 requests in 30 days | `avg_requests_per_day=10.0` |
| 5.5.16 | Usage Patterns: days_active correct | User active on 15 distinct days | `days_active=15` |
| 5.5.17 | Browser detection: Chrome identified | Activity with user_agent containing "Chrome" | `browsers_used` includes "Chrome" |
| 5.5.18 | Browser detection: Firefox identified | Activity with user_agent containing "Firefox" | `browsers_used` includes "Firefox" |
| 5.5.19 | Browser detection: Safari identified | Activity with user_agent containing "Safari" (but not "Chrome") | `browsers_used` includes "Safari" |
| 5.5.20 | Browser detection: Edge identified | Activity with user_agent containing "Edge" | `browsers_used` includes "Edge" |
| 5.5.21 | Device detection: Windows identified | User_agent containing "Windows" | `devices_used` includes "Windows" |
| 5.5.22 | Device detection: Mac identified | User_agent containing "Macintosh" | `devices_used` includes "Mac" |
| 5.5.23 | Device detection: iPhone identified | User_agent containing "iPhone" | `devices_used` includes "iPhone" |
| 5.5.24 | Device detection: Android identified | User_agent containing "Android" | `devices_used` includes "Android" |
| 5.5.25 | Device detection: Linux identified | User_agent containing "Linux" | `devices_used` includes "Linux" |
| 5.5.26 | Security: unique_ips_used correct | User accessed from 3 distinct IPs | `unique_ips_used=3` |
| 5.5.27 | Security: recent_ips returns top 10 by last_seen | User has 15 IPs in last 30 days | Returns 10 IPs with ip, last_seen (ISO), requests count |
| 5.5.28 | Security: login_attempts_30_days correct | 10 requests to /auth/login from user's IPs in 30 days | `login_attempts_30_days=10` |
| 5.5.29 | Security: failed_login_attempts_30_days correct | 3 failed_login security events for user in 30 days | `failed_login_attempts_30_days=3` |
| 5.5.30 | Security: security_events_count correct | User has 7 total security events | `security_events_count=7` |
| 5.5.31 | Security: security_events_by_type correct | User has 3 failed_login, 2 rate_limit events | `security_events_by_type={"failed_login": 3, "rate_limit_exceeded": 2}` |
| 5.5.32 | Enhanced Security: unresolved_security_events_count | User has 2 unresolved events | `unresolved_security_events_count=2` |
| 5.5.33 | Enhanced Security: critical_security_events_count | User has 1 critical event | `critical_security_events_count=1` |
| 5.5.34 | Enhanced Security: high_security_events_count | User has 3 high events | `high_security_events_count=3` |
| 5.5.35 | Enhanced Security: rate_limit_violations_30_days | User has 2 rate_limit events in 30 days | `rate_limit_violations_30_days=2` |
| 5.5.36 | Enhanced Security: recent_security_events (last 10) | User has 15 security events | Returns 10 most recent with id, event_type, severity, ip_address, endpoint, description, is_resolved, created_at, resolved_at |
| 5.5.37 | Session: is_currently_online correct (online) | User has active presence in Redis | `is_currently_online=true`, `current_page` and `current_ip` populated |
| 5.5.38 | Session: is_currently_online correct (offline) | User has no presence in Redis | `is_currently_online=false`, `current_page=null`, `current_ip=null`, `last_seen=null` |
| 5.5.39 | Resource: conversations_count correct | User has 5 conversations | `conversations_count=5` |
| 5.5.40 | Resource: recent_conversations (last 20) | User has 25 conversations | Returns 20 most recent with id, title, created_at, updated_at, message_count, last_message_preview, is_pinned, is_archived |
| 5.5.41 | Resource: last_message_preview truncated to 100 chars | Conversation's last message is 200 chars | Preview is first 100 chars + "..." |
| 5.5.42 | Resource: resources_accessed correct | User accessed 10 distinct conversations, 5 distinct leads | `resources_accessed={"conversation": 10, "lead": 5}` |
| 5.5.43 | Recent Activity: recent_activity (last 50) | User has 100 activities | Returns 50 most recent with id, endpoint, method, status_code, response_time_ms, ip_address, resource_type, resource_id, created_at |
| 5.5.44 | Performance: avg_response_time_ms correct | User's requests average 150ms | `avg_response_time_ms=150.0` (rounded to 2 decimals) |
| 5.5.45 | Performance: error_rate_percent correct | 20 errors out of 100 total requests (30 days) | `error_rate_percent=20.0` |
| 5.5.46 | Performance: error_count_30_days and success_count_30_days | 20 errors (status >= 400), 80 successes (200-399) | `error_count_30_days=20`, `success_count_30_days=80` |
| 5.5.47 | Engagement: activity_trend "increasing" | Last 7 days: 50 requests; previous 7 days: 30 requests (>10% increase) | `activity_trend="increasing"`, `activity_trend_percent` ≈ 66.7 |
| 5.5.48 | Engagement: activity_trend "decreasing" | Last 7 days: 20 requests; previous 7 days: 50 requests (>10% decrease) | `activity_trend="decreasing"` |
| 5.5.49 | Engagement: activity_trend "stable" | Last 7 days: 50 requests; previous 7 days: 48 requests (<10% change) | `activity_trend="stable"` |
| 5.5.50 | Engagement: activity_trend with no previous activity | Last 7 days: 10 requests; previous 7 days: 0 | `activity_trend="increasing"`, `activity_trend_percent=100.0` |
| 5.5.51 | Engagement: activity_trend with no activity at all | 0 requests in both periods | `activity_trend="stable"`, `activity_trend_percent=0.0` |
| 5.5.52 | Engagement: activity_rank correct | User is 3rd most active out of 10 active users | `activity_rank=3` |
| 5.5.53 | Engagement: total_users_count correct | Org has 15 active members | `total_users_count=15` |
| 5.5.54 | Engagement: days_since_last_active correct | User's last activity was 3 days ago | `days_since_last_active=3` |
| 5.5.55 | Engagement: days_since_last_active null when no activity | User has zero activity | `days_since_last_active=null` |
| 5.5.56 | HTTP Methods: http_methods_breakdown correct | User made 50 GET, 30 POST, 10 PUT, 5 DELETE, 2 PATCH in 30 days | `http_methods_breakdown={"GET": 50, "POST": 30, "PUT": 10, "DELETE": 5, "PATCH": 2}` |

### 5.6 GET /activity/users

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 5.6.1 | Returns all users in same org | Log in as admin; call endpoint | 200 with list of AllUsersListResponse for all active org members |
| 5.6.2 | Each user has correct fields | Validate response items | id, email, full_name, role, is_active, created_at, last_login, is_online, total_requests_7_days, last_activity |
| 5.6.3 | is_online reflects Redis presence | User 1 has presence in Redis; User 2 does not | User 1 has `is_online=true`; User 2 has `is_online=false` |
| 5.6.4 | total_requests_7_days counted correctly | User 1 has 42 activities in last 7 days | `total_requests_7_days=42` |
| 5.6.5 | last_activity is most recent activity timestamp | User's last activity was 2 hours ago | `last_activity` matches that timestamp |
| 5.6.6 | Only shows users from same org | Users exist in org-A and org-B | Only org-A users returned for org-A admin |
| 5.6.7 | Only shows active org members | Inactive member exists | Not included in results |
| 5.6.8 | Users ordered by last_login DESC | Check ordering | Most recently logged-in user is first |
| 5.6.9 | Non-admin rejected | Log in as regular user | 403 |
| 5.6.10 | Graceful fallback on error | Database error occurs | Returns list with just the current admin user (fallback behavior) |

### 5.7 GET /activity/analytics

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 5.7.1 | Returns analytics for default 30 days | Log in as admin; call without params | 200 with ActivityAnalyticsResponse; `period_days=30` |
| 5.7.2 | days parameter works | Call with `?days=7` | `period_days=7`; data scoped to 7 days |
| 5.7.3 | days validation: min=1, max=90 | Call with `?days=0` or `?days=91` | 422 Validation Error |
| 5.7.4 | total_requests correct | 500 requests in period | `total_requests=500` |
| 5.7.5 | unique_users correct | 12 distinct users in period | `unique_users=12` |
| 5.7.6 | avg_response_time_ms correct | Average of all response times in period | Correct value rounded to 2 decimals |
| 5.7.7 | avg_response_time_ms null when no data | No activities with response_time_ms | `avg_response_time_ms=null` |
| 5.7.8 | error_rate_percent correct | 10 errors / 100 total * 100 = 10.0 | `error_rate_percent=10.0` |
| 5.7.9 | daily_active_users is list of {date, count} | Multiple days of data | Correct daily breakdown |
| 5.7.10 | top_endpoints is list of {endpoint, count, avg_response_ms} | Multiple endpoints accessed | Correct ranking and metrics |
| 5.7.11 | Non-admin rejected | Log in as regular user | 403 |

### 5.8 GET /activity/analytics/daily-stats

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 5.8.1 | Returns today's stats by default | Log in as admin; call without params | 200 with `{"date": "<today>", "requests": <n>, "unique_users": <n>}` |
| 5.8.2 | Accepts custom date parameter | Call with `?date=2025-01-15` | Returns stats for that specific date |
| 5.8.3 | Returns zeros when no data for date | Call for future date | `{"date": "<date>", "requests": 0, "unique_users": 0}` |
| 5.8.4 | Non-admin rejected | Log in as regular user | 403 |
| 5.8.5 | Data sourced from Redis (real-time) | Increment Redis stats directly; call endpoint | Reflects Redis data immediately |

### 5.9 GET /activity/security-events

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 5.9.1 | Returns events with default filters | Log in as admin; call without params | 200 with list of SecurityEventResponse; default days=7, limit=50, offset=0 |
| 5.9.2 | Filter by event_type | Call with `?event_type=failed_login` | Only failed_login events returned |
| 5.9.3 | Filter by severity | Call with `?severity=critical` | Only critical events returned |
| 5.9.4 | Filter by is_resolved | Call with `?is_resolved=false` | Only unresolved events returned |
| 5.9.5 | Filter by ip_address | Call with `?ip_address=1.2.3.4` | Only events from that IP |
| 5.9.6 | days parameter (min=1, max=365) | Call with `?days=30` | Events from last 30 days |
| 5.9.7 | days validation: min=1, max=365 | Call with `?days=0` or `?days=366` | 422 Validation Error |
| 5.9.8 | limit parameter (min=1, max=500) | Call with `?limit=10` | Returns max 10 events |
| 5.9.9 | offset parameter for pagination | Call with `?offset=10&limit=10` | Skips first 10, returns next 10 |
| 5.9.10 | Results scoped to admin's organization | Events exist in 2 orgs | Only admin's org events returned |
| 5.9.11 | Multiple filters combined | `?severity=high&is_resolved=false&event_type=failed_login` | Only matching events |
| 5.9.12 | Response matches SecurityEventResponse schema | Validate items | Each has: id, user_id, event_type, severity, ip_address, user_agent, endpoint, description, metadata, is_resolved, resolved_at, resolved_by, resolution_notes, created_at |
| 5.9.13 | Non-admin rejected | Log in as regular user | 403 |

### 5.10 GET /activity/security-events/summary

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 5.10.1 | Returns summary with default 7 days | Call without params | 200 with SecuritySummaryResponse: period_days, total_events, total_unresolved, by_severity, by_type, unresolved_by_severity |
| 5.10.2 | by_severity has correct counts | 2 critical, 3 high, 5 medium events | `by_severity={"critical": 2, "high": 3, "medium": 5}` |
| 5.10.3 | by_type has correct counts | 4 failed_login, 3 rate_limit events | `by_type={"failed_login": 4, "rate_limit_exceeded": 3}` |
| 5.10.4 | unresolved_by_severity only counts unresolved | 3 high events (2 unresolved) | `unresolved_by_severity` shows high=2 |
| 5.10.5 | days parameter works | Call with `?days=30` | Counts events from last 30 days |
| 5.10.6 | Scoped to admin's organization | Events in 2 orgs | Only admin's org counted |
| 5.10.7 | Non-admin rejected | Regular user | 403 |

### 5.11 GET /activity/security-events/unresolved

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 5.11.1 | Returns only unresolved events | 5 events total (3 unresolved) | Returns 3 events |
| 5.11.2 | Filter by severity | Call with `?severity=critical` | Only critical unresolved events |
| 5.11.3 | limit parameter (min=1, max=200) | Call with `?limit=5` | Max 5 events |
| 5.11.4 | limit validation: max=200 | Call with `?limit=201` | 422 Validation Error |
| 5.11.5 | Scoped to admin's organization | Events in 2 orgs | Only admin's org |
| 5.11.6 | Non-admin rejected | Regular user | 403 |

### 5.12 POST /activity/security-events/{event_id}/resolve

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 5.12.1 | Resolves an unresolved event | Create unresolved event; POST to resolve it | 200 with updated SecurityEventResponse; `is_resolved=true`, `resolved_at` set, `resolved_by` = admin's ID |
| 5.12.2 | Accepts resolution_notes in body | POST with `{"resolution_notes": "False alarm"}` | `resolution_notes="False alarm"` in response |
| 5.12.3 | resolution_notes is optional | POST with `{}` (empty body) | Resolves successfully; `resolution_notes=null` |
| 5.12.4 | Returns 404 for nonexistent event_id | POST to `/activity/security-events/999999/resolve` | 404 "Security event not found" |
| 5.12.5 | Returns 404 for event in different org | Event belongs to org-B; admin is in org-A | 404 |
| 5.12.6 | Non-admin rejected | Regular user | 403 |
| 5.12.7 | Resolving already-resolved event | Event already has `is_resolved=true` | Still succeeds (overwrites resolved_at, resolved_by) |

### 5.13 GET /activity/security-events/top-ips

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 5.13.1 | Returns IPs sorted by event count | 5 events from "1.1.1.1", 3 from "2.2.2.2" | Returns `[{"ip_address": "1.1.1.1", "event_count": 5}, ...]` |
| 5.13.2 | days parameter (default=7, min=1, max=90) | Call with `?days=30` | Counts events from last 30 days |
| 5.13.3 | limit parameter (default=10, min=1, max=50) | Call with `?limit=3` | Returns top 3 IPs |
| 5.13.4 | Scoped to admin's organization | Events in 2 orgs | Only admin's org |
| 5.13.5 | Non-admin rejected | Regular user | 403 |

### 5.14 POST /activity/security-events/unblock-ip

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 5.14.1 | Unblocks a blocked IP | Block "1.2.3.4"; POST with `?ip_address=1.2.3.4` | 200 with `{"message": "IP 1.2.3.4 has been unblocked"}` |
| 5.14.2 | Creates admin_action security event | After unblocking, check security_events table | New event with `event_type="admin_action"`, `severity="low"`, description containing admin's email |
| 5.14.3 | ip_address is required query parameter | POST without `ip_address` param | 422 Validation Error |
| 5.14.4 | Returns 500 when Redis unavailable | Disconnect Redis; try to unblock | 500 "Failed to unblock IP" |
| 5.14.5 | Clears both blocked_ip and failed_login keys | After unblocking | Both Redis keys deleted |
| 5.14.6 | Non-admin rejected | Regular user | 403 |

---

## 6. CELERY BACKGROUND TASKS

### 6.1 queue_activity_for_batch_insert

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 6.1.1 | Queues activity to Redis list | Call `queue_activity_for_batch_insert({"endpoint": "/test", "method": "GET"})` | Returns True; item added to `activity_queue` Redis list |
| 6.1.2 | Data stored as JSON string | Check Redis list contents | Valid JSON string |
| 6.1.3 | Returns False when Redis unavailable | Disconnect Redis | Returns False |

### 6.2 batch_insert_activities (runs every 30 seconds)

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 6.2.1 | Processes queued items | Queue 5 activities; trigger task | Returns `{"status": "success", "inserted": 5}`; all 5 records in DB |
| 6.2.2 | Respects batch_size limit | Queue 200 items; trigger with `batch_size=100` | Processes 100; leaves 100 in queue |
| 6.2.3 | Returns inserted=0 when queue empty | Empty queue; trigger task | Returns `{"status": "success", "inserted": 0}` |
| 6.2.4 | Skips invalid JSON entries | Queue mix of valid JSON and "invalid{json"; trigger task | Valid entries inserted; invalid entries skipped |
| 6.2.5 | Returns skipped status when Redis unavailable | Disconnect Redis; trigger task | Returns `{"status": "skipped", "reason": "redis_unavailable"}` |
| 6.2.6 | Uses rpop (FIFO processing) | Queue items A, B, C; trigger task | Items processed in order A, B, C |
| 6.2.7 | DB session properly closed after execution | Trigger task | No lingering DB connections |
| 6.2.8 | Returns error status on DB failure | Queue valid items; simulate DB error | Returns `{"status": "error", "error": "<message>"}` |

### 6.3 cleanup_old_activities (runs weekly, Sunday 3 AM)

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 6.3.1 | Deletes records older than retention | Create records 100 and 50 days old; trigger with `retention_days=90` | 100-day records deleted; 50-day records kept |
| 6.3.2 | Returns deleted count | 500 old records; trigger task | Returns `{"status": "success", "deleted": 500}` |
| 6.3.3 | Returns deleted=0 when nothing to clean | No old records | Returns `{"status": "success", "deleted": 0}` |
| 6.3.4 | Deletes in batches of 10,000 | 25,000 old records | Deletes in 3 batches (10k, 10k, 5k) |
| 6.3.5 | Default retention is 90 days | Trigger without argument | Uses 90-day cutoff |
| 6.3.6 | Custom retention_days works | Trigger with `retention_days=30` | Deletes records older than 30 days |
| 6.3.7 | DB session properly closed | Trigger task | No lingering connections |
| 6.3.8 | Error handling and rollback | Simulate DB error mid-batch | Returns error status; DB rolled back |

### 6.4 cleanup_old_security_events (runs weekly)

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 6.4.1 | Only deletes RESOLVED events older than retention | Create: old+resolved, old+unresolved, recent+resolved; trigger with 365 days | Only old+resolved deleted; old+unresolved preserved; recent preserved |
| 6.4.2 | Default retention is 365 days | Trigger without argument | Uses 365-day cutoff |
| 6.4.3 | Unresolved events NEVER deleted | Create unresolved event 2 years old; trigger | Event still exists (compliance requirement) |
| 6.4.4 | Returns deleted count | 100 eligible records | Returns `{"status": "success", "deleted": 100}` |
| 6.4.5 | Error handling | Simulate DB error | Returns error status; DB rolled back |

### 6.5 generate_daily_report (runs daily at 1 AM)

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 6.5.1 | Generates report for previous day | Create activities and security events yesterday; trigger task | Returns report with correct `date` (yesterday), `activity.total_requests`, `activity.unique_users`, `security.total_events`, `security.high_severity`, `generated_at` |
| 6.5.2 | total_requests counts yesterday only | Activities from yesterday and today | Only yesterday's counted |
| 6.5.3 | unique_users counts distinct users | 5 users made requests yesterday | `unique_users=5` |
| 6.5.4 | high_severity counts high AND critical | 2 high + 1 critical event yesterday | `high_severity=3` |
| 6.5.5 | Returns zeros when no data | No activity or events yesterday | `total_requests=0`, `unique_users=0`, `total_events=0`, `high_severity=0` |
| 6.5.6 | Error handling | Simulate DB error | Returns `{"status": "error", "error": "<message>"}` |

---

## 7. FRONTEND — ROUTING & ACCESS CONTROL

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 7.1 | Route `/activity` exists | Navigate to `/activity` | ActivityDashboard component renders |
| 7.2 | Unauthenticated users redirected | Navigate to `/activity` without login | Redirected to login page (ProtectedRoute) |
| 7.3 | Rep users blocked | Log in as user with role "rep"; navigate to `/activity` | Blocked by RepGuard; not shown |
| 7.4 | Media generator users blocked | Log in as media generator user; navigate to `/activity` | Blocked by MediaGeneratorGuard |
| 7.5 | Admin users have access | Log in as admin; navigate to `/activity` | Dashboard renders successfully |
| 7.6 | "Back to Home" button navigates to /home | Click "← Back to Home" button | Navigates to `/home` |
| 7.7 | Logo click navigates to /home | Click the ClarionLabs.AI logo | Navigates to `/home` |

---

## 8. FRONTEND — TAB NAVIGATION

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 8.1 | Default tab is "Online Users" | Load ActivityDashboard | "Online Users" tab is active; online users data displayed |
| 8.2 | Click "All Users" tab | Click "All Users" tab button | Tab becomes active; all users data loads |
| 8.3 | Click "Usage Analytics" tab | Click "Usage Analytics" tab button | Tab becomes active; analytics data loads |
| 8.4 | Click "Security Events" tab | Click "Security Events" tab button | Tab becomes active; security events data loads |
| 8.5 | Tab icons display correctly | Observe all 4 tabs | Users icon (Online), UserCog icon (All Users), BarChart3 icon (Analytics), Shield icon (Security) |
| 8.6 | Tab badge: Online Users count | 3 users online | "Online Users" tab shows badge "3" |
| 8.7 | Tab badge: All Users count | 15 users in org | "All Users" tab shows badge "15" |
| 8.8 | Tab badge: Security Events count | 7 events in last 24h | "Security Events" tab shows badge "7" |
| 8.9 | Tab badge hidden when count is 0 | 0 online users | No badge shown on "Online Users" tab |
| 8.10 | Active tab styling differs from inactive | Select "Analytics" tab | Active tab has colored gradient background; inactive tabs are plain |
| 8.11 | Tabs responsive on mobile | View on small screen | Tab labels hidden; only icons shown (hidden sm:inline) |

---

## 9. FRONTEND — ONLINE USERS TAB

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 9.1 | Displays "Online Now" card with count | 3 users online | Card shows "3" with green styling |
| 9.2 | Displays "Auto-Refresh" card | Observe | Shows "30 seconds" interval |
| 9.3 | Displays "Session TTL" card | Observe | Shows "2 Minutes" |
| 9.4 | Online users table shows all online users | 3 users online | Table has 3 rows |
| 9.5 | Table shows user avatar and name | User with name "John Doe" | Avatar initial "J" + "John Doe" displayed |
| 9.6 | Table shows email fallback when no name | User with `full_name=null` | Email shown instead |
| 9.7 | Table shows current page | User on "/home" | "home" displayed |
| 9.8 | Table shows IP address | User IP "1.2.3.4" | "1.2.3.4" displayed |
| 9.9 | Table shows "last seen" as time ago | User last seen 30 seconds ago | "30s ago" or "Just now" |
| 9.10 | Auto-refresh every 30 seconds | Wait 30+ seconds on Online tab | Data automatically refreshes |
| 9.11 | Auto-refresh stops when switching tabs | Switch to Analytics tab; wait 30s | No online users API call |
| 9.12 | Empty state when no users online | 0 users online | Shows "No users currently online" message |

---

## 10. FRONTEND — ALL USERS TAB

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 10.1 | Displays all org users in table | 10 users in org | Table has 10 rows |
| 10.2 | Search by name | Type "John" in search box | Only users with "John" in name shown |
| 10.3 | Search by email | Type "@gmail" in search box | Only matching email users shown |
| 10.4 | Search by role | Type "admin" in search box | Only admin users shown |
| 10.5 | Search is case-insensitive | Type "ADMIN" | Matches "admin" role |
| 10.6 | Clear search shows all users | Clear search input | All users visible again |
| 10.7 | Sort by Name (ascending by default) | Click "Name" column header | Users sorted A-Z |
| 10.8 | Sort by Name toggle (descending) | Click "Name" header again | Users sorted Z-A |
| 10.9 | Sort by Role | Click "Role" column header | Sorted alphabetically by role |
| 10.10 | Sort by Status | Click "Status" header | Active users first, then by online status |
| 10.11 | Sort by Activity (descending by default) | Click "Activity (7d)" header | Most active users first |
| 10.12 | Sort by Last Active (descending by default) | Click "Last Active" header | Most recently active first |
| 10.13 | Sort indicator shows on active column | Sort by Name | Chevron icon appears on Name header; cyan colored |
| 10.14 | Sort indicator hidden on inactive columns | Sort by Name | Other columns show no indicator |
| 10.15 | Online status indicator (green dot) | User is online | Green dot next to avatar |
| 10.16 | Offline status indicator | User is offline | No green dot |
| 10.17 | Role badges display correctly | User with role "admin" | Role badge shown |
| 10.18 | Activity count (7 days) displayed | User has 42 requests in 7 days | Shows "42" |
| 10.19 | Last Active shows time ago | User active 2 hours ago | Shows "2h ago" |
| 10.20 | "View Details" button opens user modal | Click "View Details" for a user | Modal opens with loading spinner, then user details |

---

## 11. FRONTEND — USER DETAILS MODAL

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 11.1 | Modal opens with loading state | Click "View Details" | Modal appears with loading spinner |
| 11.2 | Modal populates with user data | Wait for load | All sections populated |
| 11.3 | Modal close button (X) works | Click X button | Modal closes; selectedUser state cleared |
| 11.4 | Basic Information section | View section | Shows User ID, Role, Status (Active/Inactive), Superuser flag, Created date, Last login |
| 11.5 | Activity Statistics section | View section | Shows Today, 7 days, 30 days, All Time request counts, Avg/day, Days Active |
| 11.6 | Performance Metrics: response time color-coded | Avg response <200ms | Green color |
| 11.7 | Performance Metrics: response time color-coded | Avg response >500ms | Red/orange color |
| 11.8 | Performance Metrics: error rate with visual bar | Error rate 15% | Progress bar at 15% |
| 11.9 | Engagement: activity trend "increasing" | trend="increasing" | TrendingUp icon; green color; percentage shown |
| 11.10 | Engagement: activity trend "decreasing" | trend="decreasing" | TrendingDown icon; red color |
| 11.11 | Engagement: activity trend "stable" | trend="stable" | Minus icon; yellow/neutral color |
| 11.12 | Engagement: activity rank display | Rank #3 of 50 | Shows "#3 of 50 users" |
| 11.13 | HTTP Methods donut chart renders | User has mixed methods | PieChart with GET, POST, PUT, DELETE, PATCH segments |
| 11.14 | HTTP Methods legend shows counts | 50 GET, 30 POST | Legend shows correct counts |
| 11.15 | Facility Information section (present when data exists) | User has facility_name | Shows Name, NPI, Phone, Address |
| 11.16 | Facility Information section (hidden when no data) | User has no facility info | Section hidden or shows "Not configured" |
| 11.17 | Current Session: Online status | User is online | Green "Online" badge; current page and IP shown |
| 11.18 | Current Session: Offline status | User is offline | Gray "Offline" badge; last seen timestamp |
| 11.19 | Security section: alert banner for critical/high events | User has unresolved critical events | Red alert banner displayed |
| 11.20 | Security section: no alert when clean | User has no security events | No alert banner |
| 11.21 | Security section: displays all counts | View section | unique IPs, login attempts, failed logins, rate limit violations, total events, unresolved count |
| 11.22 | Recent Security Events list | User has 5 events | Shows up to 10 with severity badge, type, status, timestamp |
| 11.23 | Resources section: conversations count | User has 8 conversations | Shows "8" |
| 11.24 | Resources section: resources_accessed breakdown | conversation: 10, lead: 5 | Shows each resource type with count |
| 11.25 | Most Used Endpoints with percentage bars | Top endpoint has 50% of traffic | Bar fills 50% |
| 11.26 | Recent IP Addresses grid | User has 5 IPs | Grid of 5 IPs with request count and last used |
| 11.27 | Devices & Browsers badges | User uses Chrome on Mac | "Chrome" and "Mac" badges displayed |
| 11.28 | Recent Conversations list | User has 3 conversations | Shows title, pinned/archived badges, message count, last update, message preview |
| 11.29 | Recent Conversations: pinned badge | Conversation is pinned | Shows "Pinned" badge |
| 11.30 | Recent Conversations: archived badge | Conversation is archived | Shows "Archived" badge |
| 11.31 | Recent Activity Log | User has activity | Shows method badge (GET/POST/PUT/DELETE), endpoint, resource type/id, status code (color-coded), response time, time ago |
| 11.32 | Status code color coding: 2xx green | Status 200 | Green text/badge |
| 11.33 | Status code color coding: 4xx yellow/orange | Status 404 | Yellow/orange text |
| 11.34 | Status code color coding: 5xx red | Status 500 | Red text |
| 11.35 | Error loading user details | API call fails | Error message displayed; modal may show error state |

---

## 12. FRONTEND — USAGE ANALYTICS TAB

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 12.1 | Summary stat cards display | View Analytics tab | Cards for: Total Requests, Unique Users, Error Rate, Avg Response Time |
| 12.2 | Period selector: 7 days | Select "7 days" | Data refreshes for 7-day period |
| 12.3 | Period selector: 14 days | Select "14 days" | Data refreshes for 14-day period |
| 12.4 | Period selector: 30 days | Select "30 days" | Data refreshes for 30-day period |
| 12.5 | Period selector: 90 days | Select "90 days" | Data refreshes for 90-day period |
| 12.6 | Daily Active Users area chart renders | Activity data exists | AreaChart with date on X-axis, count on Y-axis |
| 12.7 | Chart tooltip shows date and count | Hover over chart data point | Tooltip with date and user count |
| 12.8 | Top Endpoints bar chart renders | Multiple endpoints accessed | Horizontal BarChart showing top 8 endpoints |
| 12.9 | Top Endpoints table renders | Multiple endpoints | Table with endpoint name, request count, avg response time |
| 12.10 | Empty state for no analytics data | No activity in period | Shows appropriate empty/zero state |
| 12.11 | Loading state while fetching | Switch to Analytics tab | Loading spinner shown during API call |

---

## 13. FRONTEND — SECURITY EVENTS TAB

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 13.1 | Severity summary cards display | Security events exist | Cards for: Unresolved Critical, High, Medium, Low + Last 24h events |
| 13.2 | Critical card count correct | 2 unresolved critical events | Card shows "2" |
| 13.3 | Severity filter dropdown works | Select "Critical" from dropdown | Only critical events shown |
| 13.4 | Event type filter dropdown works | Select "Failed Login" | Only failed_login events shown |
| 13.5 | "Unresolved Only" checkbox works | Check the checkbox | `is_resolved=false` filter applied; only open events shown |
| 13.6 | Uncheck "Unresolved Only" | Uncheck | Shows both resolved and unresolved |
| 13.7 | Filters combine correctly | Select severity="High" + Unresolved Only | Only unresolved high-severity events |
| 13.8 | Events table: event type displayed | Event type "failed_login" | Shows "failed login" with icon |
| 13.9 | Events table: severity badge styling | Critical event | Red "Critical" badge |
| 13.10 | Events table: severity badge styling | High event | Red "High" badge (different shade) |
| 13.11 | Events table: severity badge styling | Medium event | Yellow "Medium" badge |
| 13.12 | Events table: severity badge styling | Low event | Default "Low" badge |
| 13.13 | Events table: IP address displayed | Event from "1.2.3.4" | Shows "1.2.3.4" |
| 13.14 | Events table: time displayed as "X ago" | Event 5 minutes ago | Shows "5m ago" |
| 13.15 | Events table: Open status badge | Unresolved event | "Open" badge shown |
| 13.16 | Events table: Resolved status badge | Resolved event | "Resolved" badge shown |
| 13.17 | Resolve button on unresolved event | Click "Resolve" button | API called; event moves to resolved; list refreshes |
| 13.18 | Resolve button not shown on resolved events | View resolved event | No resolve button |
| 13.19 | Error resolving event | API returns error | Error message displayed |
| 13.20 | Security summary refreshes after resolve | Resolve an event | Summary cards update (unresolved count decreases) |
| 13.21 | Empty state when no events | No security events in period | Shows appropriate empty message |
| 13.22 | Loading state while fetching | Switch to Security tab | Loading spinner during API call |

---

## 14. FRONTEND — NOTIFICATION BELL

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 14.1 | Bell icon shows badge with count | 3 unresolved critical + high events | Bell shows "3" badge |
| 14.2 | Badge shows "9+" when count > 9 | 12 unresolved critical + high | Badge shows "9+" |
| 14.3 | No badge when count is 0 | No unresolved critical/high events | No badge; normal bell icon |
| 14.4 | Bell pulses when alerts exist | Unresolved critical events exist | BellRing icon with `animate-pulse` |
| 14.5 | Bell is static when no alerts | No alerts | Regular Bell icon; no animation |
| 14.6 | Bell background changes: red when alerts | Alerts exist | Red-tinted background |
| 14.7 | Bell background: neutral when no alerts | No alerts | Navy/gray background |
| 14.8 | Click bell opens dropdown | Click bell icon | Notification dropdown appears |
| 14.9 | Click bell again closes dropdown | Click bell while open | Dropdown closes |
| 14.10 | Dropdown shows "Security Alerts" header | Open dropdown | Header with Shield icon and "Security Alerts" text |
| 14.11 | Dropdown shows unresolved count badge | 3 unresolved | Badge says "3 unresolved" |
| 14.12 | Dropdown shows recent alerts (max 5) | 8 alerts exist | Shows only 5 in dropdown |
| 14.13 | Each alert shows event type (formatted) | Event type "failed_login" | Displays "failed login" (underscores replaced with spaces) |
| 14.14 | Each alert shows severity badge | Critical alert | Red severity badge |
| 14.15 | Each alert shows description or IP fallback | Alert with description | Shows description; or "IP: 1.2.3.4" if no description |
| 14.16 | Each alert shows time ago | Alert from 5 min ago | Shows "5m ago" |
| 14.17 | Critical alert icon is red | Critical severity | Red AlertTriangle icon |
| 14.18 | High alert icon is orange | High severity | Orange AlertTriangle icon |
| 14.19 | Click alert navigates to Security tab | Click on an alert | `activeTab` changes to "security"; dropdown closes |
| 14.20 | "View all security events" link | Click link at bottom | Navigates to Security tab; dropdown closes |
| 14.21 | Empty state: "No critical alerts" | No critical/high events | CheckCircle icon; "No critical alerts" message; "All systems operating normally" |
| 14.22 | Auto-refresh every 60 seconds | Wait 60+ seconds | Security summary and recent alerts refresh automatically |
| 14.23 | "View all" link hidden when no alerts | No alerts | No footer link; just empty state |

---

## 15. FRONTEND — REFRESH & ERROR HANDLING

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 15.1 | Refresh button reloads current tab data | Click "Refresh" button | Current tab's data refreshes |
| 15.2 | Refresh button shows spinner while loading | Click refresh | RefreshCw icon spins (`animate-spin`) |
| 15.3 | Refresh button disabled while loading | Click refresh during load | Button is disabled; cannot click again |
| 15.4 | Error state displays error card | API call fails | Red error card with AlertTriangle icon, "Error Loading Data" heading, error message |
| 15.5 | "Try Again" button in error card | Click "Try Again" | Retries loading current tab data |
| 15.6 | Error clears on successful retry | Retry succeeds | Error card disappears; data displayed |
| 15.7 | Error clears when switching tabs | Error on Analytics; switch to Online | Error clears; new tab loads |

---

## 16. FRONTEND — API CLIENT (activityApi.ts)

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 16.1 | getAuthHeaders includes Bearer token | Token in localStorage | `Authorization: Bearer <token>` header set |
| 16.2 | getOnlineUsers calls correct endpoint | Invoke function | GET `/activity/online-users` with auth headers |
| 16.3 | getOnlineUserCount calls correct endpoint | Invoke function | GET `/activity/online-users/count` |
| 16.4 | getMyActivity passes days and limit as params | Call with `days=14, limit=25` | GET `/activity/my-activity?days=14&limit=25` |
| 16.5 | getMyActivity uses defaults | Call with no args | `days=7, limit=50` |
| 16.6 | getUserActivity includes userId in path | Call with `userId=42` | GET `/activity/user/42` |
| 16.7 | getActivityAnalytics passes days | Call with `days=90` | GET `/activity/analytics?days=90` |
| 16.8 | getDailyStats omits date param when undefined | Call without date | GET `/activity/analytics/daily-stats` (no params) |
| 16.9 | getDailyStats includes date when provided | Call with `date="2025-01-15"` | GET `/activity/analytics/daily-stats?date=2025-01-15` |
| 16.10 | getSecurityEvents passes all filters | Call with `{event_type: "failed_login", severity: "high", is_resolved: false, days: 30}` | GET with all params in query string |
| 16.11 | getSecurityEvents uses defaults | Call with `{}` | `days=7, limit=50, offset=0` |
| 16.12 | getSecuritySummary passes days | Call with `days=30` | GET `/activity/security-events/summary?days=30` |
| 16.13 | getUnresolvedEvents passes severity and limit | Call with `severity="critical", limit=10` | GET with both params |
| 16.14 | resolveSecurityEvent sends POST with body | Call with `eventId=5, {resolution_notes: "Fixed"}` | POST `/activity/security-events/5/resolve` with JSON body |
| 16.15 | getTopOffendingIPs passes days and limit | Call with `days=30, limit=5` | GET with both params |
| 16.16 | unblockIP sends POST with ip_address as query param | Call with `ipAddress="1.2.3.4"` | POST `/activity/security-events/unblock-ip?ip_address=1.2.3.4` with null body |
| 16.17 | getAllUsers calls correct endpoint | Invoke function | GET `/activity/users` |
| 16.18 | getUserDetails includes userId in path | Call with `userId=42` | GET `/activity/user/42/details` |

### 16.19 React Query Keys

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 16.19.1 | activityQueryKeys.onlineUsers | Check value | `['activity', 'online-users']` |
| 16.19.2 | activityQueryKeys.onlineUserCount | Check value | `['activity', 'online-count']` |
| 16.19.3 | activityQueryKeys.myActivity(7) | Check value | `['activity', 'my-activity', 7]` |
| 16.19.4 | activityQueryKeys.userActivity(42, 7) | Check value | `['activity', 'user', 42, 7]` |
| 16.19.5 | activityQueryKeys.analytics(30) | Check value | `['activity', 'analytics', 30]` |
| 16.19.6 | activityQueryKeys.dailyStats("2025-01-15") | Check value | `['activity', 'daily-stats', '2025-01-15']` |
| 16.19.7 | activityQueryKeys.securityEvents(filters) | Check value | `['activity', 'security-events', <filters>]` |
| 16.19.8 | activityQueryKeys.securitySummary(7) | Check value | `['activity', 'security-summary', 7]` |
| 16.19.9 | activityQueryKeys.unresolvedEvents("critical") | Check value | `['activity', 'unresolved', 'critical']` |
| 16.19.10 | activityQueryKeys.topIPs(7) | Check value | `['activity', 'top-ips', 7]` |
| 16.19.11 | activityQueryKeys.allUsers | Check value | `['activity', 'all-users']` |
| 16.19.12 | activityQueryKeys.userDetails(42) | Check value | `['activity', 'user-details', 42]` |

---

## 17. FRONTEND — TYPESCRIPT TYPE SAFETY

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 17.1 | OnlineUser interface matches backend | Compare TS type with API response | All fields present with correct types |
| 17.2 | ActivityRecord interface matches backend | Compare TS type with ActivityRecordResponse | All fields match |
| 17.3 | ActivityAnalytics interface matches backend | Compare with ActivityAnalyticsResponse | All fields match |
| 17.4 | SecurityEvent interface matches backend | Compare with SecurityEventResponse | All fields match; metadata alias handled |
| 17.5 | SecuritySummary interface matches backend | Compare with SecuritySummaryResponse | All fields match |
| 17.6 | UserDetailedProfile interface matches backend | Compare with UserDetailedProfileResponse | All 60+ fields present and typed correctly |
| 17.7 | AllUsersListItem interface matches backend | Compare with AllUsersListResponse | All fields match |
| 17.8 | SecurityEventType union covers all backend enum values | Compare TS type with SecurityEventType enum | All 8 values covered |
| 17.9 | SecuritySeverity union covers all backend enum values | Compare TS type with EventSeverity enum | All 4 values covered |

---

## 18. MULTI-TENANCY & ORGANIZATION SCOPING

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 18.1 | Online users scoped to org | Users online in org-A and org-B; admin of org-A calls /online-users | Only org-A users returned |
| 18.2 | User details scoped to org | Admin of org-A requests details for org-B user | 404 Not Found |
| 18.3 | All users scoped to org | Admin calls /users | Only org members returned |
| 18.4 | Security events scoped to org | Events in both orgs | Only current org's events returned |
| 18.5 | Security summary scoped to org | Events in both orgs | Summary counts only current org |
| 18.6 | Unresolved events scoped to org | Unresolved events in both orgs | Only current org |
| 18.7 | Resolve event enforces org scope | Admin of org-A tries to resolve org-B's event | 404 |
| 18.8 | Top offending IPs scoped to org | Events in both orgs | Only current org's IPs |
| 18.9 | Unblock IP creates event in correct org | Admin unblocks IP | admin_action event has correct organization_id |

---

## 19. REDIS GRACEFUL DEGRADATION

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 19.1 | App starts when Redis unavailable | Start app with Redis down | App starts; warning logged; presence/rate limiting disabled |
| 19.2 | Presence returns empty when Redis down | Call get_online_users() with Redis down | Returns `[]` (no crash) |
| 19.3 | Rate limiting fails open when Redis down | Make request with Redis down | Request allowed through (not blocked) |
| 19.4 | IP blocking fails open when Redis down | Request from any IP with Redis down | Not blocked |
| 19.5 | Daily stats return zeros when Redis down | Call get_daily_stats() with Redis down | Returns zeros |
| 19.6 | Activity queuing silently fails | Make request with Redis down | Request completes; activity not queued; warning logged |
| 19.7 | Redis auth fallback to localhost | Redis requires auth but wrong password | Falls back to `localhost:6379` without password |

---

## 20. EDGE CASES & ERROR HANDLING

| # | Test | Steps | Expected Result |
|---|------|-------|-----------------|
| 20.1 | formatTimeAgo: "Just now" for < 1 min | Event created 30 seconds ago | Shows "Just now" |
| 20.2 | formatTimeAgo: minutes format | Event 5 min ago | Shows "5m ago" |
| 20.3 | formatTimeAgo: hours format | Event 3 hours ago | Shows "3h ago" |
| 20.4 | formatTimeAgo: days format | Event 2 days ago | Shows "2d ago" |
| 20.5 | Very long endpoint names | Activity with 255-char endpoint | Displayed without breaking layout |
| 20.6 | User with no activity at all | View details for brand new user | All stats show 0/null; no crash |
| 20.7 | User with no conversations | View details | conversations_count=0; recent_conversations=[] |
| 20.8 | User with no security events | View details | All security counts 0; recent_security_events=[] |
| 20.9 | Concurrent requests handled | Multiple tabs open; all refreshing | No race conditions; data consistent |
| 20.10 | Browser tab visibility | Switch away from tab and back | Auto-refresh resumes correctly |
| 20.11 | Rapid tab switching | Click between tabs quickly | No duplicate API calls or stale data |
| 20.12 | Large dataset performance | 10,000+ activity records; 1,000+ security events | Dashboard loads within reasonable time; pagination works |
| 20.13 | Special characters in search | Search "O'Brien" or "<script>" | No XSS; search works correctly |
| 20.14 | Null full_name in user list | User has no name set | Email displayed as fallback |
| 20.15 | Last message preview null | Conversation with 0 messages | last_message_preview=null; no crash |
| 20.16 | Activity trend with zero previous period | New user, 10 requests this week, 0 last week | trend="increasing", trend_percent=100.0 |
| 20.17 | Avg response time null when all requests lack timing | No response_time_ms data | avg_response_time_ms=null |
| 20.18 | Error rate 0 when no requests | User with 0 requests in 30 days | error_rate_percent=0.0 |
| 20.19 | Notification dropdown click-outside close | Open notification; click elsewhere on page | Dropdown closes |

---

**Total Tests: 350+**

**Test Coverage Areas:**
- Database Models & Indexes: 35 tests
- Activity Service (Redis + PostgreSQL): 40 tests
- Security Service (Redis + PostgreSQL): 38 tests
- Middleware: 35 tests
- API Endpoints (14 endpoints): 80+ tests
- Celery Background Tasks: 25 tests
- Frontend Routing & Access Control: 7 tests
- Frontend Tab Navigation: 11 tests
- Frontend Online Users Tab: 12 tests
- Frontend All Users Tab: 20 tests
- Frontend User Details Modal: 35 tests
- Frontend Usage Analytics Tab: 11 tests
- Frontend Security Events Tab: 22 tests
- Frontend Notification Bell: 23 tests
- Frontend Refresh & Error Handling: 7 tests
- Frontend API Client: 30 tests
- TypeScript Type Safety: 9 tests
- Multi-Tenancy: 9 tests
- Redis Graceful Degradation: 7 tests
- Edge Cases: 19 tests
