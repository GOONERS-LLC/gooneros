#!/usr/bin/env bash
# Super+H: Nova Dictation (whisper.cpp dictation) on or off. While it runs, hold Ctrl+D, speak and
# release: the words are typed into the app in front.
if ! command -v goontation >/dev/null 2>&1; then
  linda-speak "Nova Dictation is not installed. Add it in Nova Settings, Apps."
  exit 1
fi
if pgrep -u "$(id -u)" -x goontation >/dev/null; then
  pkill -u "$(id -u)" -x goontation
  linda-speak "Dictation off"
else
  setsid goontation >/dev/null 2>&1 < /dev/null &
  linda-speak "Dictation on. Hold Control D, speak, then let go."
fi
