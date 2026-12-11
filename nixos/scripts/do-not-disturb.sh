#!/usr/bin/env bash
# Do Not Disturb on or off: MATE's notification daemon stops showing pop-ups while it is on.
key=/org/mate/notification-daemon/do-not-disturb
if [ "$(dconf read $key)" = true ]; then
  dconf write $key false
  notify-send "Do Not Disturb" "Off"
else
  notify-send "Do Not Disturb" "On"
  dconf write $key true
fi
