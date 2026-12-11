#!/usr/bin/env bash
# Ctrl+Super+Alt+S: restart Linda when it misbehaves (stuck, silent, or reading the wrong window).
# Nova OS has no second screen reader: Linda is stopped, then started fresh by screen-reader-toggle.
me=$(id -u)
linda-speak -w "Restarting Linda"
if pgrep -u "$me" -f linda >/dev/null 2>&1; then
  pkill -u "$me" -f linda
  for _ in $(seq 20); do pgrep -u "$me" -f linda >/dev/null || break; sleep 0.3; done
  pkill -9 -u "$me" -f linda 2>/dev/null || true
fi
screen-reader-toggle
notify-send -i preferences-desktop-accessibility "Linda" "Linda restarted"
