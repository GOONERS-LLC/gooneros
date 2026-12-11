#!/usr/bin/env bash
set -u

CONFIG_DIR="$HOME/.config"
GOONER_DIR="$CONFIG_DIR/novaos"
GESTURES_JSON="$GOONER_DIR/gestures.json"
LIBINPUT_CONF="$CONFIG_DIR/libinput-gestures.conf"
AUTOSTART_DIR="$CONFIG_DIR/autostart"
AUTOSTART_FILE="$AUTOSTART_DIR/novaos-gestures.desktop"

mkdir -p "$GOONER_DIR" "$AUTOSTART_DIR"

write_defaults() {
  if [ ! -f "$GESTURES_JSON" ]; then
    cat > "$GESTURES_JSON" <<'JSON'
[
  {"enabled":true,"type":"swipe","direction":"up","fingers":3,"name":"Activities Overview","command":"xdotool key Super_L"},
  {"enabled":true,"type":"swipe","direction":"down","fingers":3,"name":"Show Desktop","command":"xdotool key Super_L+d"},
  {"enabled":true,"type":"swipe","direction":"left","fingers":3,"name":"Next Workspace","command":"xdotool key Ctrl+Alt+Right"},
  {"enabled":true,"type":"swipe","direction":"right","fingers":3,"name":"Previous Workspace","command":"xdotool key Ctrl+Alt+Left"}
]
JSON
  fi
}

render_config() {
  write_defaults
  python3 - "$GESTURES_JSON" "$LIBINPUT_CONF" <<'PY'
import json
import shlex
import sys
from pathlib import Path

src = Path(sys.argv[1])
dst = Path(sys.argv[2])
try:
    gestures = json.loads(src.read_text(encoding="utf-8"))
except Exception:
    gestures = []

lines = [
    "# Written by novaos-gestures. Change gestures in Nova Settings, Stream deck & touchpad.",
    "# Format: gesture <type> <direction> <fingers> <command>",
]
valid_types = {"swipe", "pinch"}
valid_directions = {"up", "down", "left", "right", "in", "out"}
for item in gestures:
    if not item.get("enabled", True):
        continue
    gtype = str(item.get("type", "swipe")).lower()
    direction = str(item.get("direction", "up")).lower()
    try:
        fingers = int(item.get("fingers", 3))
    except Exception:
        fingers = 3
    command = str(item.get("command", "")).strip()
    if gtype not in valid_types or direction not in valid_directions or fingers not in (2, 3, 4, 5) or not command:
        continue
    lines.append(f"gesture {gtype} {direction} {fingers} {command}")

dst.write_text("\n".join(lines) + "\n", encoding="utf-8")
PY
}

install_autostart() {
  cat > "$AUTOSTART_FILE" <<'EOF'
[Desktop Entry]
Type=Application
Exec=novaos-gestures start
Hidden=false
NoDisplay=true
X-GNOME-Autostart-enabled=true
Name=Nova OS Gestures
Comment=Applies custom Nova OS trackpad gestures
EOF
}

start_gestures() {
  if command -v libinput-gestures-setup >/dev/null 2>&1; then
    libinput-gestures-setup autostart >/dev/null 2>&1 || true
    libinput-gestures-setup restart >/dev/null 2>&1 || libinput-gestures-setup start >/dev/null 2>&1 || true
  elif command -v libinput-gestures >/dev/null 2>&1; then
    pkill -u "$USER" -x libinput-gestures >/dev/null 2>&1 || true
    (libinput-gestures >/dev/null 2>&1 &)
  else
    notify-send "Nova OS Gestures" "Install libinput-gestures to use custom trackpad gestures." 2>/dev/null || true
    return 1
  fi
}

case "${1:-apply}" in
  apply)
    render_config
    install_autostart
    ;;
  start)
    render_config
    start_gestures
    ;;
  restart)
    render_config
    install_autostart
    start_gestures
    ;;
  *)
    echo "Usage: novaos-gestures [apply|start|restart]"
    exit 2
    ;;
esac