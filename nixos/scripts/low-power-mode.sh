#!/bin/bash
# Switch to power-saver mode
command -v powerprofilesctl >/dev/null 2>&1 || { notify-send "Power Mode" "powerprofilesctl not found." 2>/dev/null; exit 1; }
powerprofilesctl set power-saver
notify-send "Power Mode" "Power Saver mode enabled"
