#!/usr/bin/env bash
# Screen brightness over the panel's whole range, from its brightest down to darker than the
# backlight alone goes. One scale, 0 to 100:
#   10 to 100  the backlight, from its lowest step (1) to its true maximum, on a curve so the dim
#              end has fine steps (the eye notices small changes there most)
#   0 to 10    the backlight stays at its lowest and the picture itself is dimmed (xrandr), down
#              to 30 percent: darker than the panel can go by itself
# No percentage floor or cap: the panel's own maximum_brightness is the top.
#
#   nova-brightness up|down     one step (5, or 2 below 20)
#   nova-brightness set N       0 to 100
#   nova-brightness get         the current level
set -u
STATE="${XDG_CACHE_HOME:-$HOME/.cache}/nova-os/brightness-level"
mkdir -p "$(dirname "$STATE")"

# The backlight with the most steps (intel_backlight, amdgpu_bl0...) over acpi_video's few.
device() {
  local d best="" most=0 m
  for d in /sys/class/backlight/*; do
    [ -r "$d/max_brightness" ] || continue
    m=$(cat "$d/max_brightness")
    [ "$m" -gt "$most" ] && { most=$m; best=$(basename "$d"); }
  done
  echo "$best"
}
DEV=$(device)
MAX=$( [ -n "$DEV" ] && cat "/sys/class/backlight/$DEV/max_brightness" || echo 0)

# The built-in screen's output name for xrandr (eDP-1 and the like), else the primary one.
panel() {
  xrandr --query 2>/dev/null | awk '/ connected/ && $1 ~ /^(eDP|LVDS|DSI)/ {print $1; exit}' ||
    true
}

level_now() {
  local l raw
  l=$(cat "$STATE" 2>/dev/null)
  if [ -z "$l" ] && [ "$MAX" -gt 0 ]; then
    raw=$(cat "/sys/class/backlight/$DEV/brightness")
    l=$(python3 -c "import math,sys; r,m=int(sys.argv[1]),int(sys.argv[2]); print(round(10+90*math.sqrt(max(r-1,0)/max(m-1,1))))" "$raw" "$MAX")
  fi
  echo "${l:-100}"
}

apply() {
  local l=$1 raw dim out
  [ "$l" -lt 0 ] && l=0
  [ "$l" -gt 100 ] && l=100
  echo "$l" > "$STATE"
  if [ "$MAX" -gt 0 ]; then
    raw=$(python3 -c "import sys; l,m=int(sys.argv[1]),int(sys.argv[2]); print(1 if l<=10 else max(1, round(1+(m-1)*((l-10)/90)**2)))" "$l" "$MAX")
    brightnessctl -q -d "$DEV" set "$raw"
  fi
  out=$(panel)
  if [ -n "$out" ]; then
    dim=$(python3 -c "import sys; l=int(sys.argv[1]); print('1.0' if l>=10 else f'{0.3+0.07*l:.2f}')" "$l")
    xrandr --output "$out" --brightness "$dim" 2>/dev/null || true
  fi
  notify-send -h int:value:"$l" -h string:x-canonical-private-synchronous:brightness "Brightness" "$l%" 2>/dev/null || true
}

l=$(level_now)
case "${1:-get}" in
  up) step=5; [ "$l" -lt 20 ] && step=2; apply $((l + step)) ;;
  down) step=5; [ "$l" -le 20 ] && step=2; apply $((l - step)) ;;
  set) apply "${2:?level 0 to 100}" ;;
  get) echo "$l" ;;
  *) echo "usage: nova-brightness up|down|set N|get" >&2; exit 2 ;;
esac
