#!/usr/bin/env bash
# The Goontionary: shows one random entry from your own goontionary.txt.
#   novaos-goontionary           show one now (triple-tap Copilot or Alt)
#   novaos-goontionary --daily   at sign-in: show one, the first time you sign in each day
#   novaos-goontionary on|off    the Goontionary on or off (Nova Settings, Nova apps)
#   novaos-goontionary daily on|off   the one at the first sign-in of the day
#
# Off, the triple taps and the daily one do nothing; the menu item still shows one.
# The file is read every time, so whatever you add to it is in the draw straight away. Nova OS
# updates put the latest copy on your Desktop (never over one you have edited). Looked for, in order:
#   ~/goontionary.txt, ~/Documents/, ~/Desktop/, ~/Downloads/ (same name), a Windows drive's
#   Users/*/Downloads/goontionary.txt when one is open in Files, then the update's own copy.
# One entry per line. The first line is the title and is never drawn; nor are empty lines or
# lines starting with #.
set -u
CONF="$HOME/.config/nova-os"
case "${1:-}" in
  on|off) mkdir -p "$CONF"; if [ "$1" = off ]; then touch "$CONF/goontionary.off"; else rm -f "$CONF/goontionary.off"; fi; exit 0 ;;
  daily)
    mkdir -p "$CONF"
    case "${2:-}" in off) touch "$CONF/goontionary-daily.off" ;; on) rm -f "$CONF/goontionary-daily.off" ;;
      *) [ -e "$CONF/goontionary-daily.off" ] && echo off || echo on ;; esac
    exit 0 ;;
  status) [ -e "$CONF/goontionary.off" ] && echo off || echo on; exit 0 ;;
  --menu) ;;
  *) [ -e "$CONF/goontionary.off" ] && exit 0 ;;
esac
[ "${1:-}" = --daily ] && [ -e "$CONF/goontionary-daily.off" ] && exit 0

find_file() {
  local f
  for f in "$HOME/goontionary.txt" "$HOME/Documents/goontionary.txt" "$HOME/Desktop/goontionary.txt" \
           "$HOME/Downloads/goontionary.txt" /media/"$USER"/*/Users/*/Downloads/goontionary.txt \
           /media/"$USER"/*/Users/*/Documents/goontionary.txt /usr/share/novaos/goontionary.txt; do
    [ -f "$f" ] && { echo "$f"; return 0; }
  done
  return 1
}

if [ "${1:-}" = --daily ]; then
  stamp="$HOME/.cache/novaos/goontionary-day"
  [ "$(cat "$stamp" 2>/dev/null)" = "$(date +%F)" ] && exit 0
  mkdir -p "$(dirname "$stamp")"; date +%F > "$stamp"
  sleep 8   # after the desktop and Linda are up
fi

file=$(find_file) || {
  zenity --info --title="Goontionary" --width=380 \
    --text="Put goontionary.txt in your home folder, Documents or Downloads and it will show from there." 2>/dev/null
  exit 0
}
# Like a shuffled deck: every entry once, in random order, before any comes round again. New lines
# join the current round; when every entry has had its turn a new round starts in a new order, and
# never with the entry that ended the last one. Only fingerprints of the entries shown are kept.
state="$HOME/.cache/novaos/goontionary-shown"
mkdir -p "$(dirname "$state")"
entry=$(tail -n +2 "$file" | tr -d '\r' | grep -v -e '^[[:space:]]*$' -e '^[[:space:]]*#' | python3 -c '
import hashlib, random, sys
state = sys.argv[1]
entries = list(dict.fromkeys(line.rstrip("\n") for line in sys.stdin))
if not entries:
    sys.exit()
key = lambda e: hashlib.sha1(e.encode()).hexdigest()
try:
    shown = open(state).read().split()
except OSError:
    shown = []
left = [e for e in entries if key(e) not in shown]
if not left:                                     # a new round
    last = shown[-1] if shown else None
    left = [e for e in entries if key(e) != last] or entries
    shown = []
pick = random.choice(left)
shown.append(key(pick))
open(state, "w").write("\n".join(shown) + "\n")
print(pick)
' "$state")
[ -n "$entry" ] || exit 0
zenity --info --title="Goontionary" --width=420 --no-markup --text="$entry" 2>/dev/null
