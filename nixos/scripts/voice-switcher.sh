#!/bin/bash
# Quick Voice Switcher - cycles through the installed Speech Dispatcher output
# modules (Super+Shift+V) for programs that speak through it. Linda keeps its
# own voice choice: Linda+Ctrl+V opens its voice settings.
#
# The old version cycled a hard-coded list that included names which are not
# Speech Dispatcher modules ("speech-dispatcher", "festival", "piper"), only
# passed the choice to a one-off linda-speak call, and saved nothing, so the
# screen reader never actually changed voice.

CONFIG_DIR="$HOME/.config/speech-dispatcher"
CONF="$CONFIG_DIR/speechd.conf"

mapfile -t modules < <(spd-say -O 2>/dev/null | tail -n +2 | sed 's/^[[:space:]]*//' | grep -v '^$')
if [ "${#modules[@]}" -eq 0 ]; then
  espeak-ng "No speech modules found" 2>/dev/null || true
  exit 1
fi

current=""
if [ -f "$CONF" ]; then
  current=$(sed -n 's/^DefaultModule[[:space:]]*"\{0,1\}\([^"]*\)"\{0,1\}.*/\1/p' "$CONF" | tail -n 1)
fi
[ -n "$current" ] || current="${modules[0]}"

next="${modules[0]}"
for i in "${!modules[@]}"; do
  if [ "${modules[$i]}" = "$current" ]; then
    next="${modules[$(( (i + 1) % ${#modules[@]} ))]}"
    break
  fi
done

mkdir -p "$CONFIG_DIR"
if [ ! -f "$CONF" ]; then
  # Start from the system config so every other setting is preserved.
  cp /etc/speech-dispatcher/speechd.conf "$CONF" 2>/dev/null || : > "$CONF"
fi
if grep -q '^DefaultModule' "$CONF"; then
  sed -i "s|^DefaultModule.*|DefaultModule \"$next\"|" "$CONF"
else
  echo "DefaultModule \"$next\"" >> "$CONF"
fi

# Restart the per-user daemon so the new default applies; Speech Dispatcher
# autospawns again on the next request and Linda reconnects by itself.
systemctl --user restart speech-dispatcher.service 2>/dev/null || pkill -u "$(id -u)" -x speech-dispatcher 2>/dev/null || true
sleep 0.5
linda-speak -w "Voice switched to $next" 2>/dev/null || espeak-ng "Voice switched to $next" 2>/dev/null || true
notify-send "Voice Switcher" "Voice: $next" -i preferences-desktop-accessibility 2>/dev/null || true
