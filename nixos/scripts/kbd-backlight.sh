#!/bin/bash
# Keyboard Backlight Toggle
# Cycles through brightness levels: 0 → 1 → 2 → ... → max → 0
# Supports sysfs (standard), openrgb, asusctl
# Bind to F4

CONF="/etc/novaos/hardware.json"
TYPE="none"
KBD_PATH=""
KBD_MAX=0

if [ -f "$CONF" ]; then
  if command -v jq >/dev/null 2>&1; then
    TYPE=$(jq -r '.type // "none"' "$CONF")
    KBD_PATH=$(jq -r '.path // empty' "$CONF")
    KBD_MAX=$(jq -r '.max_brightness // 0' "$CONF")
  else
    TYPE=$(grep -o '"type":"[^"]*"' "$CONF" | head -1 | cut -d'"' -f4)
    KBD_PATH=$(grep -o '"path":"[^"]*"' "$CONF" | head -1 | cut -d'"' -f4)
    KBD_MAX=$(grep -o '"max_brightness":[0-9]*' "$CONF" | head -1 | cut -d: -f2)
  fi
fi

# Fallback: detect on the fly
if [ "$TYPE" = "none" ]; then
  for d in /sys/class/leds/*:kbd_backlight; do
    if [ -d "$d" ] && [ -f "$d/brightness" ]; then
      KBD_PATH="$d"
      KBD_MAX=$(cat "$d/max_brightness" 2>/dev/null || echo 3)
      TYPE="sysfs"
      break
    fi
  done
fi

notify() { notify-send "Keyboard Backlight" "$1" 2>/dev/null || true; }

case "$TYPE" in
  sysfs)
    [ -z "$KBD_PATH" ] && { notify "No backlight device found"; exit 1; }
    CURRENT=$(cat "$KBD_PATH/brightness" 2>/dev/null || echo 0)
    NEXT=$(( (CURRENT + 1) % (KBD_MAX + 1) ))
    echo "$NEXT" > "$KBD_PATH/brightness" 2>/dev/null || { notify "Need root for backlight"; exit 1; }
    if [ "$NEXT" -eq 0 ]; then
      notify "Off"
    else
      notify "Level $NEXT/$KBD_MAX"
    fi
    ;;
  openrgb)
    openrgb --noautoconnect --mode static --color ff0000 --brightness 100 2>/dev/null || notify "openrgb not connected"
    ;;
  asusctl)
    asusctl led-mode --next 2>/dev/null || notify "asusctl failed"
    ;;
  *)
    notify "No keyboard backlight detected"
    exit 1
    ;;
esac
