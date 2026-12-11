#!/bin/bash
# Nova OS Error Report Collector
# Collects system logs, crash reports, and hardware info
# Sends it to the owner (reports repository, then an email), and keeps a copy
# Bind to Super+Shift+R

REPORT_DIR="$HOME/Nova OS reports"
TIMESTAMP=$(date +"%Y%m%d-%H%M%S")
REPORT_FILE="$REPORT_DIR/nova-os-report-$TIMESTAMP.tar.gz"
LOG_DIR="/tmp/nova-os-report-$TIMESTAMP"

notify() { notify-send "Nova OS Report" "$1" 2>/dev/null || echo "$1"; }

mkdir -p "$LOG_DIR" "$REPORT_DIR"

log_info() {
  {
    echo "=== Nova OS Error Report ==="
    echo "Generated: $(date)"
    echo "Hostname: $(hostname 2>/dev/null || echo unknown)"
    echo "Kernel: $(uname -a 2>/dev/null || echo N/A)"
    echo "OS: $(lsb_release -ds 2>/dev/null || cat /etc/os-release 2>/dev/null | head -1 || echo N/A)"
    echo "Desktop: ${XDG_CURRENT_DESKTOP:-unknown}"
    echo "Session: ${XDG_SESSION_TYPE:-unknown}"
    echo "Uptime: $(uptime -p 2>/dev/null || echo N/A)"
    echo ""
  } > "$LOG_DIR/system-info.txt"
}

log_dmesg() {
  dmesg 2>/dev/null | tail -200 > "$LOG_DIR/dmesg.log" 2>/dev/null || true
}

log_journal() {
  journalctl -n 500 --no-pager 2>/dev/null > "$LOG_DIR/journal.log" || true
  journalctl -p err -n 200 --no-pager 2>/dev/null > "$LOG_DIR/journal-errors.log" || true
}

log_apport() {
  if [ -d /var/crash ]; then
    cp -r /var/crash "$LOG_DIR/crash-reports" 2>/dev/null || true
  fi
}

log_xorg() {
  [ -f /var/log/Xorg.0.log ] && cp /var/log/Xorg.0.log "$LOG_DIR/" 2>/dev/null || true
  [ -f ~/.local/share/xorg/Xorg.0.log ] && cp ~/.local/share/xorg/Xorg.0.log "$LOG_DIR/" 2>/dev/null || true
}

log_hardware() {
  {
    echo "=== Hardware ==="
    echo "--- CPU ---"
    cat /proc/cpuinfo 2>/dev/null | grep "model name" | head -1 || echo "N/A"
    echo "--- Memory ---"
    free -h 2>/dev/null || echo "N/A"
    echo "--- Disks ---"
    df -h 2>/dev/null || echo "N/A"
    echo "--- Graphics ---"
    lspci 2>/dev/null | grep -iE "vga|3d|display" || echo "N/A"
    echo "--- USB ---"
    lsusb 2>/dev/null || echo "N/A"
    echo "--- PCI ---"
    lspci 2>/dev/null | tail -30 || echo "N/A"
    echo "--- Audio ---"
    pactl info 2>/dev/null || echo "N/A"
    pactl list sinks short 2>/dev/null || echo "N/A"
    pactl list sources short 2>/dev/null || echo "N/A"
    echo "--- Backlight ---"
    ls /sys/class/leds/ 2>/dev/null || echo "N/A"
    echo "--- Sensors ---"
    sensors 2>/dev/null || echo "N/A"
  } > "$LOG_DIR/hardware-info.txt"
}

log_apt() {
  [ -f /var/log/apt/history.log ] && cp /var/log/apt/history.log "$LOG_DIR/apt-history.log" 2>/dev/null || true
  [ -f /var/log/dpkg.log ] && tail -200 /var/log/dpkg.log > "$LOG_DIR/dpkg.log" 2>/dev/null || true
}

log_gnome() {
  journalctl --user -n 200 --no-pager 2>/dev/null > "$LOG_DIR/gnome-user.log" || true
  dconf dump / 2>/dev/null > "$LOG_DIR/dconf-settings.txt" || true
}

log_novaos() {
  [ -f /var/log/novaos-firstboot.log ] && cp /var/log/novaos-firstboot.log "$LOG_DIR/" 2>/dev/null || true
  [ -f /etc/gooner/hardware.json ] && cp /etc/gooner/hardware.json "$LOG_DIR/" 2>/dev/null || true
}

log_network() {
  {
    echo "=== Network ==="
    ip addr 2>/dev/null || echo "N/A"
    echo "--- DNS ---"
    resolvectl status 2>/dev/null || cat /etc/resolv.conf 2>/dev/null || echo "N/A"
    echo "--- Active Connections ---"
    ss -tlnp 2>/dev/null || echo "N/A"
  } > "$LOG_DIR/network-info.txt"
}

notify "Collecting system logs and diagnostics..."

log_info
log_dmesg
log_journal
log_apport
log_xorg
log_hardware
log_apt
log_gnome
log_novaos
log_network

tar -czf "$REPORT_FILE" -C "$LOG_DIR" . 2>/dev/null
rm -rf "$LOG_DIR"

if [ ! -f "$REPORT_FILE" ]; then
  notify "Failed to create report archive."
  exit 1
fi

REPORT_SIZE=$(du -h "$REPORT_FILE" | cut -f1)

# Sent to the private reports repository (laptops have no mail account, so email itself cannot
# work); GitHub then emails the owner within the hour.
if novaos-report-upload "$REPORT_FILE" "error-report-$(hostname)" 2>"$REPORT_DIR/.upload-error"; then
  rm -f "$REPORT_DIR/.upload-error"
  notify "Report sent ($REPORT_SIZE). A copy is in $REPORT_DIR."
else
  notify "Could not send the report (no internet?). It is saved in $REPORT_DIR; press Super+Shift+R again later."
  command -v xdg-open >/dev/null 2>&1 && xdg-open "$REPORT_DIR" 2>/dev/null || true
fi
