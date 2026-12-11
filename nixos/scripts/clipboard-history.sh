#!/usr/bin/env bash
# Super+V: pick an earlier copied text and put it back on the clipboard.
cache="$HOME/.cache/gooner_clipboard"
if [ ! -s "$cache" ]; then
  notify-send "Clipboard" "History is empty"
  exit 0
fi
selected=$(tac "$cache" | head -n 50 | zenity --list --column="Clipboard History" --width=400 --height=300 \
  --text="Select an item to copy:" 2>/dev/null)
if [ -n "$selected" ]; then
  printf '%s' "$selected" | xclip -selection clipboard >/dev/null 2>&1
  notify-send "Clipboard" "Copied to clipboard"
fi
