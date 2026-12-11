#!/bin/bash
# Mute/Unmute system volume (F3)
command -v pactl >/dev/null 2>&1 || { notify-send "Volume" "pactl not found" 2>/dev/null; exit 1; }
pactl set-sink-mute @DEFAULT_SINK@ toggle
CURRENT=$(pactl get-sink-mute @DEFAULT_SINK@)
if echo "$CURRENT" | grep -qi "yes"; then
  notify-send "Volume" "Muted" 2>/dev/null || true
else
  notify-send "Volume" "Unmuted" 2>/dev/null || true
fi
