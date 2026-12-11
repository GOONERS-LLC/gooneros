#!/usr/bin/env bash
# Nova OS activity log: records what happens on the desktop until it is turned off, so problems
# can be looked at afterwards. Ctrl+Shift+Super+Alt+D turns it on and off; it stays on across
# restarts until turned off.
#
#   novaos-activity-log toggle   on/off (the shortcut)
#   novaos-activity-log on|off|status
#   novaos-activity-log resume   at sign-in: start recording again if it was left on
#
# Recorded into ~/Nova-OS-activity-log/activity-<date>.log: what Linda says and the keys it hears
# (from Linda's log), and warnings and errors from the system and programs (the journal).
# The log can hold what you typed and what was on screen: read it before sharing it.
set -u

FLAG="$HOME/.config/nova-os/activity-log.on"
DIR="$HOME/Nova-OS-activity-log"
UNIT=novaos-activity-log
LINDA_LOG="$HOME/.local/state/linda/nvda.log"

record() {
  mkdir -p "$DIR"
  local out
  out="$DIR/activity-$(date +%Y-%m-%d).log"
  echo "=== activity log started $(date '+%F %T') on $(hostname), $(readlink /run/current-system) ===" >> "$out"
  tail -n 0 -F "$LINDA_LOG" 2>/dev/null \
    | grep --line-buffered -E '^(Speaking|Input:)|ERROR|Traceback|^[A-Za-z]*Error' \
    | while IFS= read -r line; do printf '%s linda  %s\n' "$(date +%T)" "$line"; done >> "$out" &
  journalctl -f -n 0 -p warning -o short-iso --no-hostname 2>/dev/null \
    | while IFS= read -r line; do printf '%s system %s\n' "$(date +%T)" "$line"; done >> "$out" &
  wait
}

running() { systemctl --user is-active --quiet "$UNIT"; }
start_recording() { running || systemd-run --user --quiet --unit="$UNIT" --collect "$(readlink -f "$0")" record; }

case "${1:-toggle}" in
  record) record ;;
  on) mkdir -p "$(dirname "$FLAG")"; touch "$FLAG"; start_recording; linda-speak "Activity log on" ;;
  off) rm -f "$FLAG"; systemctl --user stop "$UNIT" 2>/dev/null; linda-speak "Activity log off" ;;
  toggle)
    if [ -f "$FLAG" ]; then
      "$0" off; notify-send -i document-save "Activity log off" "Saved in $DIR"
    else
      "$0" on; notify-send -i media-record "Activity log on" "Recording to $DIR until you press the shortcut again"
    fi ;;
  resume) [ -f "$FLAG" ] && start_recording; exit 0 ;;
  status) if [ -f "$FLAG" ]; then echo "on ($DIR)"; else echo off; fi ;;
  *) echo "usage: novaos-activity-log toggle|on|off|status" >&2; exit 2 ;;
esac
