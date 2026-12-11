#!/bin/bash
# Microphone mute for every microphone: the laptop's, a headset, a USB or Bluetooth mic, and the
# soundboard's mix (gooner_mic). Apps can record from any of them, so all are muted together.
#   mic-mute            toggle
#   mic-mute on|off     mute or unmute all
#   mic-mute get        prints on (muted) or off
#   mic-mute keep       runs in the background at sign-in: a microphone plugged in while muted
#                       is muted too, so a new headset never goes live by surprise
# Keys: Alt+M, Win+Alt+K and the laptop's microphone key.
STATE="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/nova-mic-muted"

command -v pactl >/dev/null 2>&1 || { notify-send "Microphone" "pactl not found (PipeWire required)." 2>/dev/null; exit 1; }

mics() {  # every source that is a microphone or a mix of one; speaker monitors are left alone
  pactl list short sources 2>/dev/null | awk '$2 !~ /\.monitor$/ {print $2}'
}

set_all() {  # 1 or 0
  local m
  for m in $(mics); do pactl set-source-mute "$m" "$1" 2>/dev/null; done
  if [ "$1" = 1 ]; then : > "$STATE"; else rm -f "$STATE"; fi
}

muted() { [ -e "$STATE" ]; }

case "${1:-toggle}" in
  get) muted && echo on || echo off; exit 0 ;;
  keep)
    # After a restart of the sound system the state file is the truth: apply it once, then
    # every new microphone follows it.
    muted && set_all 1
    pactl subscribe 2>/dev/null | while read -r line; do
      case "$line" in
        *"'new' on source "*) muted && set_all 1 ;;
      esac
    done
    exit 0 ;;
  on) want=1 ;;
  off) want=0 ;;
  toggle) if muted; then want=0; else want=1; fi ;;
  *) echo "usage: mic-mute [toggle|on|off|get|keep]" >&2; exit 2 ;;
esac

[ -n "$(mics)" ] || { notify-send "Microphone" "No microphone found." 2>/dev/null; exit 1; }
set_all "$want"
if [ "$want" = 0 ]; then
  printf "\a\n"; sleep 0.15; printf "\a\n"
  notify-send "Microphone" "Unmuted" -i microphone-sensitivity-high
else
  printf "\a\n"; sleep 0.2; printf "\a\n"
  notify-send "Microphone" "All microphones muted" -i microphone-sensitivity-muted
fi
