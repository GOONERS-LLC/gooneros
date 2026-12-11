#!/usr/bin/env bash
# Alt+C: the right-click menu of whatever has focus (sends the Menu key through xdotool, X11).
sleep 0.1
xdotool key --clearmodifiers Menu
