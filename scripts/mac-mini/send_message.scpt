-- send_message.scpt
-- Prefers SMS (green bubble) via paired iPhone relay.
-- Falls back to iMessage (blue bubble) if SMS service unavailable.
-- Usage: osascript send_message.scpt "+15551234567" "your message"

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
