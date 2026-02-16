#!/usr/bin/env python3
"""
Mac Mini Agent - ClarionLabs iMessage Bridge

Lightweight daemon that runs on each Mac Mini in the iMessage fleet.
Communicates with the ClarionLabs backend via HTTPS instead of SSH tunnels.

Main loop (every POLL_INTERVAL seconds):
  1. Read chat.db for new inbound messages → POST /device/inbound-messages
  2. Poll outbound queue → GET /device/outbound-queue/{device_id}
  3. Send queued messages via AppleScript → POST /device/send-result
  4. Report health → POST /device/heartbeat

Configuration (environment variables or config file):
  CLARION_API_URL       - Backend URL (default: https://www.clarionlabs.ai)
  CLARION_DEVICE_KEY    - Shared API key for authentication
  CLARION_DEVICE_ID     - This device's ID (1-4)
  POLL_INTERVAL         - Seconds between cycles (default: 15)
  CHAT_DB_PATH          - Path to chat.db mirror (default: ~/chat_db_mirror/chat.db)
  APPLESCRIPT_PATH      - Path to send_message.scpt (default: ~/Phone farm/send_message.scpt)

Dependencies:
  - Python 3 (pre-installed on macOS)
  - requests (pip3 install requests)
  - sqlite3 (built-in)
"""

import json
import logging
import os
import shutil
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

try:
    import requests
except ImportError:
    print("ERROR: 'requests' library required. Install with: pip3 install requests")
    sys.exit(1)

# --- Configuration ---

CONFIG_FILE = os.path.expanduser("~/.clarion_agent.json")

def load_config():
    """Load config from environment variables, falling back to config file."""
    config = {}

    # Try config file first
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE) as f:
                config = json.load(f)
        except Exception:
            pass

    # Environment variables override config file
    return {
        "api_url": os.environ.get("CLARION_API_URL", config.get("api_url", "https://www.clarionlabs.ai")),
        "device_key": os.environ.get("CLARION_DEVICE_KEY", config.get("device_key", "")),
        "device_id": int(os.environ.get("CLARION_DEVICE_ID", config.get("device_id", "1"))),
        "poll_interval": int(os.environ.get("POLL_INTERVAL", config.get("poll_interval", "15"))),
        "chat_db_path": os.environ.get("CHAT_DB_PATH", config.get("chat_db_path", os.path.expanduser("~/chat_db_mirror/chat.db"))),
        "applescript_path": os.environ.get("APPLESCRIPT_PATH", config.get("applescript_path", os.path.expanduser("~/Phone farm/send_message.scpt"))),
    }


# --- Logging ---

LOG_DIR = os.path.expanduser("~/Library/Logs/ClarionAgent")
os.makedirs(LOG_DIR, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(os.path.join(LOG_DIR, "agent.log")),
        logging.StreamHandler(),
    ],
)
logger = logging.getLogger("mac_mini_agent")


# --- State tracking ---

# Track the last rowid we've seen to avoid re-posting old messages
last_seen_rowid_file = os.path.expanduser("~/.clarion_agent_last_rowid")


def get_last_seen_rowid() -> int:
    """Load the last processed message rowid from disk."""
    try:
        if os.path.exists(last_seen_rowid_file):
            with open(last_seen_rowid_file) as f:
                return int(f.read().strip())
    except (ValueError, IOError):
        pass
    return 0


def save_last_seen_rowid(rowid: int):
    """Persist the last processed message rowid to disk."""
    try:
        with open(last_seen_rowid_file, "w") as f:
            f.write(str(rowid))
    except IOError as e:
        logger.warning(f"Could not save last seen rowid: {e}")


# --- Chat.db reading ---

def read_new_inbound_messages(db_path: str, since_rowid: int) -> list:
    """
    Read new inbound messages from the Messages chat.db mirror.

    Args:
        db_path: Path to the chat.db file (or mirror)
        since_rowid: Only return messages with ROWID > this value

    Returns:
        List of dicts: {rowid, text, phone_number, apple_timestamp}
    """
    if not os.path.exists(db_path):
        logger.warning(f"chat.db not found at {db_path}")
        return []

    messages = []
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        cursor = conn.cursor()

        cursor.execute("""
            SELECT
                message.ROWID,
                message.text,
                message.date,
                handle.id as phone_number,
                message.is_from_me
            FROM message
            JOIN handle ON message.handle_id = handle.ROWID
            WHERE
                message.ROWID > ?
                AND message.is_from_me = 0
                AND handle.id NOT LIKE '%@%'
                AND message.text IS NOT NULL
                AND message.text != ''
            ORDER BY message.ROWID ASC
            LIMIT 100
        """, (since_rowid,))

        for row in cursor.fetchall():
            messages.append({
                "rowid": row[0],
                "text": row[1],
                "phone_number": row[3],
                "apple_timestamp": row[2],
            })

        conn.close()
    except sqlite3.OperationalError as e:
        # Database may be locked by the mirror copy process
        logger.warning(f"chat.db read error (may be locked): {e}")
    except Exception as e:
        logger.error(f"Error reading chat.db: {e}")

    return messages


# --- AppleScript execution ---

def send_via_applescript(script_path: str, phone_number: str, content: str) -> tuple:
    """
    Send a message using AppleScript.

    Args:
        script_path: Path to send_message.scpt
        phone_number: Recipient phone number
        content: Message text

    Returns:
        (success: bool, error: str or None)
    """
    try:
        result = subprocess.run(
            ["osascript", script_path, phone_number, content],
            capture_output=True,
            text=True,
            timeout=30,
        )

        if result.returncode == 0:
            return True, None
        else:
            error = result.stderr.strip() or f"Exit code {result.returncode}"
            return False, error

    except subprocess.TimeoutExpired:
        return False, "AppleScript execution timed out (30s)"
    except FileNotFoundError:
        return False, f"AppleScript not found at {script_path}"
    except Exception as e:
        return False, str(e)


# --- API communication ---

def api_request(config: dict, method: str, path: str, json_data=None):
    """Make an authenticated request to the backend API."""
    url = f"{config['api_url']}{path}"
    headers = {"X-Device-Key": config["device_key"]}

    try:
        if method == "GET":
            resp = requests.get(url, headers=headers, timeout=15)
        else:
            resp = requests.post(url, headers=headers, json=json_data, timeout=15)

        resp.raise_for_status()
        return resp.json()
    except requests.exceptions.ConnectionError:
        logger.warning(f"Cannot reach API at {config['api_url']}")
        return None
    except requests.exceptions.Timeout:
        logger.warning(f"API request timed out: {method} {path}")
        return None
    except requests.exceptions.HTTPError as e:
        logger.error(f"API error {e.response.status_code}: {e.response.text[:200]}")
        return None
    except Exception as e:
        logger.error(f"API request failed: {e}")
        return None


# --- Main loop steps ---

def step_push_inbound(config: dict):
    """Step 1: Read chat.db for new messages and push to backend."""
    last_rowid = get_last_seen_rowid()
    messages = read_new_inbound_messages(config["chat_db_path"], last_rowid)

    if not messages:
        return

    logger.info(f"Found {len(messages)} new inbound messages (after rowid {last_rowid})")

    payload = {
        "device_id": config["device_id"],
        "messages": [
            {
                "phone_number": m["phone_number"],
                "text": m["text"],
                "apple_timestamp": m["apple_timestamp"],
                "rowid": m["rowid"],
            }
            for m in messages
        ],
    }

    result = api_request(config, "POST", "/device/inbound-messages", payload)

    if result is not None:
        # Update last seen rowid to highest in batch
        max_rowid = max(m["rowid"] for m in messages)
        save_last_seen_rowid(max_rowid)
        logger.info(f"Pushed {result.get('received', 0)} messages, {result.get('duplicates', 0)} duplicates")
    else:
        logger.warning("Failed to push inbound messages, will retry next cycle")


def step_process_outbound(config: dict):
    """Step 2: Poll outbound queue and send via AppleScript."""
    device_id = config["device_id"]
    queue = api_request(config, "GET", f"/device/outbound-queue/{device_id}")

    if queue is None or len(queue) == 0:
        return

    logger.info(f"Processing {len(queue)} outbound messages")

    for msg in queue:
        message_id = msg["message_id"]
        phone = msg["phone_number"]
        content = msg["content"]

        logger.info(f"Sending message {message_id} to {phone}")
        success, error = send_via_applescript(config["applescript_path"], phone, content)

        # Report result back to backend
        result_payload = {
            "message_id": message_id,
            "success": success,
            "provider_id": f"applescript_{device_id}_{int(time.time())}",
            "error": error,
        }
        api_request(config, "POST", "/device/send-result", result_payload)

        if success:
            logger.info(f"Message {message_id} sent successfully to {phone}")
        else:
            logger.warning(f"Message {message_id} failed: {error}")

        # Brief pause between sends to avoid rate limiting
        time.sleep(1)


def step_poll_commands(config: dict):
    """Step 3: Poll for and execute remote commands from backend."""
    device_id = config["device_id"]
    commands = api_request(config, "GET", f"/device/commands/{device_id}")

    if not commands:
        return

    logger.info(f"Received {len(commands)} remote command(s)")

    for cmd in commands:
        cmd_id = cmd["id"]
        cmd_type = cmd["command_type"]
        logger.info(f"Executing command {cmd_id}: {cmd_type}")

        success, result, error = _execute_command(cmd_type, cmd.get("payload"))

        result_payload = {
            "command_id": cmd_id,
            "success": success,
            "result": result,
            "error": error,
        }
        api_request(config, "POST", "/device/command-result", result_payload)

        if success:
            logger.info(f"Command {cmd_id} ({cmd_type}) completed successfully")
        else:
            logger.warning(f"Command {cmd_id} ({cmd_type}) failed: {error}")


def _execute_command(command_type: str, payload: dict = None) -> tuple:
    """
    Execute a remote command on this device.

    Returns:
        (success: bool, result: dict or None, error: str or None)
    """
    if command_type == "restart_messages_app":
        return _cmd_restart_messages()
    elif command_type == "reboot":
        return _cmd_reboot()
    elif command_type == "run_diagnostic":
        return _cmd_run_diagnostic()
    else:
        return False, None, f"Unknown command type: {command_type}"


def _cmd_restart_messages() -> tuple:
    """Quit Messages.app, wait, relaunch, and verify."""
    try:
        # Quit Messages.app
        subprocess.run(
            ["osascript", "-e", 'quit app "Messages"'],
            capture_output=True, timeout=10,
        )
        logger.info("Messages.app quit signal sent, waiting 5s...")
        time.sleep(5)

        # Relaunch Messages.app
        subprocess.run(
            ["open", "-a", "Messages"],
            capture_output=True, timeout=10,
        )
        time.sleep(3)

        # Verify it's running
        check = subprocess.run(
            ["pgrep", "-x", "Messages"],
            capture_output=True, timeout=5,
        )
        is_running = check.returncode == 0

        if is_running:
            return True, {"messages_app_running": True}, None
        else:
            return False, {"messages_app_running": False}, "Messages.app failed to restart"

    except Exception as e:
        return False, None, str(e)


def _cmd_reboot() -> tuple:
    """Reboot the Mac Mini."""
    try:
        logger.warning("REBOOT command received - rebooting in 5 seconds")
        subprocess.Popen(
            ["osascript", "-e", 'tell app "System Events" to restart'],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        return True, {"rebooting": True}, None
    except Exception as e:
        return False, None, str(e)


def _cmd_run_diagnostic() -> tuple:
    """Collect diagnostic info about this device."""
    try:
        diag = {}

        # Messages.app status
        check = subprocess.run(["pgrep", "-x", "Messages"], capture_output=True, timeout=5)
        diag["messages_app_running"] = check.returncode == 0

        # Disk space
        usage = shutil.disk_usage("/")
        diag["disk_free_gb"] = round(usage.free / (1024 ** 3), 1)
        diag["disk_total_gb"] = round(usage.total / (1024 ** 3), 1)

        # Uptime
        uptime_result = subprocess.run(["uptime"], capture_output=True, text=True, timeout=5)
        diag["uptime"] = uptime_result.stdout.strip() if uptime_result.returncode == 0 else "unknown"

        # chat.db accessible
        chat_db = os.path.expanduser("~/chat_db_mirror/chat.db")
        diag["chat_db_exists"] = os.path.exists(chat_db)
        if diag["chat_db_exists"]:
            diag["chat_db_size_mb"] = round(os.path.getsize(chat_db) / (1024 * 1024), 1)

        # AppleScript test (quick echo)
        try:
            test = subprocess.run(
                ["osascript", "-e", 'return "ok"'],
                capture_output=True, text=True, timeout=10,
            )
            diag["applescript_working"] = test.returncode == 0 and "ok" in test.stdout
        except Exception:
            diag["applescript_working"] = False

        return True, diag, None

    except Exception as e:
        return False, None, str(e)


def step_heartbeat(config: dict):
    """Step 4: Report device health to backend."""
    # Check if Messages.app is running
    try:
        result = subprocess.run(
            ["pgrep", "-x", "Messages"],
            capture_output=True,
            timeout=5,
        )
        messages_running = result.returncode == 0
    except Exception:
        messages_running = False

    # Check disk space
    disk_free_gb = None
    try:
        usage = shutil.disk_usage("/")
        disk_free_gb = round(usage.free / (1024 ** 3), 1)
    except Exception:
        pass

    payload = {
        "device_id": config["device_id"],
        "messages_app_running": messages_running,
        "disk_free_gb": disk_free_gb,
    }

    api_request(config, "POST", "/device/heartbeat", payload)


# --- Entry point ---

def main():
    config = load_config()

    if not config["device_key"]:
        logger.error("CLARION_DEVICE_KEY not set. Set it via environment variable or ~/.clarion_agent.json")
        sys.exit(1)

    logger.info(
        f"ClarionLabs Mac Mini Agent starting\n"
        f"  Device ID:    {config['device_id']}\n"
        f"  API URL:      {config['api_url']}\n"
        f"  Poll interval: {config['poll_interval']}s\n"
        f"  chat.db path: {config['chat_db_path']}\n"
        f"  Script path:  {config['applescript_path']}"
    )

    cycle = 0
    while True:
        try:
            cycle += 1

            # Step 1: Push inbound messages
            step_push_inbound(config)

            # Step 2: Process outbound queue
            step_process_outbound(config)

            # Step 3: Poll and execute remote commands
            step_poll_commands(config)

            # Step 4: Heartbeat (every cycle)
            step_heartbeat(config)

        except KeyboardInterrupt:
            logger.info("Agent stopped by user")
            break
        except Exception as e:
            logger.error(f"Unexpected error in cycle {cycle}: {e}", exc_info=True)

        time.sleep(config["poll_interval"])


if __name__ == "__main__":
    main()
