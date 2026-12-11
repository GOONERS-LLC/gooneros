#!/bin/bash
# Spoken Notification Daemon - speaks GNOME notifications as they appear
# Toggle on/off with Super+Shift+N
# Runs in background - starts at login

CONFIG_DIR="$HOME/.config/novaos-a11y"
PID_FILE="$CONFIG_DIR/notification-daemon.pid"
LOG_FILE="$CONFIG_DIR/notification-daemon.log"

mkdir -p "$CONFIG_DIR"

start() {
  if [ -f "$PID_FILE" ] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
    notify-send "Notification Daemon" "Already running"
    exit 0
  fi

  # Start the dbus monitor in background
  (
    while true; do
      dbus-monitor --session "interface='org.freedesktop.Notifications'" 2>/dev/null | while read -r line; do
        if echo "$line" | grep -q "string"; then
          msg=$(echo "$line" | sed 's/.*string "//' | sed 's/"$//')
          if [ -n "$msg" ] && [ ${#msg} -lt 200 ]; then
            if command -v linda-speak >/dev/null 2>&1; then
              linda-speak -e "$msg" 2>/dev/null || espeak-ng "$msg" 2>/dev/null || true
            elif command -v espeak-ng >/dev/null 2>&1; then
              espeak-ng "$msg" 2>/dev/null || true
            fi
          fi
        fi
      done
    done
  ) &

  echo $! > "$PID_FILE"
  notify-send "Notification Daemon" "Started - notifications will be spoken"
}

stop() {
  if [ -f "$PID_FILE" ]; then
    pid=$(cat "$PID_FILE")
    kill "$pid" 2>/dev/null || true
    rm -f "$PID_FILE"
    notify-send "Notification Daemon" "Stopped"
  else
    notify-send "Notification Daemon" "Not running"
  fi
}

status() {
  if [ -f "$PID_FILE" ] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
    echo "running"
    return 0
  fi
  echo "stopped"
  return 1
}

case "${1:-toggle}" in
  start) start ;;
  stop) stop ;;
  status) status ;;
  toggle)
    if status >/dev/null; then stop; else start; fi
    ;;
  *) echo "Usage: $0 {start|stop|toggle|status}" ;;
esac
