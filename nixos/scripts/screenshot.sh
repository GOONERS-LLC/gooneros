#!/usr/bin/env bash
# Ctrl+Super+F: the whole screen to the clipboard (maim and xclip, X11).
shot=$(mktemp --suffix=.png)
trap 'rm -f "$shot"' EXIT
if maim "$shot" && [ -s "$shot" ] && xclip -selection clipboard -t image/png -i "$shot" >/dev/null 2>&1; then
  play-sound Tink >/dev/null 2>&1 &
  notify-send "Screenshot" "Full screenshot copied to clipboard"
else
  notify-send "Screenshot" "Could not take a screenshot"
  exit 1
fi
