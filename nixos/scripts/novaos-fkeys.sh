#!/usr/bin/env bash
# Nova OS function keys: what F1-F12 do, changeable in Nova Settings, Bluetooth & devices, Function keys.
# Each key is a MATE custom shortcut (/org/mate/desktop/keybindings/fkey-Fn) that runs "novaos-fkeys run Fn";
# a key set to Off has no shortcut, so apps get it as usual.
#   novaos-fkeys run F1            do what F1 is set to
#   novaos-fkeys get F1            print F1's action
#   novaos-fkeys set F1 <action>   change it (and its shortcut)
#   novaos-fkeys actions           list the actions
#   novaos-fkeys curtain           F4: the screen off (or back on)
#   novaos-fkeys brightness up|down|N
#   novaos-fkeys do <action>       run an action (the laptop's own volume keys use this)
#   novaos-fkeys apply             set every key's shortcut from the saved choices
set -u
CONF="$HOME/.config/novaos/fkeys.conf"
KEYS="F1 F2 F3 F4 F5 F6 F7 F8 F9 F10 F11 F12"

default_for() {
  case "$1" in
    F1) echo mute ;; F2) echo volume-down ;; F3) echo volume-up ;; F4) echo curtain ;;
    F5) echo brightness-down ;; F7) echo brightness-up ;; F8) echo mic ;; *) echo off ;;
  esac
}

# action|label (the labels are what Settings shows)
ACTIONS="off|Off
mute|Mute sound
volume-down|Volume down
volume-up|Volume up
curtain|Screen curtain
brightness-down|Brightness down
brightness-up|Brightness up
mic|Microphone mute
play-pause|Play or pause
next|Next track
previous|Previous track
clip1|Soundboard clip 1
clip2|Soundboard clip 2
clip3|Soundboard clip 3
stop-clips|Stop soundboard
audio-centre|Audio centre
soundboard|Soundboard window"

# the MATE shortcut of each key
slot() { echo "/org/mate/desktop/keybindings/fkey-$1/"; }

get() {
  local v=""
  [ -f "$CONF" ] && v=$(sed -n "s/^$1=//p" "$CONF" | tail -n1)
  if [ -n "$v" ] && printf '%s\n' "$ACTIONS" | grep -q "^$v|"; then echo "$v"; else default_for "$1"; fi
}

speak() { linda-speak "$1" >/dev/null 2>&1 & }


RUN="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"

# --- brightness: the whole range, every backlight (nova-brightness).
brightness() {
  case "$1" in up|down) nova-brightness "$1" ;; *) nova-brightness set "$1" ;; esac
  speak "Brightness $(nova-brightness get)"
}

# --- F4: the screen off, for real (the panel stops drawing power), while the laptop, Linda and
# your apps keep running. Any key or touch turns it back on (X11's DPMS does that by itself).
curtain() {
  speak "Screen off"
  sleep 0.8
  xset dpms force off
}

sound() { novaos-sound "$@" 2>/dev/null; }

do_action() {
  case "$1" in
    off) ;;
    mute)
      if [ "$(sound mute get)" = on ]; then sound mute off >/dev/null; speak "Sound on"
      else speak "Sound off"; sleep 0.8; sound mute on >/dev/null; fi ;;
    volume-down) speak "Volume $(sound volume down)" ;;
    volume-up) speak "Volume $(sound volume up)" ;;
    curtain) curtain ;;
    brightness-down) brightness down ;;
    brightness-up) brightness up ;;
    mic|play-pause|next|previous) quick-actions "$1" ;;
    clip[0-9]*) novaos-soundboard play "${1#clip}" ;;
    stop-clips) novaos-soundboard stop ;;
    audio-centre) setsid nova-audio >/dev/null 2>&1 < /dev/null & ;;
    soundboard) setsid nova-soundboard >/dev/null 2>&1 < /dev/null & ;;
  esac
}

bind() {  # bind <key>: its shortcut follows its action (none when Off)
  local p binding="'$1'"
  p=$(slot "$1")
  [ "$(get "$1")" = off ] && binding="'disabled'"
  dconf write "${p}name" "'Function key $1'"
  dconf write "${p}action" "'novaos-fkeys run $1'"
  dconf write "${p}binding" "$binding"
}

valid_key() { case " $KEYS " in *" $1 "*) return 0 ;; esac; echo "unknown key: $1" >&2; exit 2; }

case "${1:-}" in
  run) valid_key "${2:-}"; do_action "$(get "$2")" ;;
  get) valid_key "${2:-}"; get "$2" ;;
  set)
    valid_key "${2:-}"
    printf '%s\n' "$ACTIONS" | grep -q "^${3:-}|" || { echo "unknown action: ${3:-}" >&2; exit 2; }
    mkdir -p "$(dirname "$CONF")"
    { [ -f "$CONF" ] && grep -v "^$2=" "$CONF"; echo "$2=$3"; } > "$CONF.new" && mv "$CONF.new" "$CONF"
    bind "$2" ;;
  apply) for k in $KEYS; do bind "$k"; done ;;
  actions) printf '%s\n' "$ACTIONS" ;;
  keys) echo "$KEYS" ;;
  curtain) curtain ;;
  do) printf '%s\n' "$ACTIONS" | grep -q "^${2:-}|" && do_action "$2" ;;
  brightness) brightness "${2:-up}" ;;
  *) echo "usage: novaos-fkeys run|get|set|apply|actions|keys|curtain" >&2; exit 2 ;;
esac
