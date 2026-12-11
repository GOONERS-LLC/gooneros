#!/usr/bin/env bash
# Touchpad on or off (F6 on Ubuntu), through MATE's touchpad setting.
key=/org/mate/desktop/peripherals/touchpad/touchpad-enabled
if [ "$(dconf read $key)" = false ]; then
  dconf write $key true
  notify-send "Touchpad" "Enabled"
else
  dconf write $key false
  notify-send "Touchpad" "Disabled"
fi
