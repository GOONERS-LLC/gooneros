#!/usr/bin/env bash
# Quick actions ported from the Windows CopilotKeyAllBindings AutoHotkey script (MATE, X11).
#   quick-actions <action>
set -u

say() { notify-send -t 1500 "$1" 2>/dev/null || true; }
# Spoken only while Linda runs, so the screen-reader-off user hears nothing extra.
speak() { linda-speak "$1" >/dev/null 2>&1; true; }
open_url() { setsid xdg-open "$1" >/dev/null 2>&1 < /dev/null & }
run_or_web() {  # run_or_web <command> <fallback url>
  if command -v "$1" >/dev/null 2>&1; then setsid "$1" >/dev/null 2>&1 < /dev/null &
  else open_url "$2"; fi
}

case "${1:-}" in
  spotify)        run_or_web spotify "https://open.spotify.com/" ;;
  track)          # Alt+number: a Spotify track, in the Spotify app when it is installed, else the web player
    id="${2:-}"; [ -n "$id" ] || exit 0
    if command -v spotify >/dev/null 2>&1; then open_url "spotify:track:$id"
    else open_url "https://open.spotify.com/track/$id"; fi ;;
  next)           playerctl next 2>/dev/null ;;
  previous)       playerctl previous 2>/dev/null ;;
  play-pause)     playerctl play-pause 2>/dev/null ;;
  notes)          setsid pluma >/dev/null 2>&1 < /dev/null & ;;
  reader-toggle)  screen-reader-toggle ;;
  reader-restart)
    pgrep -u "$(id -u)" -f linda >/dev/null && screen-reader-toggle
    for _ in 1 2 3 4 5 6 7 8 9 10; do pgrep -u "$(id -u)" -f linda >/dev/null || break; sleep 0.3; done
    screen-reader-toggle ;;
  mic)            mic-mute ;;
  volume-up)      volume-up ;;
  volume-down)    volume-down ;;
  brightness-up)  brightness-up ;;
  brightness-down) brightness-down ;;
  paste-enter)    # Ctrl+V then Enter (press again to repeat)
    sleep 0.15; xdotool key --clearmodifiers ctrl+v; sleep 0.15; xdotool key --clearmodifiers Return ;;
  right-click)    right-click ;;
  screenshot)     screenshot ;;
  color-filters)
    # Windows' colour filters: MATE's high-contrast theme, on and off.
    key=/org/mate/desktop/interface/gtk-theme
    if [ "$(dconf read $key)" = "'HighContrast'" ]; then
      dconf reset $key; speak "Colour filters off"
    else
      dconf write $key "'HighContrast'"; speak "Colour filters on"
    fi ;;
  force-off)      systemctl poweroff --force ;;
  john-lewis)     open_url "https://www.johnlewis.com/" ;;
  youtube)        open_url "https://www.youtube.com/" ;;
  github)         open_url "https://github.com/" ;;
  discord)        run_or_web discord "https://discord.com/app" ;;
  steam)          run_or_web steam "https://store.steampowered.com/" ;;
  chrome)         setsid google-chrome-stable >/dev/null 2>&1 < /dev/null & ;;
  soundboard)
    # The soundboard's first clip. novaos-soundboard (into the microphone too) comes later.
    clip=/usr/share/sounds/gooner/soundboard-clip.mp3
    pkill -u "$(id -u)" -f "pw-play $clip" 2>/dev/null
    setsid pw-play "$clip" >/dev/null 2>&1 < /dev/null & ;;
  *) echo "usage: quick-actions <action>" >&2; exit 2 ;;
esac
