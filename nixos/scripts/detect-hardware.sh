#!/bin/bash
# Hardware Detection for Nova OS
# Detects keyboard backlight, camera, touchpad, audio, GPU, CPU and outputs /etc/gooner/hardware.json
# Run: bash detect-hardware.sh
set -euo pipefail

CONF_DIR="/etc/gooner"
mkdir -p "$CONF_DIR"

# --- Keyboard Backlight ---
KBD_PATH=""
KBD_TYPE="none"
KBD_MAX=0
for d in /sys/class/leds/*:kbd_backlight; do
  if [ -d "$d" ] && [ -f "$d/brightness" ] && [ -f "$d/max_brightness" ]; then
    KBD_PATH="$d"
    KBD_MAX=$(cat "$d/max_brightness" 2>/dev/null || echo 0)
    KBD_TYPE="sysfs"
    break
  fi
done
# Check for RGB vendors
if [ "$KBD_TYPE" = "none" ]; then
  command -v openrgb >/dev/null 2>&1 && KBD_TYPE="openrgb"
  command -v asusctl >/dev/null 2>&1 && KBD_TYPE="asusctl"
  lsmod 2>/dev/null | grep -q "legion_laptop" && KBD_TYPE="legion"
fi

# --- Camera ---
CAMERA="false"
ls /sys/class/video4linux/video* 2>/dev/null | grep -q . && CAMERA="true"
if [ "$CAMERA" = "false" ]; then
  lsusb 2>/dev/null | grep -qi "camera\|webcam\|uvc" && CAMERA="true"
fi

# --- Touchpad ---
TOUCHPAD="false"
grep -q "touchpad" /proc/bus/input/devices 2>/dev/null && TOUCHPAD="true"

# --- Audio ---
# Default sink name
DEFAULT_SINK=""
command -v pactl >/dev/null 2>&1 && DEFAULT_SINK=$(pactl get-default-sink 2>/dev/null || echo "")

# --- GPU ---
GPU=""
if command -v lspci >/dev/null 2>&1; then
  GPU=$(lspci 2>/dev/null | grep -i "vga\|3d\|display" | head -1 | cut -d: -f3- | sed 's/^ //')
fi
if [ -z "$GPU" ] && command -v glxinfo >/dev/null 2>&1; then
  GPU=$(glxinfo 2>/dev/null | grep "OpenGL renderer" | cut -d: -f2- | sed 's/^ //')
fi
[ -z "$GPU" ] && GPU="Unknown"

# --- CPU ---
CPU=""
[ -f /proc/cpuinfo ] && CPU=$(grep -m 1 "model name" /proc/cpuinfo | cut -d: -f2- | sed 's/^ //')
[ -z "$CPU" ] && CPU="Unknown"

# --- RAM ---
RAM_TOTAL=$(free -h 2>/dev/null | awk '/^Mem:/ {print $2}' || echo "Unknown")

# --- Disk ---
DISK_INFO=$(df -h / 2>/dev/null | awk 'NR==2 {print $5 " used of " $2}' || echo "Unknown")

# --- Write JSON config ---
cat > "$CONF_DIR/hardware.json" << EOF
{
  "keyboard_backlight": {
    "type": "$KBD_TYPE",
    "path": "$KBD_PATH",
    "max_brightness": $KBD_MAX
  },
  "camera": { "present": $CAMERA },
  "touchpad": { "present": $TOUCHPAD },
  "audio": { "default_sink": "$DEFAULT_SINK" },
  "gpu": "$GPU",
  "cpu": "$CPU",
  "ram": "$RAM_TOTAL",
  "disk": "$DISK_INFO"
}
EOF
echo "Hardware detection complete: $CONF_DIR/hardware.json"
