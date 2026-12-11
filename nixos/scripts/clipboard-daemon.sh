#!/usr/bin/env bash
# Clipboard history keeper: the last 50 copied texts, newest last, in ~/.cache/gooner_clipboard.
# Starts with the desktop; Super+V (clipboard-history) shows the list.
cache="$HOME/.cache/gooner_clipboard"
mkdir -p "$(dirname "$cache")"
touch "$cache"
chmod 600 "$cache"
trap 'exit 0' TERM INT
last=""
# clipnotify (the 2018 version, no options) blocks until a selection changes, so the CPU stays asleep in between
# (checking every second woke it 3,600 times an hour). Without it, the old check every 2 s.
wait_copy() { if command -v clipnotify >/dev/null 2>&1; then clipnotify || sleep 2; else sleep 2; fi; }
while true; do
  current=$(xclip -selection clipboard -o 2>/dev/null)
  if [ -n "$current" ] && [ "$current" != "$last" ]; then
    printf '%s\n' "$current" >> "$cache"
    tac "$cache" | awk '!x[$0]++' | head -n 50 | tac > "$cache.tmp"
    mv "$cache.tmp" "$cache"
    last="$current"
  fi
  wait_copy
done
