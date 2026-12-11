#!/usr/bin/env bash
# Nova OS sound: one volume for everything, and "Louder" (a boost with a limiter, so it never
# distorts). Used by the volume keys, the Audio Centre and the soundboard's session watcher.
#
# Volume covers every output, not only the default one: some laptops (Intel's SOF sound) have the
# speakers and the headphone jack as two separate outputs, and a call app can play on the one the
# volume keys did not change. So every real output follows the one volume.
#
# Louder: everything plays into "Louder speakers" (gooner_louder, a PipeWire filter-chain running
# as this user: +6 or +10 dB, then a look-ahead limiter at -1 dB), which plays on the real speakers
# or headphones at 100 percent. The volume is then Louder speakers' own, so the volume sliders and the
# keys move the same thing.
#
#   novaos-sound volume up|down|get|N    every output (prints the new level)
#   novaos-sound mute toggle|on|off|get
#   novaos-sound speaker [NAME]          the real output (print or choose)
#   novaos-sound louder [off|louder|loudest]
#   novaos-sound keep                    put Louder and the outputs right (the session watcher)
#   novaos-sound status
set -u
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
DIR="$HOME/.config/novaos/sound"
mkdir -p "$DIR"
LOUD=gooner_louder
LOUD_OUT=gooner_louder_out
PLUGIN=/usr/lib/ladspa/fast_lookahead_limiter_1913.so
CONF_SRC=/usr/share/novaos/novaos-louder.conf
PID="$XDG_RUNTIME_DIR/novaos-louder.pid"
STEP=5

# --- what is there ---------------------------------------------------------------------------
sinks_json() { pactl -f json list sinks 2>/dev/null || echo '[]'; }

# Real outputs (sound cards and Bluetooth), best first: available port, then priority.
real_sinks() {
  sinks_json | python3 -c '
import json, sys
try: data = json.load(sys.stdin)
except Exception: data = []
out = []
for s in data:
    n = s.get("name", "")
    if not (n.startswith("alsa_output.") or n.startswith("bluez_output.")):
        continue
    port = next((p for p in s.get("ports", []) if p.get("name") == s.get("active_port")), {})
    unavailable = port.get("availability") == "not available"
    try: prio = int((s.get("properties") or {}).get("priority.session", 0))
    except ValueError: prio = 0
    out.append((unavailable, -prio, n))
for _u, _p, n in sorted(out): print(n)'
}

has_sink() { pactl list short sinks 2>/dev/null | cut -f2 | grep -qx "$1"; }
is_real() { case "$1" in alsa_output.*|bluez_output.*) return 0 ;; esac; return 1; }

# The speakers or headphones in use.
speaker() {
  local s d
  s=$(cat "$DIR/speaker" 2>/dev/null)
  if [ -n "$s" ] && has_sink "$s"; then echo "$s"; return; fi
  d=$(pactl get-default-sink 2>/dev/null)
  if is_real "$d"; then echo "$d"; return; fi
  real_sinks | head -n1
}

level_of() {  # whole percent of a sink's loudest channel
  pactl get-sink-volume "$1" 2>/dev/null | grep -o '[0-9]*%' | tr -d % | sort -n | tail -n1
}

# --- Louder ------------------------------------------------------------------------------------
boost_db() {
  case "$(cat "$DIR/louder" 2>/dev/null || echo louder)" in
    off) echo 0 ;; loudest) echo 10 ;; *) echo 6 ;;
  esac
}
louder_wanted() { [ "$(boost_db)" != 0 ]; }
louder_possible() { [ -f "$PLUGIN" ] && [ -f "$CONF_SRC" ] && command -v pipewire >/dev/null 2>&1; }
louder_running() { [ -f "$PID" ] && kill -0 "$(cat "$PID")" 2>/dev/null && has_sink $LOUD; }
louder_active() { louder_wanted && louder_possible && louder_running; }

louder_stream() {  # the sink-input index and sink index of Louder's output
  pactl -f json list sink-inputs 2>/dev/null | python3 -c '
import json, sys
try: data = json.load(sys.stdin)
except Exception: data = []
for s in data:
    if (s.get("properties") or {}).get("node.name") == "'$LOUD_OUT'":
        print(s.get("index"), s.get("sink")); break'
}

sink_index() { pactl list short sinks 2>/dev/null | awk -v n="$1" '$2 == n {print $1}'; }

route_louder() {  # Louder plays on the real speaker, at 100 percent
  local sp idx sink
  sp=$(speaker); [ -n "$sp" ] || return 1
  echo "$sp" > "$DIR/speaker"        # remembered: the default output is Louder from now on
  read -r idx sink <<< "$(louder_stream)"
  [ -n "${idx:-}" ] && [ "${sink:-}" != "$(sink_index "$sp")" ] && pactl move-sink-input "$idx" "$sp"
  [ "$(level_of "$sp")" = 100 ] || pactl set-sink-volume "$sp" 100%
  pactl set-sink-mute "$sp" 0
  [ "$(pactl get-default-sink 2>/dev/null)" = $LOUD ] || pactl set-default-sink $LOUD
}

louder_start() {
  local sp db i old
  louder_wanted && louder_possible || { louder_stop; return 0; }
  sp=$(speaker); [ -n "$sp" ] || return 1
  echo "$sp" > "$DIR/speaker"        # remembered: the default output is Louder from now on
  db=$(boost_db)
  if louder_running && [ "$(cat "$DIR/.running-db" 2>/dev/null)" = "$db" ]; then route_louder; return; fi
  old=$(level_of "$sp")
  louder_stop quiet
  sed "s/@BOOST_DB@/$db.0/; s/@TARGET@/$sp/" "$CONF_SRC" > "$XDG_RUNTIME_DIR/novaos-louder.conf"
  setsid pipewire -c "$XDG_RUNTIME_DIR/novaos-louder.conf" >/dev/null 2>&1 < /dev/null &
  echo $! > "$PID"
  echo "$db" > "$DIR/.running-db"
  for i in $(seq 1 25); do has_sink $LOUD && break; sleep 0.2; done
  has_sink $LOUD || { louder_stop; return 1; }
  # The volume moves from the speaker to Louder (the speaker then stays at 100 percent).
  [ -n "$old" ] && [ "$old" -lt 100 ] && pactl set-sink-volume $LOUD "$old%"
  route_louder
  # What is already playing on the speaker goes through Louder too.
  local li
  li=$(louder_stream | cut -d' ' -f1)
  pactl list short sink-inputs 2>/dev/null | awk -v s="$(sink_index "$sp")" -v li="$li" '$2 == s && $1 != li {print $1}' |
    while read -r id; do pactl move-sink-input "$id" $LOUD 2>/dev/null; done
  return 0
}

louder_stop() {
  local sp lvl
  sp=$(speaker)
  lvl=""
  has_sink $LOUD && lvl=$(level_of $LOUD)
  [ -f "$PID" ] && kill "$(cat "$PID")" 2>/dev/null
  rm -f "$PID" "$DIR/.running-db"
  [ "${1:-}" = quiet ] && return 0
  if [ -n "$sp" ]; then
    # The speakers Louder played on are the default again (the sound server may already have
    # picked another output when Louder went).
    sleep 0.3
    pactl set-default-sink "$sp"
    [ -n "$lvl" ] && volume_set "$lvl" >/dev/null
  fi
  return 0
}

# --- one volume for everything -----------------------------------------------------------------
max_level() {
  # Louder already boosts (and limits); without it, up to 150 percent as GNOME allows.
  if louder_active; then echo 100; elif louder_wanted; then echo 150; else echo 100; fi
}

volume_get() {
  if louder_active; then level_of $LOUD; else level_of "$(speaker)"; fi
}

volume_set() {
  local n="$1" max sp s
  max=$(max_level)
  [ "$n" -lt 0 ] && n=0
  [ "$n" -gt "$max" ] && n=$max
  sp=$(speaker)
  if louder_active; then
    pactl set-sink-volume $LOUD "$n%"
    # Every other real output (one a call app chose itself) at the same level.
    for s in $(real_sinks); do [ "$s" = "$sp" ] || pactl set-sink-volume "$s" "$n%"; done
  else
    for s in $(real_sinks); do pactl set-sink-volume "$s" "$n%"; done
  fi
  echo "$n"
}

mute_get() {
  local t
  if louder_active; then t=$LOUD; else t=$(speaker); fi
  pactl get-sink-mute "$t" 2>/dev/null | grep -q yes && echo on || echo off
}

mute_set() {  # on|off
  local v s sp
  v=$([ "$1" = on ] && echo 1 || echo 0)
  sp=$(speaker)
  louder_active && pactl set-sink-mute $LOUD $v
  for s in $(real_sinks); do
    # With Louder, the speaker it plays on stays on (Louder's own mute silences it).
    louder_active && [ "$s" = "$sp" ] && [ $v = 1 ] && continue
    pactl set-sink-mute "$s" $v
  done
  echo "$1"
}

# --- keeping it right ----------------------------------------------------------------------------
# When another output becomes the default (headphones plugged in, Bluetooth, a choice in GNOME's
# Sound settings), Louder moves there and is the default again; an output that went away leaves
# the next best one.
keep() {
  local d
  if ! louder_wanted || ! louder_possible; then
    [ -f "$PID" ] && louder_stop
    return 0
  fi
  louder_running || { louder_start; return; }
  d=$(pactl get-default-sink 2>/dev/null)
  if is_real "$d" && [ "$d" != "$(cat "$DIR/speaker" 2>/dev/null)" ]; then
    echo "$d" > "$DIR/speaker"
  fi
  route_louder
}

choose_speaker() {
  local s="$1"
  is_real "$s" || { echo "not a real output: $s" >&2; return 2; }
  echo "$s" > "$DIR/speaker"
  if louder_active; then
    route_louder
  else
    pactl set-default-sink "$s"
    # Move what is playing on the other real outputs now (not the soundboard's own plumbing).
    local real=" " r
    for r in $(real_sinks); do real="$real$(sink_index "$r") "; done
    pactl list short sink-inputs 2>/dev/null | while read -r id sink _rest; do
      case "$real" in *" $sink "*) pactl move-sink-input "$id" "$s" 2>/dev/null ;; esac
    done
  fi
}

case "${1:-}" in
  volume)
    cur=$(volume_get); cur=${cur:-50}
    case "${2:-get}" in
      get) echo "$cur" ;;
      up) mute_set off >/dev/null; volume_set $(( (cur / STEP + 1) * STEP )) ;;
      down) mute_set off >/dev/null; volume_set $(( (cur + STEP - 1) / STEP * STEP - STEP )) ;;
      [0-9]*) volume_set "$2" ;;
      *) echo "usage: novaos-sound volume up|down|get|N" >&2; exit 2 ;;
    esac ;;
  max) max_level ;;
  mute)
    case "${2:-toggle}" in
      get) mute_get ;;
      on|off) mute_set "$2" ;;
      toggle) [ "$(mute_get)" = on ] && mute_set off || mute_set on ;;
    esac ;;
  speaker) if [ -n "${2:-}" ]; then choose_speaker "$2"; else speaker; fi ;;
  speakers) real_sinks ;;
  louder)
    case "${2:-}" in
      off|louder|loudest) echo "$2" > "$DIR/louder"; if [ "$2" = off ]; then louder_stop; else louder_start; fi ;;
      "") cat "$DIR/louder" 2>/dev/null || echo louder ;;
      *) echo "usage: novaos-sound louder off|louder|loudest" >&2; exit 2 ;;
    esac ;;
  louder-possible) louder_possible ;;
  keep|start) keep ;;
  status)
    echo "speaker: $(speaker)"
    echo "default output: $(pactl get-default-sink 2>/dev/null)"
    echo "louder: $(cat "$DIR/louder" 2>/dev/null || echo louder) ($(louder_active && echo running || echo not running))"
    echo "volume: $(volume_get) (max $(max_level)), muted: $(mute_get)" ;;
  *) echo "usage: novaos-sound volume|mute|speaker|speakers|louder|keep|status" >&2; exit 2 ;;
esac
