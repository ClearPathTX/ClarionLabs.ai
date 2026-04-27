 iMessage Automation Setup Guide

Automate sending personalized iMessages to contacts who have given consent to be contacted.

---

## Overview

This system uses:
- **AppleScript** to send messages through the macOS Messages app
- **Python** to read a contact list and trigger messages with delays

---

## Prerequisites

### 1. iMessage Setup
- [x] Mac signed into the same Apple ID as your iPhone
- [x] Messages app working (verified - sending/receiving iMessages)

### 2. System Permissions

#### Automation Permission
1. Open **System Settings > Privacy & Security > Automation**
2. Ensure **Terminal** has permission to control **Messages**
   - This may only appear after your first automation attempt

#### Full Disk Access
1. Open **System Settings > Privacy & Security > Full Disk Access**
2. Click the **+** button
3. Navigate to **Applications > Utilities > Terminal**
4. Add Terminal to the list

---

## Setup Steps

### Step 1: Create the AppleScript

Create a file named `send_message.scpt` in your project folder:

```applescript
on run {targetNumber, targetMessage}
    tell application "Messages"
        try
            set targetService to 1st service whose service type = SMS
        on error
            set targetService to 1st service whose service type = iMessage
        end try
        set targetBuddy to buddy targetNumber of targetService
        send targetMessage to targetBuddy
    end tell
end run
```

**Why SMS-first:** the fleet is intended to send green-bubble SMS from the paired iPhone's cellular number via Text Message Forwarding. If Apple's SMS service is unavailable on a given Mac (iPhone not paired / offline), it falls back to iMessage so sending doesn't hard-fail. Verify `SMS` appears in `Messages.app → Settings → iMessage → Services` on each Mac.

### Step 2: Test the AppleScript

Open Terminal and run (use your own phone number):

```bash
cd "/Users/benjamincastro/Phone Farm"
osascript send_message.scpt "+1XXXXXXXXXX" "Test message from my Mac!"
```

If successful, you'll receive the message on your phone as a blue bubble.

### Step 3: Create the Contacts CSV

Create a file named `leads.csv`:

```csv
phone,name
+12223334444,John
+15556667777,Jane
```

### Step 4: Create the Python Script

Create a file named `main.py`:

```python
import pandas as pd
import subprocess
import time
import random
import logging
from datetime import datetime

# Setup logging
logging.basicConfig(
    filename='send_log.txt',
    level=logging.INFO,
    format='%(asctime)s - %(message)s'
)

# Load contacts
leads = pd.read_csv('leads.csv')

# Track sent messages (prevents duplicates)
sent_file = 'sent_numbers.txt'

def load_sent_numbers():
    try:
        with open(sent_file, 'r') as f:
            return set(f.read().splitlines())
    except FileNotFoundError:
        return set()

def save_sent_number(number):
    with open(sent_file, 'a') as f:
        f.write(number + '\n')

def send_imessage(number, message):
    """Send iMessage using AppleScript"""
    try:
        result = subprocess.run(
            ['osascript', 'send_message.scpt', number, message],
            capture_output=True,
            text=True
        )
        if result.returncode == 0:
            return True
        else:
            logging.error(f"Failed to send to {number}: {result.stderr}")
            return False
    except Exception as e:
        logging.error(f"Error sending to {number}: {e}")
        return False

# Main loop
sent_numbers = load_sent_numbers()

for index, row in leads.iterrows():
    recipient = str(row['phone'])
    name = row['name']

    # Skip if already sent
    if recipient in sent_numbers:
        print(f"Skipping {name} ({recipient}) - already sent")
        continue

    # Personalize your message
    text = f"Hey {name}, checking in to see if you received the proposal?"

    print(f"Sending to {name} ({recipient})...")

    if send_imessage(recipient, text):
        logging.info(f"Sent to {name} ({recipient})")
        save_sent_number(recipient)
        print(f"Success!")
    else:
        print(f"Failed to send to {name}")

    # Wait 60-120 seconds between messages
    if index < len(leads) - 1:  # Don't wait after last message
        wait_time = random.randint(60, 120)
        print(f"Waiting {wait_time} seconds...")
        time.sleep(wait_time)

print("Batch complete!")
```

---

## Running the Script

```bash
cd "/Users/benjamincastro/Phone Farm"
python3 main.py
```

---

## Files Created

| File | Purpose |
|------|---------|
| `send_message.scpt` | AppleScript that sends individual messages |
| `leads.csv` | Your contact list (phone, name) |
| `main.py` | Python script that processes the list |
| `sent_numbers.txt` | Auto-generated log of sent numbers (prevents duplicates) |
| `send_log.txt` | Auto-generated log of all activity |

---

## Current Progress

- [x] iMessage working on Mac
- [ ] Terminal added to Full Disk Access
- [ ] Terminal added to Automation permissions
- [ ] Create `send_message.scpt`
- [ ] Test AppleScript with own phone number
- [ ] Create `leads.csv`
- [ ] Create `main.py`
- [ ] Run first batch

---

## Troubleshooting

**"Not authorized to send Apple events"**
- Add Terminal to Automation permissions in System Settings

**Message not sending**
- Verify the phone number format includes country code (+1 for US)
- Ensure the recipient has iMessage enabled

**Script runs but no message received**
- Check `send_log.txt` for errors
- Try sending manually in Messages app first to verify the number works

---

## Web App (Fleet Control Panel)

A web dashboard to send messages and view conversations from any device on your network.

### Setup

1. **Install Flask:**
   ```bash
   pip3 install flask
   ```

2. **Configure your fleet** in `webapp/app.py`:
   ```python
   FLEET = [
       {
           "name": "Mac Mini",
           "host": "bencastro@192.168.1.158",
           "script_path": "/Users/bencastro/Phone farm/send_message.scpt",
           "db_path": "/Users/bencastro/Library/Messages/chat.db"
       },
       # Add more Macs here
   ]
   ```

3. **Run the web app:**
   ```bash
   cd "/Users/benjamincastro/Phone Farm/webapp"
   python3 app.py
   ```

4. **Open in browser:**
   ```
   http://localhost:5000
   ```

### Features

- View all conversations from your fleet
- Send messages to any phone number
- See incoming replies
- Monitor fleet status (online/offline)
- Switch between multiple Macs

### Access from other devices

The web app runs on `0.0.0.0:5000`, so you can access it from any device on your network:
```
http://YOUR_MAC_IP:5000
```

Find your Mac's IP with: `ipconfig getifaddr en0`

---

## Multi-Mac Fleet Setup

### SSH Key Setup (Required for automation)

1. **Generate SSH key:**
   ```bash
   ssh-keygen -t ed25519
   ```

2. **Copy to each fleet Mac:**
   ```bash
   ssh-copy-id bencastro@192.168.1.158
   ```

3. **Test passwordless login:**
   ```bash
   ssh bencastro@192.168.1.158 'echo success'
   ```

### Remote Mac Requirements

Each Mac in the fleet needs:
- [x] iMessage signed in and working
- [x] `send_message.scpt` file in place
- [x] Full Disk Access for Terminal (to read messages DB)
- [x] SSH enabled (System Settings > General > Sharing > Remote Login)
