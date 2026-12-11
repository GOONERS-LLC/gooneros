#!/bin/bash
# Siri Suggestions - Recently Used Files
# Reads the GNOME recently-used.xbel file and displays it via Zenity

XBEL_FILE="$HOME/.local/share/recently-used.xbel"

if [ ! -f "$XBEL_FILE" ]; then
    notify-send "Siri Suggestions" "No recent files found."
    exit 0
fi

# Extract file paths from the XBEL file using grep and sed
# This is a bit hacky but works for a simple suggestion tool
command -v zenity >/dev/null 2>&1 || { notify-send "Siri Suggestions" "zenity not found." 2>/dev/null; exit 1; }
recent_files=$(grep -o 'href="[^"]*"' "$XBEL_FILE" | sed 's/href="//;s/"//' | head -n 10)

if [ -z "$recent_files" ]; then
    notify-send "Siri Suggestions" "No recent files found."
    exit 0
fi

# Show in Zenity
selected=$(echo "$recent_files" | zenity --list --column="Recently Used Files" --width=400 --height=300 --text="Suggested for you:")

if [ -n "$selected" ]; then
    # If the user selects a file, open it with the default application
    xdg-open "$selected"
fi
