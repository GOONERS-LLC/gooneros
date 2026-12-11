#!/usr/bin/env bash
# Piper voices (Alan medium by default) for Speech Dispatcher, so Linda and everything else that
# speaks can use them.
#
#   novaos-piper serve        the per-user speech server: keeps the voice loaded, so speech
#                               starts at once (novaos-piper.service, at sign-in)
#   novaos-piper say <rate>   speak stdin; <rate> is Speech Dispatcher's -100..100. Used by the
#                               "piper" Speech Dispatcher module (/etc/speech-dispatcher/modules/piper.conf)
#
# The Nix wrapper sets where Piper lives:
#   NOVAOS_PIPER_PYTHON  a Python with piper-tts
#   NOVAOS_PIPER_BIN     the piper command (direct fallback when no server answers)
#   NOVAOS_PIPER_DIR     the voices directory
# Without the server running, speaking still works, just slower to start.
PIPER_PYTHON="${NOVAOS_PIPER_PYTHON:?set by the Nix wrapper}"
PIPER_BIN="${NOVAOS_PIPER_BIN:?set by the Nix wrapper}"
PIPER_VOICES="${NOVAOS_PIPER_DIR:?set by the Nix wrapper}"
VOICE="${NOVAOS_PIPER_VOICE:-en_GB-alan-medium}"
SOCK="${XDG_RUNTIME_DIR:-/tmp}/novaos-piper.sock"
export NOVAOS_PIPER_SOCK="$SOCK" NOVAOS_PIPER_VOICE="$VOICE" NOVAOS_PIPER_DIR="$PIPER_VOICES" NOVAOS_PIPER_BIN="$PIPER_BIN"

case "${1:-}" in
serve)
  exec "$PIPER_PYTHON" -u - <<'PY'
import hashlib, json, os, socket, threading, time
from piper import PiperVoice, SynthesisConfig

sock_path = os.environ["NOVAOS_PIPER_SOCK"]
voice_name = os.environ["NOVAOS_PIPER_VOICE"]
voice = PiperVoice.load(os.path.join(os.environ["NOVAOS_PIPER_DIR"], voice_name + ".onnx"))
lock = threading.Lock()

# Phrases said before are kept as audio, so menus, buttons, places and pages Linda has read once are
# instant the next time. Short phrases only, up to CACHE_MAX bytes in all; the least recently used go.
CACHE = os.path.join(os.path.expanduser("~/.cache/novaos/piper"), voice_name)
CACHE_MAX = 2 * 1024 * 1024 * 1024  # 2 GB: about 20,000 phrases spoken instantly
CACHE_TEXT_MAX = 600
try:
    os.makedirs(CACHE, exist_ok=True)
    cache_size = [sum(e.stat().st_size for e in os.scandir(CACHE) if e.is_file())]
except OSError:          # no writable home: speak without remembering
    CACHE_TEXT_MAX = -1
    cache_size = [0]

def cache_path(text, scale):
    return os.path.join(CACHE, hashlib.sha1(f"{scale:.3f}|{text}".encode()).hexdigest() + ".raw")

def trim_cache():
    files = sorted((e for e in os.scandir(CACHE) if e.is_file()), key=lambda e: e.stat().st_atime)
    total = sum(e.stat().st_size for e in files)
    for e in files:
        if total <= CACHE_MAX * 0.8:
            break
        total -= e.stat().st_size
        os.unlink(e.path)
    cache_size[0] = total

def serve(conn):
    with conn:
        line = b""
        while not line.endswith(b"\n"):
            part = conn.recv(65536)
            if not part:
                return
            line += part
        req = json.loads(line)
        text = req.get("text", "")
        scale = float(req.get("length_scale", 1.0))
        path = cache_path(text, scale) if 0 < len(text) <= CACHE_TEXT_MAX else None
        try:
            if path and os.path.exists(path):
                with open(path, "rb") as f:
                    conn.sendall(f.read())
                os.utime(path)                     # recently used
                return
            audio = bytearray()
            with lock:
                for chunk in voice.synthesize(text, syn_config=SynthesisConfig(length_scale=scale)):
                    data = chunk.audio_int16_bytes
                    audio += data
                    conn.sendall(data)
            if path and audio:
              try:
                with open(path + ".tmp", "wb") as f:
                    f.write(audio)
                os.replace(path + ".tmp", path)
                cache_size[0] += len(audio)
                if cache_size[0] > CACHE_MAX:
                    trim_cache()
              except OSError:
                pass
        except (BrokenPipeError, ConnectionResetError):
            pass   # speech was cancelled: nothing half-said is kept

try:
    os.unlink(sock_path)
except FileNotFoundError:
    pass
server = socket.socket(socket.AF_UNIX)
server.bind(sock_path)
os.chmod(sock_path, 0o600)
server.listen(8)
print("ready", voice.config.sample_rate, flush=True)
while True:
    conn, _ = server.accept()
    threading.Thread(target=serve, args=(conn,), daemon=True).start()
PY
  ;;
say)
  rate="${2:-0}"
  # Speech Dispatcher's rate -100..100 as Piper's length scale: 100 is 2.5x as fast, -100 half as fast.
  scale=$(awk -v r="$rate" 'BEGIN { s = 1 - r * 0.006; if (s < 0.3) s = 0.3; printf "%.3f", s }')
  rate_hz=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["audio"]["sample_rate"])' \
            "$PIPER_VOICES/$VOICE.onnx.json" 2>/dev/null || echo 22050)
  # --raw: pw-play reads stdin as a sound file without it and fails.
  play() { pw-play --raw --rate "$rate_hz" --channels 1 --format s16 - 2>/dev/null || aplay -q -r "$rate_hz" -f S16_LE -c 1 -t raw 2>/dev/null; }
  # The server when it answers, Piper directly otherwise (slower to start); raw audio to the speakers.
  python3 -c '
import json, os, socket, sys
text, scale = sys.stdin.read(), sys.argv[1]
out = sys.stdout.buffer
try:
    s = socket.socket(socket.AF_UNIX); s.connect(os.environ["NOVAOS_PIPER_SOCK"])
    s.sendall((json.dumps({"text": text, "length_scale": float(scale)}) + chr(10)).encode())
    while True:
        data = s.recv(16384)
        if not data: break
        out.write(data); out.flush()
except OSError:
    # No server (the sign-in screen, before Linda starts it): Alan speaks directly instead.
    import subprocess
    d = os.environ["NOVAOS_PIPER_DIR"]
    subprocess.run([os.environ["NOVAOS_PIPER_BIN"], "-m", os.environ["NOVAOS_PIPER_VOICE"], "--data-dir", d,
                    "--length-scale", scale, "--output-raw"], input=text.encode(), stdout=out, stderr=subprocess.DEVNULL)
' "$scale" | play
  ;;
*) echo "usage: novaos-piper serve | say <rate>" >&2; exit 2 ;;
esac
