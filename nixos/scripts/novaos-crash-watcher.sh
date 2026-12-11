#!/usr/bin/env bash
# Nova OS crash watcher: a notification when programs have crashed since the last check.
# systemd-coredump records crashes on NixOS (Ubuntu used /var/crash). Runs from a user timer.
state="${XDG_STATE_HOME:-$HOME/.local/state}/novaos/last-crash-check"
mkdir -p "$(dirname "$state")"
last=$(cat "$state" 2>/dev/null || date +%s)
date +%s > "$state"

new=$(coredumpctl --no-pager --no-legend list --since="@$last" 2>/dev/null | wc -l)
if [ "$new" -gt 0 ]; then
  notify-send -i dialog-warning "Nova OS" "$new crash report(s) detected. Press Super+Shift+R to generate a report."
fi
