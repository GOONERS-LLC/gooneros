#!/bin/bash
# Dim Screen / Brightness Toggle
# Toggles between 10% and 100% using a flag file (avoids raw-vs-percentage mismatch).

FLAG_FILE="/tmp/gooner_dim_screen"

if ! command -v brightnessctl &> /dev/null; then
    notify-send "Error" "brightnessctl is not installed."
    exit 1
fi

if [ -f "$FLAG_FILE" ]; then
    if brightnessctl set 100% 2>/dev/null; then
        rm -f "$FLAG_FILE"
        notify-send "Display" "Screen Brightness Restored (100%)"
    else
        notify-send "Display" "Failed to restore brightness (try with sudo)"
    fi
else
    if brightnessctl set 10% 2>/dev/null; then
        touch "$FLAG_FILE"
        notify-send "Display" "Screen Dimmed (10%)"
    else
        notify-send "Display" "Failed to dim screen (try with sudo)"
    fi
fi
