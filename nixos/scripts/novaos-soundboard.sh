#!/usr/bin/env bash
# Nova OS soundboard: clips play to the speakers AND into the microphone, so people in calls and
# games hear them. The sound graph (PipeWire, through its PulseAudio modules):
#
#   clips -> "Soundboard" (null sink) --loopback--> your speakers (the default output)
#                                     \--loopback--> "Soundboard mic mix" (null sink)
#   your real microphone -------------------loopback-^        |
#                     "Microphone and soundboard" (virtual source) <- its monitor;
#                     this becomes the default input, so every app hears both.
#
#   novaos-soundboard setup         build the graph (at sign-in; does nothing when mixing is off)
#   novaos-soundboard watch         setup, then keep the mix the default input (runs all session)
#   novaos-soundboard teardown      remove it, the real microphone becomes the default again
#   novaos-soundboard play N        play clip N (1 = the first)
#   novaos-soundboard play-file F   play a sound file through the soundboard
#   novaos-soundboard stop          stop every clip
#   novaos-soundboard stack [on|off|toggle]  on: a new clip plays on top of the ones playing;
#                                     off: it stops them first. Prints the setting.
#   novaos-soundboard mix on|off    clips into the microphone, or to the speakers only
#   novaos-soundboard mic SOURCE    the real microphone that feeds the mix
#   novaos-soundboard real-mic      print it
#   novaos-soundboard mic-mute X    on|off|toggle|get: mutes what you send (the real mic stays on)
#   novaos-soundboard list          the clips, one "name<TAB>file" per line
#   novaos-soundboard voice [NAME|next|previous]  voice effect on what you send (said by Linda)
#   novaos-soundboard voices        the voice effects, one per line
#   novaos-soundboard noise [off|light|medium|strong]  noise cancelling on your microphone
#   novaos-soundboard hear [on|off|toggle]  hear yourself: your microphone, with its voice effect
#                                     and noise cancelling, in your headphones. Prints the setting.
#
# Voice effects and noise cancelling sit between your microphone and the mix, in their own small
# PipeWire filter ("Voice effects", gooner_voice):  real mic -> gooner_voice -> mix.
# Changing microphone (a headset in or out) only moves that first link: the mix and
# "Microphone and soundboard" stay, so calls and games never lose their microphone.
#   novaos-soundboard status
set -u
DIR="$HOME/.config/novaos/soundboard"
CLIPS="$DIR/clips.tsv"
FIRST_CLIP=/usr/share/sounds/gooner/soundboard-clip.mp3
SB=gooner_soundboard        # clips play here
MIX=gooner_mic_mix          # real mic + clips
SRC=gooner_mic              # what apps record from
VOICE=gooner_voice          # voice effects and noise cancelling, before the mix
BUS=gooner_mic_voice        # the voice filter's output; it goes on into the mix (and your ears)
VOICE_PID="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/gooner-voice.pid"
LADSPA_DIR=/usr/lib/ladspa
RNNOISE=/usr/lib/rnnoise-ladspa/librnnoise_ladspa.so
VOICES="normal deep demon chipmunk giant robot alien telephone radio megaphone arcade cave stadium jet choir underwater bad-signal echo"
mkdir -p "$DIR"
# Run by an update (runuser) the sound server's address is not set: it is in the runtime folder.
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"

ensure_clips() {
  [ -s "$CLIPS" ] || printf 'Soundboard clip\t%s\n' "$FIRST_CLIP" > "$CLIPS"
}

stack_on() { [ "$(cat "$DIR/stack" 2>/dev/null || echo off)" = on ]; }
set_stack() {
  local now; now=$(cat "$DIR/stack" 2>/dev/null || echo off)
  case "${1:-}" in
    on|off) now=$1 ;;
    toggle) if [ "$now" = on ]; then now=off; else now=on; fi ;;
    "") echo "$now"; return 0 ;;
    *) echo "stack: on, off or toggle" >&2; return 2 ;;
  esac
  mkdir -p "$DIR"; echo "$now" > "$DIR/stack"; echo "$now"
}
mix_on() { [ "$(cat "$DIR/mix" 2>/dev/null || echo on)" != off ]; }
voice() { local v; v=$(cat "$DIR/voice" 2>/dev/null); case " $VOICES " in *" $v "*) echo "$v" ;; *) echo normal ;; esac; }
noise() { local n; n=$(cat "$DIR/noise" 2>/dev/null); case "$n" in off|light|medium|strong) echo "$n" ;; *) echo off ;; esac; }
voice_wanted() { [ "$(voice)" != normal ] || [ "$(noise)" != off ]; }
# The virtual microphone is there while clips, a voice effect or noise cancelling need it.
graph_wanted() { mix_on || voice_wanted; }

has_node() {  # has_node sinks|sources NAME
  pactl list short "$1" 2>/dev/null | cut -f2 | grep -qx "$2"
}

# Real microphones, best first: a port that is there (not an empty headset jack), then the sound
# system's own ranking (Nova OS ranks the laptop's microphone array highest).
real_mics() {
  pactl -f json list sources 2>/dev/null | python3 -c '
import json, sys
try: data = json.load(sys.stdin)
except Exception: data = []
out = []
for s in data:
    n = s.get("name", "")
    if n.startswith("gooner_") or n.endswith(".monitor"):
        continue
    port = next((p for p in s.get("ports", []) if p.get("name") == s.get("active_port")), {})
    unavailable = port.get("availability") == "not available"
    try: prio = int((s.get("properties") or {}).get("priority.session", 0))
    except ValueError: prio = 0
    out.append((unavailable, -prio, n))
for _u, _p, n in sorted(out): print(n)'
}

real_mic() {
  local m best
  m=$(cat "$DIR/real-mic" 2>/dev/null)
  best=$(real_mics)
  # The one chosen before, while it is there and not an empty jack.
  if [ -n "$m" ] && printf '%s\n' "$best" | grep -qx "$m" && ! mic_unavailable "$m"; then echo "$m"; return; fi
  m=$(pactl get-default-source 2>/dev/null)
  if printf '%s\n' "$best" | grep -qx "$m" && ! mic_unavailable "$m"; then echo "$m"; return; fi
  printf '%s\n' "$best" | head -n1
}

mic_unavailable() {  # the microphone's port says nothing is plugged in
  pactl -f json list sources 2>/dev/null | python3 -c '
import json, sys
for s in json.load(sys.stdin):
    if s.get("name") == sys.argv[1]:
        port = next((p for p in s.get("ports", []) if p.get("name") == s.get("active_port")), {})
        sys.exit(0 if port.get("availability") == "not available" else 1)
sys.exit(1)' "$1" 2>/dev/null
}

# Mute is the mix's own (all you send); the real microphone always stays on and audible, so you
# can talk over the clips. A mute or a zero level left on it from before moves to the mix.
free_real_mic() {
  local m="$1"
  # Every microphone is muted (mic-mute): starting the soundboard must not unmute one.
  [ -e "${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/nova-mic-muted" ] && return 0
  if pactl get-source-mute "$m" 2>/dev/null | grep -q yes; then
    pactl set-source-mute "$m" 0
    pactl set-source-mute $SRC 1
  fi
  local lvl
  lvl=$(pactl get-source-volume "$m" 2>/dev/null | grep -o '[0-9]*%' | tr -d % | sort -n | tail -n1)
  [ -n "$lvl" ] && [ "$lvl" -lt 10 ] && pactl set-source-volume "$m" 100%
  return 0
}

mic_target() { if graph_wanted && has_node sources $SRC; then echo $SRC; else pactl get-default-source 2>/dev/null; fi; }

mic_mute() {  # on|off|toggle|get
  local t want
  t=$(mic_target)
  case "$1" in
    get) pactl get-source-mute "$t" 2>/dev/null | grep -q yes && echo on || echo off; return ;;
    toggle) pactl get-source-mute "$t" 2>/dev/null | grep -q yes && want=off || want=on ;;
    *) want=$1 ;;
  esac
  pactl set-source-mute "$t" "$([ "$want" = on ] && echo 1 || echo 0)"
  # Unmuting always reaches the real microphone too.
  if [ "$want" = off ] && [ "$t" = $SRC ]; then pactl set-source-mute "$(real_mic)" 0 2>/dev/null; fi
  echo "$want"
}

our_modules() { pactl list short modules 2>/dev/null | grep -E "gooner_(soundboard|mic)" | cut -f1; }

teardown() {
  local m
  m=$(real_mic)
  for id in $(our_modules); do pactl unload-module "$id" 2>/dev/null; done
  voice_stop
  [ -n "$m" ] && [ "$(pactl get-default-source 2>/dev/null)" != "$m" ] && pactl set-default-source "$m" 2>/dev/null
  return 0
}

# --- voice effects and noise cancelling -----------------------------------------------------------
# The filter graph for the chosen voice and noise level, in PipeWire's filter-chain format.
voice_graph() {
  local nodes="" links="" first="" last="" vad=""
  add() {  # add NAME "node text" INPUT OUTPUT
    nodes="$nodes $2"
    if [ -n "$last" ]; then links="$links { output = \"$last\" input = \"$1:$3\" }"; else first="$1:$3"; fi
    last="$1:$4"
  }
  case "$(noise)" in light) vad=40 ;; medium) vad=70 ;; strong) vad=92 ;; esac
  if [ -n "$vad" ] && [ -f "$RNNOISE" ]; then
    add rnnoise "{ type = ladspa name = rnnoise plugin = \"$RNNOISE\" label = noise_suppressor_mono control = { \"VAD Threshold (%)\" = $vad.0 \"VAD Grace Period (ms)\" = 200 } }" Input Output
  fi
  pitch() { add pitch "{ type = ladspa name = pitch plugin = \"$LADSPA_DIR/am_pitchshift_1433.so\" label = amPitchshift control = { \"Pitch shift\" = $1 } }" Input Output; }
  low() { add "$1" "{ type = builtin name = $1 label = bq_lowpass control = { \"Freq\" = $2 } }" In Out; }
  high() { add "$1" "{ type = builtin name = $1 label = bq_highpass control = { \"Freq\" = $2 } }" In Out; }
  swh() {  # swh NAME FILE LABEL "controls" [OUTPUT]: one of the SWH LADSPA plugins
    add "$1" "{ type = ladspa name = $1 plugin = \"$LADSPA_DIR/$2.so\" label = $3 control = { $4 } }" Input "${5:-Output}"
  }
  ring() { swh "$1" ringmod_1188 ringmod_1i1o1l "\"Modulation depth (0=none, 1=AM, 2=RM)\" = $2 \"Frequency (Hz)\" = $3 \"Sine level\" = 1.0 \"Triangle level\" = 0.0 \"Sawtooth level\" = 0.0 \"Square level\" = 0.0"; }
  drive() { swh "$1" foverdrive_1196 foverdrive "\"Drive level\" = $2"; }
  crush() { swh "$1" decimator_1202 decimator "\"Bit depth\" = $2 \"Sample rate (Hz)\" = $3"; }
  reverb() { swh "$1" plate_1423 plate "\"Reverb time\" = $2 \"Damping\" = $3 \"Dry/wet mix\" = $4" "Left output"; }
  case "$(voice)" in
    deep) pitch 0.75 ;;
    demon) pitch 0.6; low demonlow 2500.0; drive demondrive 2.0 ;;
    chipmunk) pitch 1.7 ;;
    giant) pitch 0.5; reverb giantverb 3.0 0.5 0.3 ;;
    robot) ring robotring 2.0 50.0; high robothigh 300.0 ;;
    alien) pitch 1.3; ring alienring 1.0 400.0 ;;
    telephone) high phonehigh 400.0; low phonelow 3400.0; crush phonecrush 12.0 8000.0 ;;
    radio) high radiohigh 500.0; low radiolow 3000.0; drive radiodrive 1.5 ;;
    megaphone) high megahigh 700.0; low megalow 2800.0; drive megadrive 4.0 ;;
    arcade) crush arcadecrush 5.0 7000.0 ;;
    cave) reverb caveverb 5.0 0.3 0.45 ;;
    stadium) reverb stadiumverb 8.0 0.6 0.55; high stadiumhigh 150.0 ;;
    jet) swh jet flanger_1191 flanger "\"Delay base (ms)\" = 2.0 \"Max slowdown (ms)\" = 4.0 \"LFO frequency (Hz)\" = 0.4 \"Feedback\" = 0.7" ;;
    choir) swh choir multivoice_chorus_1201 multivoiceChorus "\"Number of voices\" = 4.0 \"Delay base (ms)\" = 12.0 \"Voice separation (ms)\" = 2.0 \"Detune (%)\" = 3.0 \"LFO frequency (Hz)\" = 6.0 \"Output attenuation (dB)\" = -6.0" ;;
    underwater) low waterlow 450.0; swh waterflange flanger_1191 flanger "\"Delay base (ms)\" = 6.0 \"Max slowdown (ms)\" = 6.0 \"LFO frequency (Hz)\" = 0.2 \"Feedback\" = 0.5" ;;
    bad-signal) swh badgsm gsm_1215 gsm "\"Dry/wet mix\" = 1.0 \"Number of passes\" = 2.0 \"Error rate (bits/block)\" = 10.0"; high badhigh 300.0 ;;
    echo)
      add echodry "{ type = builtin name = echodry label = copy }" In Out
      nodes="$nodes { type = builtin name = echodelay label = delay config = { \"max-delay\" = 1.0 } control = { \"Delay (s)\" = 0.28 } }"
      nodes="$nodes { type = builtin name = echomix label = mixer control = { \"Gain 1\" = 1.0 \"Gain 2\" = 0.45 } }"
      links="$links { output = \"echodry:Out\" input = \"echodelay:In\" } { output = \"echodry:Out\" input = \"echomix:In 1\" } { output = \"echodelay:Out\" input = \"echomix:In 2\" }"
      last="echomix:Out" ;;
  esac
  # Nothing chosen (or the plugins are missing): a plain copy, so the graph is never empty.
  [ -n "$first" ] || add plain "{ type = builtin name = plain label = copy }" In Out
  printf 'nodes = [ %s ]\nlinks = [ %s ]\ninputs = [ "%s" ]\noutputs = [ "%s" ]\n' "$nodes" "$links" "$first" "$last"
}

voice_running() { [ -f "$VOICE_PID" ] && kill -0 "$(cat "$VOICE_PID")" 2>/dev/null && has_node sinks $VOICE; }

voice_stop() {
  [ -f "$VOICE_PID" ] && kill "$(cat "$VOICE_PID")" 2>/dev/null
  rm -f "$VOICE_PID" "$DIR/.voice-running"
  return 0
}

# Starts (or restarts, when the choice changed) the voice filter. Its output plays into the mix.
voice_start() {
  local want conf i
  voice_wanted && has_node sinks $MIX || { voice_stop; return 0; }
  want="$(voice) $(noise)"
  if voice_running && [ "$(cat "$DIR/.voice-running" 2>/dev/null)" = "$want" ]; then return 0; fi
  voice_stop
  conf="$XDG_RUNTIME_DIR/gooner-voice.conf"
  cat > "$conf" <<CONF
context.properties = { log.level = 0 }
context.spa-libs = { audio.convert.* = audioconvert/libspa-audioconvert support.* = support/libspa-support }
context.modules = [
  { name = libpipewire-module-rt args = { nice.level = -11 } flags = [ ifexists nofail ] }
  { name = libpipewire-module-protocol-native }
  { name = libpipewire-module-client-node }
  { name = libpipewire-module-adapter }
  { name = libpipewire-module-filter-chain
    args = {
      node.description = "Voice effects"
      media.name = "Voice effects"
      filter.graph = {
$(voice_graph)
      }
      audio.channels = 1
      audio.position = [ MONO ]
      capture.props = { node.name = "$VOICE" media.class = Audio/Sink priority.session = 0 node.passive = false }
      playback.props = { node.name = "gooner_voice_out" target.object = "$BUS" node.dont-reconnect = false stream.dont-remix = false }
    }
  }
]
CONF
  setsid pipewire -c "$conf" >/dev/null 2>&1 < /dev/null &
  echo $! > "$VOICE_PID"
  echo "$want" > "$DIR/.voice-running"
  for i in $(seq 1 25); do has_node sinks $VOICE && break; sleep 0.2; done
  has_node sinks $VOICE || { echo "voice effects could not start" >&2; voice_stop; return 1; }
}

# Where the microphone goes: through the voice filter when it runs, else straight into the mix.
mic_sink() { if voice_wanted && voice_running; then echo $VOICE; else echo $MIX; fi; }

# The loopbacks that carry a real microphone (never the clips' loopbacks).
mic_links() {
  pactl list short modules 2>/dev/null | awk -F'\t' -v sb="$SB.monitor" -v bus="$BUS.monitor" -v mix="$MIX" -v voice="$VOICE" \
    '$2 == "module-loopback" && $3 !~ ("source=" sb) && $3 !~ ("source=" bus) && ($3 ~ ("sink=" mix " ") || $3 ~ ("sink=" voice " ")) {print $1 "\t" $3}'
}

# Feeds microphone M into the voice filter or the mix. Only this link changes: the virtual
# microphone apps record from stays, so a headset going in or out never cuts anyone off.
link_mic() {
  local m="$1" target id args ok=""
  target=$(mic_sink)
  while IFS=$'\t' read -r id args; do
    [ -n "$id" ] || continue
    case "$args" in
      *"source=$m sink=$target "*) [ -z "$ok" ] && ok=1 && continue ;;
    esac
    pactl unload-module "$id" 2>/dev/null
  done <<< "$(mic_links)"
  [ -n "$ok" ] && return 0
  load module-loopback source="$m" sink="$target" source_dont_move=true sink_dont_move=true latency_msec=20 \
       "sink_input_properties='media.name=\"Microphone to soundboard mix\"'"
}

load() { pactl load-module "$@" >/dev/null 2>&1; }

# The voice filter plays into this; it goes on into the mix (and to your ears with hear on).
voice_bus() {
  load module-null-sink sink_name=$BUS channel_map=mono \
       "sink_properties='device.description=\"Your voice with effects\"'"
  load module-loopback source=$BUS.monitor sink=$MIX source_dont_move=true sink_dont_move=true latency_msec=20 \
       "sink_input_properties='media.name=\"Voice effects to soundboard mix\"'"
}

setup() {
  graph_wanted || { teardown; hear_sync; return 0; }
  command -v pactl >/dev/null 2>&1 || { echo "pactl is missing (pulseaudio-utils)" >&2; return 1; }
  local mic i
  # At sign-in the microphone can appear a few seconds after the sound server.
  for i in $(seq 1 20); do
    mic=$(real_mic)
    [ -n "$mic" ] && break
    sleep 1
  done
  # No microphone at all: leave the default input alone (a mix of clips only would silence you).
  [ -n "$mic" ] || { echo "no microphone found; soundboard plays to the speakers only" >&2; return 1; }
  # Remember the real microphone before the mix becomes the default input.
  [ -n "$mic" ] && echo "$mic" > "$DIR/real-mic"
  # Already built: only the microphone link and the voice filter are brought up to date, so
  # apps recording from "Microphone and soundboard" keep their stream.
  if has_node sinks $SB && has_node sinks $MIX && has_node sources $SRC; then
    has_node sinks $BUS || voice_bus   # a graph from before the bus existed
    voice_start
    link_mic "$mic"
    clips_to_mix
    hear_sync
    return 0
  fi
  # Start clean (an earlier sign-in or a sound server restart can leave half a graph).
  for id in $(our_modules); do pactl unload-module "$id" 2>/dev/null; done
  load module-null-sink sink_name=$SB channel_map=front-left,front-right \
       "sink_properties='device.description=\"Soundboard clips\"'" || return 1
  load module-null-sink sink_name=$MIX channel_map=front-left,front-right \
       "sink_properties='device.description=\"Soundboard mic mix\"'"
  voice_bus
  # The clips to the speakers (whatever the default output is, and it follows changes).
  load module-loopback source=$SB.monitor source_dont_move=true latency_msec=30 \
       "sink_input_properties='media.name=\"Soundboard to speakers\"'"
  # The clips (when they go to the microphone) and the real microphone into the mix.
  clips_to_mix
  voice_start
  link_mic "$mic"
  # What apps record from: a real source, as some apps hide monitors.
  load module-remap-source source_name=$SRC master=$MIX.monitor channel_map=front-left,front-right \
       "source_properties='device.description=\"Microphone and soundboard\"'"
  has_node sources $SRC || return 1
  free_real_mic "$mic"
  pactl set-default-source $SRC
  hear_sync
  return 0
}

# --- hear yourself ---------------------------------------------------------------------------------
# A loopback to the speakers or headphones of what you send, without the clips (they already play
# there): the voice filter's output while it runs, else the real microphone.
hear_on() { [ "$(cat "$DIR/hear" 2>/dev/null || echo off)" = on ]; }
hear_links() { pactl list short modules 2>/dev/null | awk -F'\t' '$2 == "module-loopback" && $3 ~ /Hear yourself/ {print $1 "\t" $3}'; }
hear_sync() {
  local want="" id args ok=""
  if hear_on; then
    if voice_wanted && voice_running && has_node sinks $BUS; then want="$BUS.monitor"; else want=$(real_mic); fi
  fi
  while IFS=$'\t' read -r id args; do
    [ -n "$id" ] || continue
    if [ -n "$want" ] && [ -z "$ok" ] && [[ "$args" == *"source=$want "* ]]; then ok=1; continue; fi
    pactl unload-module "$id" 2>/dev/null
  done <<< "$(hear_links)"
  [ -z "$want" ] || [ -n "$ok" ] && return 0
  load module-loopback source="$want" source_dont_move=true latency_msec=20 \
       "sink_input_properties='media.name=\"Hear yourself\"'"
}
set_hear() {
  local now; now=$(hear_on && echo on || echo off)
  case "${1:-}" in
    on|off) now=$1 ;;
    toggle) if [ "$now" = on ]; then now=off; else now=on; fi ;;
    "") echo "$now"; return 0 ;;
    *) echo "hear: on, off or toggle" >&2; return 2 ;;
  esac
  mkdir -p "$DIR"; echo "$now" > "$DIR/hear"
  hear_sync
  if [ "$now" = on ]; then linda-speak "Hearing yourself. Use headphones, or the speakers will echo"; else linda-speak "Not hearing yourself"; fi
  echo "$now"
}

# The clips' loopback into the mix: there while "clips into the microphone" is on.
clips_to_mix() {
  local id
  id=$(pactl list short modules 2>/dev/null | awk -F'\t' -v sb="$SB.monitor" -v mix="$MIX" \
    '$2 == "module-loopback" && $3 ~ ("source=" sb) && $3 ~ ("sink=" mix " ") {print $1; exit}')
  if mix_on; then
    [ -n "$id" ] || load module-loopback source=$SB.monitor sink=$MIX source_dont_move=true sink_dont_move=true latency_msec=30 \
       "sink_input_properties='media.name=\"Soundboard to microphone\"'"
  else
    [ -n "$id" ] && pactl unload-module "$id" 2>/dev/null
  fi
  return 0
}

set_mic() {
  local m="$1"
  case "$m" in gooner_*|*.monitor|"") echo "not a microphone: $m" >&2; return 2 ;; esac
  echo "$m" > "$DIR/real-mic"
  if graph_wanted; then setup; pactl set-default-source $SRC 2>/dev/null; else pactl set-default-source "$m"; fi
}

set_voice() {  # NAME, next or previous; Linda says the new one
  local cur list i n want
  cur=$(voice); read -ra list <<< "$VOICES"; n=${#list[@]}
  for i in "${!list[@]}"; do [ "${list[$i]}" = "$cur" ] && break; done
  case "${1:-next}" in
    next) want=${list[$(( (i + 1) % n ))]} ;;
    previous) want=${list[$(( (i + n - 1) % n ))]} ;;
    *) case " $VOICES " in *" $1 "*) want=$1 ;; *) echo "voices: $VOICES" >&2; return 2 ;; esac ;;
  esac
  echo "$want" > "$DIR/voice"
  setup >/dev/null 2>&1
  pactl set-default-source $SRC 2>/dev/null
  if [ "$want" = normal ]; then linda-speak "Normal voice"; else linda-speak "Voice: ${want//-/ }"; fi
}

set_noise() {
  case "${1:-}" in off|light|medium|strong) ;; *) noise; return 0 ;; esac
  echo "$1" > "$DIR/noise"
  setup >/dev/null 2>&1
  if [ "$1" = off ]; then linda-speak "Noise cancelling off"; else linda-speak "Noise cancelling $1"; fi
}

PIDS="${XDG_RUNTIME_DIR:-/tmp}/gooner-soundboard.pid"
stop() {  # each clip runs in its own process group
  local pid
  for pid in $(cat "$PIDS" 2>/dev/null); do kill -- "-$pid" 2>/dev/null; done
  rm -f "$PIDS"
  return 0
}

play_file() {
  local f="$1" target=""
  [ -f "$f" ] || { echo "no such clip: $f" >&2; return 1; }
  if mix_on; then
    has_node sinks $SB || setup
    has_node sinks $SB && target=$SB
  fi
  stack_on || stop
  # pw-play reads most formats (libsndfile, MP3 included); GStreamer plays anything else.
  setsid bash -c '
    f=$1; t=$2
    if [ -n "$t" ]; then
      pw-play --target="$t" "$f" 2>/dev/null && exit 0
      gst-launch-1.0 -q playbin uri="file://$(realpath "$f")" audio-sink="pulsesink device=$t " >/dev/null 2>&1 && exit 0
      PULSE_SINK=$t gst-play-1.0 --no-interactive -q "$f" >/dev/null 2>&1
    else
      pw-play "$f" 2>/dev/null || gst-play-1.0 --no-interactive -q "$f" >/dev/null 2>&1
    fi' --gooner-soundboard-clip "$f" "$target" >/dev/null 2>&1 < /dev/null &
  echo $! >> "$PIDS"
}

# Keeps "Microphone and soundboard" the default input with nothing to do: when another microphone
# becomes the default (a headset plugged in, or one picked in GNOME's Sound settings), that one
# feeds the mix instead and the mix is the default again. Rebuilds after a sound server restart.
keep_default() {
  graph_wanted || return 0
  has_node sources $SRC || { setup; return 0; }
  # The voice filter died (or was never started): bring it back and relink the microphone.
  if voice_wanted && ! voice_running; then setup; fi
  local d m
  feeds() { pactl list short modules 2>/dev/null | grep -qF "source=$1 sink=$(mic_sink) "; }
  d=$(pactl get-default-source 2>/dev/null)
  case "$d" in
    ""|"$SRC"|gooner_*|*.monitor)
      # The mix is the default: make sure a microphone that is still there feeds it (an
      # unplugged headset leaves the internal microphone).
      m=$(real_mic)
      [ -n "$m" ] && ! feeds "$m" && set_mic "$m"
      return 0 ;;
  esac
  if [ "$d" != "$(cat "$DIR/real-mic" 2>/dev/null)" ] || ! feeds "$d"; then
    set_mic "$d"      # rebuilds the mix from this microphone and makes the mix the default
  else
    pactl set-default-source $SRC
  fi
}

watch() {
  # One watcher per sign-in.
  local lock="$XDG_RUNTIME_DIR/gooner-soundboard.watch.lock"
  exec 9>"$lock"
  flock -n 9 || exit 0
  # Stops once this sign-in is over (its runtime folder, and the lock in it, are gone).
  while [ -e "$lock" ]; do
    setup >/dev/null 2>&1 || true
    keep_default
    novaos-sound keep >/dev/null 2>&1
    # Wake on default-device and device-list changes; pactl exits if the sound server restarts.
    pactl subscribe 2>/dev/null | while read -r line; do
      case "$line" in
        *"on server"*|*"'new' on source"*|*"'remove' on source"*|*"'new' on sink #"*|*"'remove' on sink #"*)
          sleep 1; keep_default; novaos-sound keep >/dev/null 2>&1 ;;
      esac
    done
    sleep 3
  done
}

case "${1:-}" in
  setup) setup ;;
  watch) watch ;;
  teardown) teardown ;;
  play)
    ensure_clips
    n="${2:-1}"
    line=$(sed -n "${n}p" "$CLIPS")
    [ -n "$line" ] || { linda-speak "No clip $n" >/dev/null 2>&1; exit 1; }
    play_file "${line#*$'\t'}" ;;
  play-file) play_file "${2:?file}" ;;
  stop) stop ;;
  stack) set_stack "${2:-}" ;;
  hear) set_hear "${2:-}" ;;
  mix)
    case "${2:-}" in
      on) echo on > "$DIR/mix"; setup ;;
      off) echo off > "$DIR/mix"; setup ;;
      *) mix_on && echo on || echo off ;;
    esac ;;
  mic) set_mic "${2:-}" ;;
  voice) if [ -n "${2:-}" ]; then set_voice "$2"; else voice; fi ;;
  voices) printf '%s\n' $VOICES ;;
  noise) set_noise "${2:-}" ;;
  real-mic) real_mic ;;
  mic-mute) mic_mute "${2:-toggle}" ;;
  list) ensure_clips; cat "$CLIPS" ;;
  status)
    echo "mix: $(mix_on && echo on || echo off)"
    echo "voice: $(voice), noise cancelling: $(noise), filter: $(voice_running && echo running || echo off)"
    echo "hear yourself: $(hear_on && echo on || echo off)"
    echo "real microphone: $(real_mic)"
    echo "default input: $(pactl get-default-source 2>/dev/null)"
    has_node sinks $SB && echo "graph: up" || echo "graph: down" ;;
  *) echo "usage: novaos-soundboard setup|watch|teardown|play N|play-file F|stop|mix on|off|voice [NAME|next|previous]|voices|noise [off|light|medium|strong]|mic SOURCE|real-mic|mic-mute on|off|toggle|get|list|status" >&2; exit 2 ;;
esac
