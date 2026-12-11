#!/bin/bash
# Navigation Map - audio window switcher that lists open windows and lets you jump
# Bind to Super+Tab (overrides GNOME's app switcher behavior)

get_windows() {
  if command -v wmctrl >/dev/null 2>&1; then
    wmctrl -l | awk '{$1=$2=$3=""; print substr($0,4)}' | grep -v "^$"
  elif command -v xdotool >/dev/null 2>&1; then
    xdotool search --onlyvisible --name ".*" 2>/dev/null | while read -r id; do
      xdotool getwindowname "$id" 2>/dev/null
    done
  fi
}

speak() {
  if command -v linda-speak >/dev/null 2>&1; then
    linda-speak -e "$1" 2>/dev/null
  elif command -v espeak-ng >/dev/null 2>&1; then
    espeak-ng "$1" 2>/dev/null
  fi
}

windows=()
while IFS= read -r line; do
  [ -n "$line" ] && windows+=("$line")
done < <(get_windows)

if [ ${#windows[@]} -eq 0 ]; then
  speak "No other windows open"
  exit 0
fi

current=""
if command -v xdotool >/dev/null 2>&1; then
  current=$(xdotool getactivewindow getwindowname 2>/dev/null)
fi

# Find current window index
current_idx=-1
for i in "${!windows[@]}"; do
  if [ "${windows[$i]}" = "$current" ]; then
    current_idx=$i
    break
  fi
done

speak "Window list. ${#windows[@]} windows."

# Show zenity list for selection
selected=$(printf '%s\n' "${windows[@]}" | zenity --list --title="Navigation Map" \
  --text="Select a window to focus (${#windows[@]} open)" \
  --column="Windows" --width=500 --height=400 2>/dev/null)

if [ -n "$selected" ]; then
  if command -v wmctrl >/dev/null 2>&1; then
    wmctrl -a "$selected" 2>/dev/null || true
  elif command -v xdotool >/dev/null 2>&1; then
    window_id=$(xdotool search --name "$selected" 2>/dev/null | head -1)
    [ -n "$window_id" ] && xdotool windowactivate "$window_id" 2>/dev/null || true
  fi
  speak "Switched to $selected"
fi
