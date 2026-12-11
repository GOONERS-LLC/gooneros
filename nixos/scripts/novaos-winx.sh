#!/usr/bin/env bash
# Win+X quick link menu, like Windows' right-click-Start menu (MATE).
#   novaos-winx                 show the menu
#   novaos-winx <action>        run one entry directly (e.g. task-manager)
set -u

first() { for c in "$@"; do command -v "${c%% *}" >/dev/null 2>&1 && { echo "$c"; return 0; }; done; return 1; }
launch() { setsid -f sh -c "$1" >/dev/null 2>&1; }

run() {
  case "$1" in
    apps|search)   launch "gooner-search" ;;
    power)         launch "mate-power-preferences" ;;
    system|devices) launch "about-your-device" ;;
    network)       launch "nm-connection-editor" ;;
    disks)         launch "$(first gnome-disks mate-disk-usage-analyzer baobab)" ;;
    terminal)      launch "mate-terminal" ;;
    task-manager)  launch "mate-system-monitor" ;;
    settings)      launch "mate-control-center" ;;
    files)         launch "caja --browser" ;;
    run)           launch "mate-panel --run-dialog" ;;
    lock)          launch "mate-screensaver-command --lock" ;;
    sign-out)      launch "mate-session-save --logout-dialog" ;;
    restart|shut-down) launch "mate-session-save --shutdown-dialog" ;;
    desktop)       sleep 0.3; xdotool key --clearmodifiers super+d ;;
    *) return 1 ;;
  esac
}

if [ $# -gt 0 ]; then
  run "$1"
  exit $?
fi

choice=$(zenity --list --title="Quick Link Menu" --width=360 --height=560 \
  --text="Choose an item (arrow keys, then Enter):" --hide-header \
  --column=id --column=Item --hide-column=1 --print-column=1 \
  apps "Installed apps" \
  power "Power options" \
  system "System (about this device)" \
  network "Network connections" \
  disks "Disk management" \
  terminal "Terminal" \
  task-manager "Task Manager" \
  settings "Settings" \
  files "File Explorer" \
  search "Search" \
  run "Run" \
  lock "Lock" \
  sign-out "Sign out" \
  shut-down "Shut down or restart" \
  desktop "Desktop" 2>/dev/null) || exit 0
run "${choice%%|*}"
