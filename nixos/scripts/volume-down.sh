#!/bin/bash
# Volume Down (F1)
command -v pactl >/dev/null 2>&1 || { notify-send "Volume" "pactl not found" 2>/dev/null; exit 1; }
pactl set-sink-volume @DEFAULT_SINK@ -10%
notify-send "Volume" "$(pactl get-sink-volume @DEFAULT_SINK@ | head -1)" 2>/dev/null || true
