#!/bin/bash
# Nova OS Game Mode
# Optimizes system for gaming, restores on second run.

STATE_FILE="/tmp/gooner_game_mode"
PREV_GOV_FILE="/tmp/gooner_game_prev_gov"
SERVICES=("bluetooth" "cups" "avahi-daemon")

cleanup() {
    rm -f "$STATE_FILE" "$PREV_GOV_FILE"
}

# --- Enable Game Mode ---
enable_game_mode() {
    # 1. CPU Governor
    if command -v powerprofilesctl &> /dev/null; then
        powerprofilesctl set performance
    elif command -v cpupower &> /dev/null; then
        cpupower frequency-set -g performance 2>/dev/null
    else
        for cpu in /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor; do
            [ -f "$cpu" ] || continue
            cat "$cpu" >> "$PREV_GOV_FILE" 2>/dev/null || true
            echo "performance" > "$cpu" 2>/dev/null || true
        done
    fi

# 2. Stop non-essential services (save state for restore)
    : > "$STATE_FILE"
    for service in "${SERVICES[@]}"; do
      if [ "$service" != "avahi-daemon" ] && systemctl is-active --quiet "$service" 2>/dev/null; then
        echo "$service" >> "$STATE_FILE"
        systemctl stop "$service" 2>/dev/null || true
      fi
    done


    notify-send "Nova OS Game Mode" "System optimized for gaming. Enjoy!"
}

# --- Disable Game Mode ---
disable_game_mode() {
    # 1. Restore CPU governor
    if command -v powerprofilesctl &> /dev/null; then
        powerprofilesctl set balanced
    elif [ -f "$PREV_GOV_FILE" ]; then
        i=0
        for cpu in /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor; do
            [ -f "$cpu" ] || continue
            read -r gov <&3 2>/dev/null || gov="powersave"
            echo "$gov" > "$cpu" 2>/dev/null || true
        done 3< "$PREV_GOV_FILE"
    fi

    # 2. Restart services that were stopped
    if [ -f "$STATE_FILE" ]; then
        while read -r service; do
            systemctl start "$service" 2>/dev/null || true
        done < "$STATE_FILE"
    fi

    cleanup
    notify-send "Nova OS Game Mode" "System restored to normal."
}

# --- Main ---
if [ -f "$STATE_FILE" ]; then
    disable_game_mode
else
    enable_game_mode
fi
