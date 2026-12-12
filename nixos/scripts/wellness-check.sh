#!/bin/bash
# Nova OS Wellness Check
# A simple daily prompt to check in on user's wellbeing.

command -v zenity >/dev/null 2>&1 || { notify-send "Wellness Check" "zenity not found." 2>/dev/null; exit 1; }

USER_RESPONSE=$(zenity --entry --title="Nova OS Wellness" --text="How are you feeling today? (e.g., Great, Tired, Focused, Stressed)")

if [ -n "$USER_RESPONSE" ]; then
    LOG_DIR="${HOME:-/tmp}/.local/share/novaos"
    LOG_FILE="$LOG_DIR/wellness.log"
    mkdir -p "$LOG_DIR"
    
    TIMESTAMP=$(date +"%Y-%m-%d %H:%M:%S")
    printf '[%s] %s\n' "$TIMESTAMP" "$USER_RESPONSE" >> "$LOG_FILE"
    
    notify-send "Wellness Logged" "Thank you for checking in." 2>/dev/null || true
else
    notify-send "Wellness Check" "Skipped. Take care!" 2>/dev/null || true
fi
