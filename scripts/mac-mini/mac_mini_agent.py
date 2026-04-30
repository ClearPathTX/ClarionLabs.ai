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
  CLARION_API_URL       - Backend URL (default: https://api.clarionlabs.ai)
  CLARION_DEVICE_KEY    - Shared API key for authentication
  CLARION_DEVICE_ID     - This device's ID (1-4)
  POLL_INTERVAL         - Seconds between cycles (default: 15)
  CHAT_DB_PATH          - Path to chat.db mirror (default: ~/chat_db_mirror/chat.db)
  LIVE_CHAT_DB_PATH     - Path to live Messages chat.db (default: ~/Library/Messages/chat.db)
  APPLESCRIPT_PATH      - Path to send_message.scpt (default: ~/Phone farm/send_message.scpt)

Dependencies:
  - Python 3 (pre-installed on macOS) — no third-party packages required
  - sqlite3, urllib, ssl (all built-in)
"""

import json
import logging
import os
import shutil
import sqlite3
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta
from logging.handlers import RotatingFileHandler
from pathlib import Path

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
        "api_url": os.environ.get("CLARION_API_URL", config.get("api_url", "https://api.clarionlabs.ai")),
        "device_key": os.environ.get("CLARION_DEVICE_KEY", config.get("device_key", "")),
        "device_id": int(os.environ.get("CLARION_DEVICE_ID", config.get("device_id", "1"))),
        "poll_interval": int(os.environ.get("POLL_INTERVAL", config.get("poll_interval", "15"))),
        "chat_db_path": os.environ.get("CHAT_DB_PATH", config.get("chat_db_path", os.path.expanduser("~/chat_db_mirror/chat.db"))),
        "live_chat_db_path": os.environ.get("LIVE_CHAT_DB_PATH", config.get("live_chat_db_path", os.path.expanduser("~/Library/Messages/chat.db"))),
        "applescript_path": os.environ.get("APPLESCRIPT_PATH", config.get("applescript_path", os.path.expanduser("~/Phone farm/send_message.scpt"))),
    }


# --- Logging ---

LOG_DIR = os.path.expanduser("~/Library/Logs/ClarionAgent")
os.makedirs(LOG_DIR, exist_ok=True)

# Rotate at 10 MB, keep 5 backups — prevents unbounded growth and stale FDs
_file_handler = RotatingFileHandler(
    os.path.join(LOG_DIR, "agent.log"),
    maxBytes=10 * 1024 * 1024,
    backupCount=5,
)
_file_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))

_stream_handler = logging.StreamHandler()
_stream_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))

logging.basicConfig(level=logging.INFO, handlers=[_file_handler, _stream_handler])
logger = logging.getLogger("mac_mini_agent")


# --- Single-instance lock ---

LOCK_FILE = os.path.expanduser("~/.clarion_agent.lock")


def acquire_lock():
    """
    Write a PID lock file and exit if another live instance is already running.

    Prevents the launchd restart from spawning a second agent alongside a
    zombie/stuck one. Stale lock files (process no longer exists) are silently
    overwritten.
    """
    if os.path.exists(LOCK_FILE):
        try:
            with open(LOCK_FILE) as f:
                existing_pid = int(f.read().strip())
            os.kill(existing_pid, 0)  # signal 0 = check existence only
            # Process is alive → another instance is running
            logger.error(
                f"Another agent instance is already running (PID {existing_pid}). "
                "Exiting to avoid duplicate. If this is a stale lock, delete "
                f"{LOCK_FILE} and restart."
            )
            sys.exit(1)
        except (ValueError, ProcessLookupError, PermissionError):
            pass  # Stale lock — process is gone; overwrite it


    with open(LOCK_FILE, "w") as f:
        f.write(str(os.getpid()))


def release_lock():
    """Remove the PID lock file on clean shutdown."""
    try:
        if os.path.exists(LOCK_FILE):
            os.unlink(LOCK_FILE)
    except OSError:
        pass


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


# --- Chat.db mirror refresh ---

def refresh_chat_db_mirror(live_db_path: str, mirror_path: str) -> bool:
    """
    Copy the live Messages chat.db to the mirror using Python's shutil.
    Python inherits the FDA (Full Disk Access) grant from the user's Aqua session,
    so this works where /bin/bash-based cron jobs fail under macOS TCC restrictions.

    Uses an atomic tmp-then-rename pattern to avoid partial reads by the SQLite open.
    Returns True if the mirror was refreshed, False if the copy failed.
    """
    if not os.path.exists(live_db_path):
        logger.debug(f"Live chat.db not found at {live_db_path}, skipping mirror refresh")
        return False
    try:
        mirror_dir = os.path.dirname(mirror_path)
        os.makedirs(mirror_dir, exist_ok=True)
        tmp_path = mirror_path + ".tmp"
        shutil.copy2(live_db_path, tmp_path)
        os.replace(tmp_path, mirror_path)
        return True
    except Exception as e:
        logger.debug(f"chat.db mirror refresh failed (will use existing mirror): {e}")
        return False


# --- Chat.db reading ---

def read_new_inbound_messages(db_path: str, since_rowid: int) -> list:
    """
    Read new inbound messages from the Messages chat.db mirror.
    Includes image/video attachments from the attachment table.

    Args:
        db_path: Path to the chat.db file (or mirror)
        since_rowid: Only return messages with ROWID > this value

    Returns:
        List of dicts: {rowid, text, phone_number, apple_timestamp, attachment_paths}
    """
    if not os.path.exists(db_path):
        logger.warning(f"chat.db not found at {db_path}")
        return []

    messages = []
    try:
        # Open strategy (in order of preference):
        #
        # 1. immutable=1  — tells SQLite the db won't change; skips ALL -shm/-wal
        #    coordination. Perfect for reading a point-in-time mirror copy. No
        #    files are created in the mirror directory. Works in launchd contexts
        #    where mmap on the -shm file is restricted.
        #
        # 2. mode=ro      — read-only URI mode; still creates the -shm file for
        #    WAL coordination. Falls through if the mmap-based shm creation fails.
        #
        # 3. Regular mode — last resort; may do WAL recovery / checkpoint writes
        #    to the mirror db, which is acceptable for our read-only use case.
        conn = None
        for uri_flag in (
            f"file:{db_path}?immutable=1",
            f"file:{db_path}?mode=ro",
            None,  # regular mode
        ):
            try:
                if uri_flag is not None:
                    conn = sqlite3.connect(uri_flag, uri=True, timeout=5)
                else:
                    conn = sqlite3.connect(db_path, timeout=5)
                break  # success
            except sqlite3.OperationalError as e:
                logger.debug(f"chat.db open failed ({uri_flag or 'regular'}): {e}")
                continue

        if conn is None:
            logger.warning(f"chat.db read error: all open strategies failed for {db_path}")
            return []

        cursor = conn.cursor()

        # Get messages — include those with attachments even if text is empty
        cursor.execute("""
            SELECT
                message.ROWID,
                message.text,
                message.date,
                handle.id as phone_number,
                message.is_from_me,
                message.cache_has_attachments
            FROM message
            JOIN handle ON message.handle_id = handle.ROWID
            WHERE
                message.ROWID > ?
                AND message.is_from_me = 0
                AND handle.id NOT LIKE '%@%'
                AND (
                    (message.text IS NOT NULL AND message.text != '')
                    OR message.cache_has_attachments = 1
                )
            ORDER BY message.ROWID ASC
            LIMIT 100
        """, (since_rowid,))

        rows = cursor.fetchall()

        for row in rows:
            msg_rowid = row[0]
            text = row[1] or ""
            has_attachments = row[5]

            attachment_paths = []
            if has_attachments:
                # Query attachment table for this message
                cursor.execute("""
                    SELECT a.filename, a.mime_type, a.transfer_name
                    FROM attachment a
                    JOIN message_attachment_join maj ON a.ROWID = maj.attachment_id
                    WHERE maj.message_id = ?
                      AND a.filename IS NOT NULL
                      AND (a.mime_type LIKE 'image/%' OR a.mime_type LIKE 'video/%')
                """, (msg_rowid,))

                for att_row in cursor.fetchall():
                    filepath = att_row[0]
                    if filepath:
                        # macOS stores paths with ~ prefix
                        filepath = filepath.replace("~", os.path.expanduser("~"))
                        if os.path.exists(filepath):
                            attachment_paths.append(filepath)
                        else:
                            logger.debug(f"Attachment file not found: {filepath}")

            # Skip messages with no text AND no attachments found on disk
            if not text and not attachment_paths:
                continue

            messages.append({
                "rowid": msg_rowid,
                "text": text or "[Image]",
                "phone_number": row[3],
                "apple_timestamp": row[2],
                "attachment_paths": attachment_paths,
            })

        conn.close()
    except sqlite3.OperationalError as e:
        logger.warning(f"chat.db read error (may be locked): {e}", exc_info=True)
    except Exception as e:
        logger.error(f"Error reading chat.db: {e}", exc_info=True)

    return messages


# --- AppleScript execution ---

def send_via_applescript(script_path: str, phone_number: str, content: str) -> tuple:
    """
    Send a text message using AppleScript.

    Args:
        script_path: Path to send_message.scpt
        phone_number: Recipient phone number
        content: Message text

    Returns:
        (success: bool, error: str or None)
    """
    try:
        # Use Popen + communicate(timeout) + explicit kill() instead of
        # subprocess.run(timeout). On macOS, subprocess.run raises
        # TimeoutExpired but does NOT reliably kill osascript — the child
        # keeps running and holds a lock on Messages.app, freezing the agent.
        proc = subprocess.Popen(
            ["osascript", script_path, phone_number, content],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            stdout, stderr = proc.communicate(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()  # drain pipes so the process cleans up
            return False, "AppleScript execution timed out (30s)"

        if proc.returncode == 0:
            return True, None
        else:
            error = stderr.strip() or f"Exit code {proc.returncode}"
            return False, error

    except FileNotFoundError:
        return False, f"AppleScript not found at {script_path}"
    except Exception as e:
        return False, str(e)


def download_image(url: str) -> tuple:
    """
    Download an image from a URL to a temporary file.

    Returns:
        (file_path: str or None, error: str or None)
    """
    try:
        ctx = ssl.create_default_context()
        with urllib.request.urlopen(urllib.request.Request(url), timeout=30, context=ctx) as resp:
            content_type = resp.headers.get("Content-Type", "image/jpeg")
            ext_map = {
                "image/jpeg": ".jpg", "image/png": ".png",
                "image/gif": ".gif", "image/webp": ".webp",
                "image/heic": ".heic",
            }
            ext = ext_map.get(content_type, ".jpg")

            # Use ~/Downloads instead of /tmp — macOS sandboxing prevents
            # Messages.app from accessing files in /tmp (error 25)
            download_dir = os.path.expanduser("~/Downloads/clarion_media")
            os.makedirs(download_dir, exist_ok=True)
            tmp = tempfile.NamedTemporaryFile(suffix=ext, delete=False, dir=download_dir)
            while True:
                chunk = resp.read(8192)
                if not chunk:
                    break
                tmp.write(chunk)
            tmp.close()

        logger.info(f"Downloaded image to {tmp.name} ({os.path.getsize(tmp.name)} bytes)")
        return tmp.name, None

    except Exception as e:
        return None, str(e)


def send_image_via_applescript(phone_number: str, image_path: str) -> tuple:
    """
    Send an image attachment via iMessage using inline AppleScript.

    macOS sandboxing requires the file to be inside Messages.app's container
    (~/Library/Containers/com.apple.MobileSMS/Data/tmp/) or Messages.app
    will silently fail with error 25.

    Args:
        phone_number: Recipient phone number
        image_path: Local path to the image file

    Returns:
        (success: bool, error: str or None)
    """
    try:
        # Copy image into Messages.app sandbox container so it can access it
        messages_tmp = os.path.expanduser(
            "~/Library/Containers/com.apple.MobileSMS/Data/tmp"
        )
        os.makedirs(messages_tmp, exist_ok=True)

        filename = os.path.basename(image_path)
        sandbox_path = os.path.join(messages_tmp, filename)
        import shutil
        shutil.copy2(image_path, sandbox_path)

        script = f'''
        tell application "Messages"
            set targetService to 1st account whose service type = iMessage
            set targetBuddy to participant "{phone_number}" of targetService
            send POSIX file "{sandbox_path}" to targetBuddy
        end tell
        '''
        # Use Popen + explicit kill() — same reason as send_via_applescript.
        proc = subprocess.Popen(
            ["osascript", "-e", script],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            stdout, stderr = proc.communicate(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            return False, "Image send timed out (30s)"

        # DO NOT delete sandbox_path immediately — Messages.app needs time
        # to read and copy the file into its own Attachments folder.
        # Files are small and in a tmp dir; macOS will clean them up eventually.

        if proc.returncode == 0:
            return True, None
        else:
            error = stderr.strip() or f"Exit code {proc.returncode}"
            return False, error

    except Exception as e:
        return False, str(e)


# --- API communication ---

def api_request(config: dict, method: str, path: str, json_data=None):
    """Make an authenticated request to the backend API."""
    url = f"{config['api_url']}{path}"
    headers = {"X-Device-Key": config["device_key"]}

    try:
        body = None
        if json_data is not None:
            body = json.dumps(json_data).encode("utf-8")
            headers["Content-Type"] = "application/json"

        req = urllib.request.Request(url, data=body, headers=headers, method=method)
        ctx = ssl.create_default_context()
        with urllib.request.urlopen(req, timeout=15, context=ctx) as resp:
            return json.loads(resp.read().decode("utf-8"))

    except urllib.error.HTTPError as e:
        logger.error(f"API error {e.code}: {e.read()[:200]}")
        return None
    except urllib.error.URLError as e:
        reason = str(e.reason)
        if "timed out" in reason.lower():
            logger.warning(f"API request timed out: {method} {path}")
        else:
            logger.warning(f"Cannot reach API at {config['api_url']}: {reason}")
        return None
    except Exception as e:
        logger.error(f"API request failed: {e}")
        return None


# --- Main loop steps ---

def convert_heic_to_jpeg(filepath: str) -> str:
    """
    Convert HEIC/HEIF image to JPEG using macOS sips.
    Returns path to the JPEG file, or original path if not HEIC.
    """
    if not filepath.lower().endswith((".heic", ".heif")):
        return filepath

    jpeg_path = filepath.rsplit(".", 1)[0] + ".jpg"
    try:
        result = subprocess.run(
            ["sips", "-s", "format", "jpeg", filepath, "--out", jpeg_path],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if result.returncode == 0 and os.path.exists(jpeg_path):
            logger.info(f"Converted HEIC to JPEG: {jpeg_path}")
            return jpeg_path
        else:
            logger.warning(f"HEIC conversion failed: {result.stderr}")
            return filepath
    except Exception as e:
        logger.warning(f"HEIC conversion error: {e}")
        return filepath


def upload_inbound_image(config: dict, filepath: str) -> str:
    """
    Upload an inbound image attachment to the backend.
    Converts HEIC to JPEG first (browsers can't display HEIC).

    Returns:
        The media_url from the backend, or empty string on failure.
    """
    url = f"{config['api_url']}/device/upload-inbound-image"

    try:
        import mimetypes

        upload_path = convert_heic_to_jpeg(filepath)
        mime_type = mimetypes.guess_type(upload_path)[0] or "image/jpeg"
        filename = os.path.basename(upload_path)

        # Build multipart form data manually (no requests library needed)
        boundary = uuid.uuid4().hex
        with open(upload_path, "rb") as f:
            file_data = f.read()

        body = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
            f"Content-Type: {mime_type}\r\n\r\n"
        ).encode("utf-8") + file_data + f"\r\n--{boundary}--\r\n".encode("utf-8")

        headers = {
            "X-Device-Key": config["device_key"],
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "Content-Length": str(len(body)),
        }

        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        ctx = ssl.create_default_context()
        with urllib.request.urlopen(req, timeout=30, context=ctx) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        logger.info(f"Uploaded inbound image: {filepath} -> {data.get('s3_key', '?')}")

        if upload_path != filepath:
            try:
                os.unlink(upload_path)
            except OSError:
                pass

        return data.get("media_url", "")
    except Exception as e:
        logger.error(f"Failed to upload inbound image {filepath}: {e}")
        return ""


def step_push_inbound(config: dict):
    """Step 1: Read chat.db for new messages and push to backend."""
    # Refresh mirror from live Messages db using Python (which has FDA).
    # Cron and bash-based LaunchAgents fail on macOS TCC; Python does not.
    refresh_chat_db_mirror(config["live_chat_db_path"], config["chat_db_path"])

    last_rowid = get_last_seen_rowid()
    messages = read_new_inbound_messages(config["chat_db_path"], last_rowid)

    if not messages:
        return

    logger.info(f"Found {len(messages)} new inbound messages (after rowid {last_rowid})")

    # Upload any image attachments first, collect media URLs
    for m in messages:
        attachment_paths = m.get("attachment_paths", [])
        if attachment_paths:
            # Upload the first image attachment (most common case)
            media_url = upload_inbound_image(config, attachment_paths[0])
            m["media_url"] = media_url
            if len(attachment_paths) > 1:
                logger.info(f"Message {m['rowid']} has {len(attachment_paths)} attachments, uploaded first only")

    payload = {
        "device_id": config["device_id"],
        "messages": [
            {
                "phone_number": m["phone_number"],
                "text": m["text"],
                "apple_timestamp": m["apple_timestamp"],
                "rowid": m["rowid"],
                "media_url": m.get("media_url", ""),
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
        media_url = msg.get("media_url")

        logger.info(f"Sending message {message_id} to {phone}" + (" [+image]" if media_url else ""))

        # Send text content (skip if empty — image-only message)
        success = True
        error = None
        if content.strip():
            success, error = send_via_applescript(config["applescript_path"], phone, content)

        # Send image attachment if present
        image_path = None
        if success and media_url:
            image_path, dl_error = download_image(media_url)
            if image_path:
                img_success, img_error = send_image_via_applescript(phone, image_path)
                if not img_success:
                    # If this was image-only, report as failure
                    if not content.strip():
                        success = False
                        error = img_error
                    logger.warning(f"Image send failed for {message_id}: {img_error}")
                else:
                    logger.info(f"Image sent successfully for message {message_id}")
            else:
                # Image download failed
                if not content.strip():
                    success = False
                    error = dl_error
                logger.warning(f"Image download failed for {message_id}: {dl_error}")

        # Clean up temp image file
        if image_path:
            try:
                os.unlink(image_path)
            except OSError:
                pass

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

    acquire_lock()

    logger.info(
        f"ClarionLabs Mac Mini Agent starting\n"
        f"  Device ID:    {config['device_id']}\n"
        f"  API URL:      {config['api_url']}\n"
        f"  Poll interval: {config['poll_interval']}s\n"
        f"  chat.db path: {config['chat_db_path']}\n"
        f"  Script path:  {config['applescript_path']}"
    )

    cycle = 0
    try:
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
                raise
            except Exception as e:
                logger.error(f"Unexpected error in cycle {cycle}: {e}", exc_info=True)

            time.sleep(config["poll_interval"])
    except KeyboardInterrupt:
        logger.info("Agent stopped by user")
    finally:
        release_lock()


if __name__ == "__main__":
    main()
