#!/bin/bash
# Toggle battery charge threshold (80% vs 100%)
# Uses sysfs directly (supports most laptops with charge control)

FLAG_FILE="/tmp/gooner_battery_mode"

find_battery() {
    for bat in /sys/class/power_supply/BAT* /sys/class/power_supply/battery*; do
        if [ -f "$bat/charge_control_end_threshold" ]; then
            echo "$bat"
            return 0
        fi
    done
    return 1
}

BAT_PATH=$(find_battery)

if [ -z "$BAT_PATH" ]; then
    notify-send "Battery Management" "No battery charge threshold support found."
    exit 1
fi

if [ -f "$FLAG_FILE" ]; then
    # Switch to 100%
    if echo 100 > "$BAT_PATH/charge_control_end_threshold" 2>/dev/null; then
        rm "$FLAG_FILE"
        notify-send "Battery Management" "Charging to 100%"
    else
        notify-send "Battery Management" "Failed to set charge limit (try with sudo)"
    fi
else
    # Switch to 80%
    if echo 80 > "$BAT_PATH/charge_control_end_threshold" 2>/dev/null; then
        touch "$FLAG_FILE"
        notify-send "Battery Management" "Charge limit set to 80%"
    else
        notify-send "Battery Management" "Failed to set charge limit (try with sudo)"
    fi
fi
