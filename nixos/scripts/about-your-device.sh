#!/bin/bash

# About Your Device — full hardware info

command -v zenity >/dev/null 2>&1 || { command -v notify-send && notify-send "Error" "zenity is not installed."; exit 1; }

OS_NAME=$(grep '^PRETTY_NAME=' /etc/os-release 2>/dev/null | cut -d'"' -f2 || echo "Nova OS")
VERSION=$(grep '^VERSION_ID=' /etc/os-release 2>/dev/null | cut -d'"' -f2 || echo "Rolling")
KERNEL=$(uname -sr 2>/dev/null || echo "Unknown")
ARCH=$(uname -m 2>/dev/null || echo "Unknown")
HOSTNAME=$(hostname 2>/dev/null || echo "Unknown")
CPU=$(grep -m 1 "model name" /proc/cpuinfo 2>/dev/null | cut -d: -f2 | sed 's/^ //' || echo "Unknown")
CPUS=$(nproc 2>/dev/null || echo "?")
GPU=$(lspci 2>/dev/null | grep -i "vga\|3d\|display" | head -1 | cut -d: -f3- | sed 's/^ //')
[ -z "$GPU" ] && GPU=$(glxinfo 2>/dev/null | grep "OpenGL renderer" | cut -d: -f2- | sed 's/^ //')
[ -z "$GPU" ] && GPU="Unknown"
MEM_TOTAL=$(free -h 2>/dev/null | awk '/^Mem:/ {print $2}' || echo "?")
MEM_USED=$(free -h 2>/dev/null | awk '/^Mem:/ {print $3}' || echo "?")
DISK=$(df -h / 2>/dev/null | awk 'NR==2 {print $5 " used of " $2}' || echo "Unknown")
UPTIME=$(uptime -p 2>/dev/null | sed 's/up //' || echo "Unknown")

# Hardware detection extras
KBD_TYPE=$(grep -o '"type":"[^"]*"' /etc/novaos/hardware.json 2>/dev/null | cut -d'"' -f4 || echo "none")
CAMERA=$(grep -o '"present":[a-z]*' /etc/novaos/hardware.json 2>/dev/null | cut -d: -f2 || grep -q . /sys/class/video4linux/video* 2>/dev/null && echo "true" || echo "false")
TOUCHPAD=$(grep -i touchpad /proc/bus/input/devices 2>/dev/null | head -1 | wc -l || echo 0)
CAM_STATE="Present"
[ "$CAMERA" = "false" ] && CAM_STATE="Not detected"
TP_STATE="Present"
[ "$TOUCHPAD" -eq 0 ] && TP_STATE="Not detected"
KBD_STATE="None"
[ "$KBD_TYPE" != "none" ] && KBD_STATE="$KBD_TYPE"

# Audio devices
AUDIO=$(lspci 2>/dev/null | grep -i audio | head -1 | cut -d: -f3- | sed 's/^ //')
[ -z "$AUDIO" ] && AUDIO="Unknown"

# Network
# The card behind the wireless interface: Arrow Lake and other Intel chips list an Intel CNVi
# "Network controller" even when the Wi-Fi card is Realtek, so the first lspci match can be wrong.
WIFI=""
for w in /sys/class/net/*/wireless; do
  [ -d "$w" ] || continue
  addr=$(basename "$(readlink -f "${w%/wireless}/device")")
  WIFI=$(lspci -s "$addr" 2>/dev/null | cut -d: -f3- | sed 's/^ //')
  [ -n "$WIFI" ] && break
done
[ -z "$WIFI" ] && WIFI=$(lspci 2>/dev/null | grep -i "network\|wireless\|wi-fi" | grep -vi "ethernet" | head -1 | cut -d: -f3- | sed 's/^ //')
[ -z "$WIFI" ] && WIFI=$(nmcli dev status 2>/dev/null | awk '$2=="wifi" {print $1; exit}' || echo "None")

printf '%s\n' "\
   ╔═══════════════════════════╗
   ║  ABOUT YOUR DEVICE        ║
   ╚═══════════════════════════╝

   Nova OS $VERSION ($ARCH)

   ${CPU}
   $CPUS Cores

   Memory: $MEM_USED / $MEM_TOTAL
   Storage: $DISK
   Uptime: $UPTIME

   GPU:  $GPU
   Audio: $AUDIO
   WiFi: $WIFI

   Keyboard Backlight: $KBD_STATE
   Camera:  $CAM_STATE
   Touchpad: $TP_STATE

   Kernel: $KERNEL
   Hostname: $HOSTNAME" | zenity --text-info --title="About Your Device" --width=480 --height=480 --font="Monospace 10" --no-wrap
