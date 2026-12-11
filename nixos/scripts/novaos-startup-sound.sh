#!/usr/bin/env bash
# The Nova OS start-up sound: once per boot, at the login screen or, where there is none (the live
# USB), as the desktop starts. Chosen in Settings > System > Start-up sound:
#   /etc/novaos/startup-sound   clip (the soundboard clip, the default), soft, dawn, droplet, glow,
#                                 breeze, "custom", or "off"
#   /etc/novaos/startup-custom.*  your own sound file, for "custom"
#   novaos-startup-sound --preview   play the chosen sound now
#   novaos-startup-sound --shutdown  play it as the computer shuts down or restarts
#                                      (novaos-shutdown-sound.service, a user service)
DIR=/usr/share/sounds/gooner/startup
FLAG=/tmp/.novaos-startup-sound-played
choice=$(cat /etc/novaos/startup-sound 2>/dev/null || echo clip)
[ -f /etc/novaos/startup-sound-off ] && choice=off
case "$choice" in
  off) exit 0 ;;
  custom) SOUND=$(ls /etc/novaos/startup-custom.* 2>/dev/null | head -n 1) ;;
  clip) SOUND=/usr/share/sounds/gooner/soundboard-clip.mp3 ;;
  *) SOUND="$DIR/$choice.wav" ;;
esac
[ -f "${SOUND:-}" ] || SOUND="$DIR/soft.wav"
[ -f "$SOUND" ] || exit 0
if [ "${1:-}" = --shutdown ]; then
  pw-play "$SOUND" 2>/dev/null || paplay "$SOUND" 2>/dev/null || gst-play-1.0 --no-interactive -q "$SOUND" >/dev/null 2>&1
  exit 0
fi
if [ "${1:-}" != --preview ]; then
  [ -e "$FLAG" ] && exit 0
  touch "$FLAG" 2>/dev/null && chmod 666 "$FLAG" 2>/dev/null
fi
# The session's sound server may take a moment to come up.
for _ in 1 2 3 4 5 6 7 8 9 10; do
  pw-play "$SOUND" 2>/dev/null && exit 0
  gst-play-1.0 --no-interactive -q "$SOUND" >/dev/null 2>&1 && exit 0
  paplay "$SOUND" 2>/dev/null && exit 0
  sleep 0.5
done
exit 0
