#!/bin/bash
# Camera Toggle
# Disables/enables the camera system-wide by unloading/loading uvcvideo
# Requires root via polkit rule (99-gooner-camera.rules)
# Bind to F8

notify() { notify-send "Camera" "$1" 2>/dev/null || true; }

SUDO=""
# NixOS: pkexec modprobe, allowed for wheel by the polkit rule in novaos-scripts.nix

if lsmod 2>/dev/null | grep -q "^uvcvideo"; then
  pkexec modprobe -r uvcvideo 2>/dev/null || { notify "Failed to disable camera"; exit 1; }
  notify "Camera disabled"
else
  pkexec modprobe uvcvideo 2>/dev/null || { notify "Failed to enable camera"; exit 1; }
  notify "Camera enabled"
fi
