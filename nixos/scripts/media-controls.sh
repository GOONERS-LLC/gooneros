#!/bin/bash
# Media Controls - Linux equivalent of media_controls.ahk
# Alt+P => Play/Pause, Alt+N => Next Track, Alt+R => Previous Track
# Usage: Bind these to keyboard shortcuts in GNOME Settings > Keyboard > Custom Shortcuts

command -v playerctl >/dev/null 2>&1 || { notify-send "Media Controls" "playerctl not found." 2>/dev/null; exit 1; }

case "$1" in
  play-pause) playerctl play-pause ;;
  next)       playerctl next ;;
  previous)   playerctl previous ;;
  *)
    echo "Usage: $0 {play-pause|next|previous}"
    echo "Bind to keyboard shortcuts:"
    echo "  Alt+P -> $0 play-pause"
    echo "  Alt+N -> $0 next"
    echo "  Alt+R -> $0 previous"
    exit 1
    ;;
esac
