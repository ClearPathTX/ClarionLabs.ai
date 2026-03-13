# AI Analyst - Issues & Fixes Log

> **Started:** 2026-02-13
> **Test Source:** [AiTest1.md](AiTest1.md)

---

## Issue #1: AI Analyst completely broken — deprecated Anthropic model

**Discovered:** Q1 — before any question could be answered
**Severity:** CRITICAL (entire AI Analyst is non-functional)
**Endpoint:** `POST /llm/insights/smart` and `POST /llm/insights`

### Problem
Production API returns HTTP 500 on every AI analyst request:
```
Error generating insight: Error code: 404 - {'type': 'error', 'error': {'type': 'not_found_error', 'message': 'model: claude-3-5-sonnet-20241022'}}
```

The model `claude-3-5-sonnet-20241022` has been retired by Anthropic and no longer exists.

### Root Cause
- The `.env` in the repo has `ANTHROPIC_MODEL=claude-sonnet-4-5-20250929` (correct)
- But the **production server's .env** still has the old model, OR the config.py default (`claude-3-5-sonnet-20241022` at line ~65 of `app/core/config.py`) is being used because the env var isn't being picked up on production
- The config.py default fallback is: `os.getenv("ANTHROPIC_MODEL", "claude-3-5-sonnet-20241022")` — this outdated default is the likely culprit

### Fix Required
1. **Immediate (production):** SSH into production server and update `.env` to set `ANTHROPIC_MODEL=claude-sonnet-4-5-20250929`, then redeploy
2. **Code fix:** Update the default fallback in `app/core/config.py` from `claude-3-5-sonnet-20241022` to `claude-sonnet-4-5-20250929` so this doesn't happen again if the env var is missing
3. **Redeploy** to ECS Fargate after fix

### Status: BLOCKING — cannot proceed with any test questions until this is fixed

---

## Issue #2: Mac Mini Fleet — Devices 3 & 4 Down + Remote Command System

**Discovered:** February 16, 2026
**Severity:** HIGH (2 of 5 iMessage devices completely non-functional)
**Affected Devices:** Device 3 (FL - West Palm Beach), Device 4 (NY - Manhattan)

### Problem

Devices 3 and 4 had been failing **all outbound iMessages** since **February 14, 2026 at 18:21 UTC**. Every send attempt returned:

```
AppleScript execution timed out (30s)
```

- **Device 3:** 1,891 failed messages (was working before — sent 64 on Feb 11-12)
- **Device 4:** 751 failed messages (never successfully sent a single message)
- **Total:** 2,642 undelivered messages
- **Root cause:** Messages.app was frozen/hung on both devices
- Agents were still running (heartbeats every 15s), but AppleScript calls to Messages.app timed out
- SSH was unreachable to all devices from outside the local network

### Immediate Fix (Completed)

1. **Disabled broken devices** in production DB to stop routing messages to them:
   ```sql
   UPDATE mac_mini_devices SET is_active = false, is_healthy = false WHERE id IN (3, 4);
   ```

2. **Physical fix — Device 4 (NY - Manhattan):** Physically accessed device, restarted Messages.app, test send confirmed working, re-enabled in DB.

3. **Physical fix — Device 3 (FL - West Palm Beach):** Same process, confirmed working, re-enabled in DB.

4. **Result: All 5 devices ONLINE:**

   | ID | Device | Phone | Status |
   |----|--------|-------|--------|
   | 1 | IL - Chicago | +13128054995 | ONLINE |
   | 2 | CA - Los Angeles | +14245222712 | ONLINE |
   | 3 | FL - West Palm Beach | +15619369640 | ONLINE (fixed) |
   | 4 | NY - Manhattan | +19175651372 | ONLINE (fixed) |
   | 5 | FL - West Palm Beach 2 | +15619385869 | ONLINE |

### Long-Term Fix: Remote Command System (Code Complete, Deployment Pending)

Built a remote command system so this can be fixed without physical access in the future. The system piggybacks on the existing agent polling architecture (~15s cycles).

**How it works:**
1. Admin creates a command via `POST /device/commands` (e.g., restart Messages.app)
2. Agent on target device picks it up via `GET /device/commands/{device_id}`
3. Agent executes and reports result via `POST /device/command-result`
4. Backend updates status; auto re-enables device after successful restart

**Supported commands:**
- `restart_messages_app` — Quit + relaunch Messages.app, verify with pgrep, auto re-enable device
- `reboot` — Reboot the Mac Mini via System Events
- `run_diagnostic` — Returns Messages.app status, disk space, uptime, chat.db info, AppleScript health

**Files modified:**
- `app/models/sqlalchemy_models.py` — Added `MacMiniCommand` model
- `app/routes/device_api.py` — Added 3 new endpoints
- `scripts/mac-mini/mac_mini_agent.py` — Added `step_poll_commands()` + command execution
- `alembic/versions/046_add_mac_mini_commands.py` — New migration for `mac_mini_commands` table

### Deployment Steps (PENDING)

All steps must happen together — backend + agent in one shot.

**Step 1: Commit & push**
```bash
git add app/models/sqlalchemy_models.py app/routes/device_api.py scripts/mac-mini/mac_mini_agent.py alembic/versions/046_add_mac_mini_commands.py
git commit -m "feat: Add remote command system for Mac Mini fleet"
git push origin main
```

**Step 2: Deploy backend to ECS**
GitHub Actions → "Deploy to ECS" → Run workflow → Environment: production, Services: backend

**Step 3: Run migration**
```bash
alembic upgrade head
```
This creates the `mac_mini_commands` table.

**Step 4: Deploy updated agent to all 5 Mac Minis**
SSH is currently down to all devices, so this requires physical access.

On each device:
```bash
# Stop current agent
launchctl unload ~/Library/LaunchAgents/com.clarionlabs.mac-mini-agent.plist

# Back up and replace agent file
cp ~/mac_mini_agent.py ~/mac_mini_agent.py.bak
# (copy updated mac_mini_agent.py from repo to device)

# Restart agent
launchctl load ~/Library/LaunchAgents/com.clarionlabs.mac-mini-agent.plist

# Verify
ps aux | grep mac_mini_agent
```

Device SSH users: Device 1 = `johnsmith`, Device 2 = `jimsmith`, Device 3 = `bobsmith`, Device 4 = `dansmith`, Device 5 = `smith`

**Step 5: Verify**
```bash
curl -X POST https://www.clarionlabs.ai/api/v1/device/commands \
  -H "X-Device-Key: <SECRET_KEY from .env>" \
  -H "Content-Type: application/json" \
  -d '{"device_id": 1, "command_type": "run_diagnostic"}'
```
Wait ~15s, then check result in DB.

### Still Pending

- [ ] Commit & push the 4 changed files
- [ ] Deploy backend to ECS
- [ ] Run migration (create `mac_mini_commands` table)
- [ ] Deploy updated agent to all 5 Mac Minis (physical access needed)
- [ ] 2,642 failed messages on Devices 3 & 4 remain undelivered (skipped for now)

### Status: CODE COMPLETE — awaiting deployment

---
