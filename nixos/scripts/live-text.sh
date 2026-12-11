#!/usr/bin/env bash
# Live Text: the text in the window in front, copied to the clipboard without reading it aloud.
set -u
shot=$(mktemp --suffix=.png)
trap 'rm -f "$shot"' EXIT
maim -i "$(xdotool getactivewindow)" "$shot" 2>/dev/null || maim "$shot"
text=$(tesseract "$shot" stdout -l eng 2>/dev/null | sed '/^[[:space:]]*$/d')
if [ -n "$text" ]; then
  printf '%s\n' "$text" | xclip -selection clipboard >/dev/null 2>&1
  notify-send -i edit-paste "Live Text" "Text copied"
  linda-speak "Text copied"
else
  linda-speak "No text found"
fi
