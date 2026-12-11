#!/bin/bash
# Play macOS system sounds on Linux
# Usage: ./play-sound.sh [sound-name]
# Examples: ./play-sound.sh Sosumi  ./play-sound.sh Ping  ./play-sound.sh --list

SOUND_DIR="/usr/share/sounds/gooner"

if [ "$1" = "--list" ] || [ "$1" = "-l" ]; then
  echo "Available macOS sounds:"
  shopt -s nullglob
  for f in "$SOUND_DIR"/*.aiff; do
    echo "  $(basename "$f" .aiff)"
  done
  shopt -u nullglob
  exit 0
fi

SOUND="$SOUND_DIR/${1:-Sosumi}.aiff"
if [ ! -f "$SOUND" ]; then
  echo "Sound not found: $1"
  echo "Use --list to see available sounds."
  exit 1
fi

# Try multiple audio players
if command -v paplay &> /dev/null; then
  paplay "$SOUND"
elif command -v ffplay &> /dev/null; then
  ffplay -nodisp -autoexit "$SOUND" 2>/dev/null
elif command -v aplay &> /dev/null; then
  aplay "$SOUND"
elif command -v afplay &> /dev/null; then
  afplay "$SOUND"
else
  echo "No audio player found. Install one of: ffmpeg, pulseaudio-utils, alsa-utils, or afplay"
  exit 1
fi