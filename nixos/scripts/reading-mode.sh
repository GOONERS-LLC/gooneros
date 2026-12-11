#!/bin/bash
# Reading Mode - extract main content from current window and read aloud
# Uses trafilatura (Python) or readability if available, falls back to clipboard
# Bind to Super+R

CONFIG_DIR="$HOME/.config/novaos-a11y"
mkdir -p "$CONFIG_DIR"

speak() {
  if command -v linda-speak >/dev/null 2>&1; then
    linda-speak -e "$1" 2>/dev/null
  elif command -v espeak-ng >/dev/null 2>&1; then
    espeak-ng "$1" 2>/dev/null
  fi
}

# Try to get page content from the focused browser window
get_browser_url() {
  # Try getting URL from common browsers via their IPC
  if command -v xdotool >/dev/null 2>&1; then
    active_window=$(xdotool getactivewindow 2>/dev/null)
    if [ -n "$active_window" ]; then
      wm_class=$(xdotool getwindowclassname "$active_window" 2>/dev/null)
      # Firefox
      if echo "$wm_class" | grep -qi "firefox"; then
        xdotool key --window "$active_window" Ctrl+l 2>/dev/null
        sleep 0.1
        xdotool key --window "$active_window" Ctrl+c 2>/dev/null
        sleep 0.1
        url=$(xclip -o -selection clipboard 2>/dev/null)
        echo "$url"
        return
      fi
    fi
  fi
  echo ""
}

extract_with_trafilatura() {
  python3 -c "
import sys, json
try:
    from trafilatura import extract
    text = sys.stdin.read()
    result = extract(text)
    if result:
        print(result)
except ImportError:
    pass
" 2>/dev/null
}

# Case 1: Browser-based reading - extract URL and fetch
url="$(get_browser_url)"
if echo "$url" | grep -q "^https\?://"; then
  speak "Fetching article..."
  content=$(curl -sL --max-time 15 "$url" 2>/dev/null | extract_with_trafilatura)
  if [ -n "$content" ]; then
    echo "$content" > "$CONFIG_DIR/reading-content.txt"
    word_count=$(echo "$content" | wc -w)
    speak "Article loaded. $word_count words. Starting reading mode."
    linda-speak -e -w "$content" 2>/dev/null || espeak-ng "$content" 2>/dev/null || true
    exit 0
  fi
fi

# Case 2: Get visible text from current window via accessibility
if command -v xdotool >/dev/null 2>&1; then
  # Select all and copy
  xdotool key Ctrl+a 2>/dev/null
  sleep 0.2
  xdotool key Ctrl+c 2>/dev/null
  sleep 0.2
  text=$(xclip -o -selection clipboard 2>/dev/null)

  if [ -n "$text" ] && [ "${#text}" -gt 20 ]; then
    # Clean up the text - remove excess whitespace
    cleaned=$(echo "$text" | tr -s ' \n' ' ' | sed 's/^ *//')
    echo "$cleaned" > "$CONFIG_DIR/reading-content.txt"
    word_count=$(echo "$cleaned" | wc -w)
    speak "Reading mode. $word_count words."
    linda-speak -e -w "$cleaned" 2>/dev/null || espeak-ng "$cleaned" 2>/dev/null || true
    exit 0
  fi
fi

# Case 3: Prompt for text input
speak "No content found. Paste or type text to read."
text=$(zenity --text-info --title="Reading Mode" \
  --width=600 --height=400 --editable 2>/dev/null)

if [ -n "$text" ]; then
  echo "$text" > "$CONFIG_DIR/reading-content.txt"
  word_count=$(echo "$text" | wc -w)
  speak "Reading. $word_count words."
  linda-speak -e -w "$text" 2>/dev/null || espeak-ng "$text" 2>/dev/null || true
else
  speak "Reading mode cancelled"
fi
