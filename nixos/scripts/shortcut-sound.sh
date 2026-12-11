#!/bin/bash
# macOS-like shortcut sound effects for Nova OS
# This script wraps any command and plays a macOS sound before/after it
# Usage: shortcut-sound.sh [sound-name] [command] [args...]
#   or: shortcut-sound.sh --daemon   (run as background daemon watching for shortcuts)

SOUND_DIR="/usr/share/sounds/gooner"
SOUND_SCRIPT="play-sound"

# Map shortcut names to macOS sounds
declare -A SOUND_MAP
SOUND_MAP["volume-up"]="Pop"
SOUND_MAP["volume-down"]="Pop"
SOUND_MAP["volume-mute"]="Morse"
SOUND_MAP["screenshot"]="Tink"
SOUND_MAP["mic-mute"]="Purr"
SOUND_MAP["camera-toggle"]="Bottle"
SOUND_MAP["touchpad-toggle"]="Frog"
SOUND_MAP["brightness-up"]="Pop"
SOUND_MAP["brightness-down"]="Pop"
SOUND_MAP["kbd-backlight"]="Pop"
SOUND_MAP["focus-mode"]="Funk"
SOUND_MAP["game-mode"]="Hero"
SOUND_MAP["do-not-disturb"]="Sosumi"
SOUND_MAP["low-power-mode"]="Submarine"
SOUND_MAP["dictation-toggle"]="Glass"
SOUND_MAP["clipboard-history"]="Ping"
SOUND_MAP["about-your-device"]="Bottle"
SOUND_MAP["accessibility-profile"]="Frog"
SOUND_MAP["world-clock"]="Glass"
SOUND_MAP["dim-screen"]="Submarine"
SOUND_MAP["live-text"]="Tink"
SOUND_MAP["visual-look-up"]="Hero"
SOUND_MAP["wellness-check"]="Ping"
SOUND_MAP["recently-used"]="Pop"
SOUND_MAP["screenshot"]="Tink"
SOUND_MAP["right-click"]="Pop"

# Default sounds for types
SOUND_MAP["error"]="Basso"
SOUND_MAP["notification"]="Ping"
SOUND_MAP["success"]="Frog"
SOUND_MAP["warning"]="Blow"
SOUND_MAP["startup"]="Hero"
SOUND_MAP["shutdown"]="Submarine"
SOUND_MAP["open"]="Pop"
SOUND_MAP["close"]="Sosumi"

play_sound() {
    local sound_name="$1"
    local sound_file="$SOUND_DIR/${sound_name}.aiff"
    
    if [ -f "$sound_file" ]; then
        if command -v paplay &> /dev/null; then
            paplay "$sound_file" 2>/dev/null &
        elif command -v ffplay &> /dev/null; then
            ffplay -nodisp -autoexit "$sound_file" 2>/dev/null &
        elif command -v aplay &> /dev/null; then
            aplay "$sound_file" 2>/dev/null &
        fi
    fi
}

# Mode 1: Wrapper mode - play sound then run command
if [ "$1" != "--daemon" ]; then
    sound_name="$1"
    shift
    
    if [ -z "$sound_name" ] || [ "$sound_name" = "--list" ]; then
        echo "Available shortcut sounds:"
        for key in "${!SOUND_MAP[@]}"; do
            echo "  $key -> ${SOUND_MAP[$key]}"
        done
        exit 0
    fi
    
    # Look up the macOS sound for this shortcut name
    mac_sound="${SOUND_MAP[$sound_name]}"
    if [ -n "$mac_sound" ]; then
        play_sound "$mac_sound"
    fi
    
    # Run the actual command
    if [ $# -gt 0 ]; then
        exec "$@"
    fi
    exit $?
fi

# Mode 2: Daemon mode - watch for shortcut activations via journal/log
# This wraps the register-gnome-shortcuts to include sounds
echo "shortcut-sound daemon mode - use shortcut-sound.sh [sound] [command] to wrap shortcuts"