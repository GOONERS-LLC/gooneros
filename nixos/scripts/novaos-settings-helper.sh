#!/usr/bin/env bash
# The few things Nova OS's settings change that need root. Run through pkexec; a polkit rule in
# novaos-scripts.nix lets the wheel group do it without a password. Settings live in
# /etc/novaos, which NixOS leaves alone.
#
#   novaos-settings-helper charge-limit <50-100>    stop charging at this percentage (100 = off)
#   novaos-settings-helper charge-limit apply       re-apply the saved limit (at boot)
#   novaos-settings-helper startup-sound <name>     clip, soft, dawn, droplet, glow, breeze, custom or off
#   novaos-settings-helper startup-sound-custom <file>
#   novaos-settings-helper power-auto <on|off>      full speed on the charger, battery saving unplugged
#   novaos-settings-helper computer-name <name>     rename this computer (now)
#   novaos-settings-helper full-name <name>         the caller's full name (now)
#   novaos-settings-helper user-name <new>          rename the caller's account (at the next start)
#   novaos-settings-helper user-name apply          do a waiting rename (at boot, before sign-in)
set -euo pipefail
CONF=/etc/novaos

thresholds() { ls /sys/class/power_supply/*/charge_control_end_threshold 2>/dev/null || true; }

case "${1:-}" in
  charge-limit)
    value="${2:-}"
    if [ "$value" = apply ]; then
      value=$(cat "$CONF/charge-limit" 2>/dev/null || echo "")
      [ -n "$value" ] || exit 0
    fi
    [[ "$value" =~ ^[0-9]+$ ]] && [ "$value" -ge 50 ] && [ "$value" -le 100 ] || { echo "charge limit must be 50-100" >&2; exit 2; }
    files=$(thresholds)
    if [ "${2:-}" = apply ]; then
      for _ in $(seq 30); do [ -n "$files" ] && break; sleep 1; files=$(thresholds); done
    fi
    [ -n "$files" ] || { echo "This PC's battery has no charge limit control." >&2; exit 3; }
    for f in $files; do echo "$value" > "$f" || true; done
    mkdir -p "$CONF"; echo "$value" > "$CONF/charge-limit"
    ;;
  startup-sound)
    mkdir -p "$CONF"; rm -f "$CONF/startup-sound-off"
    [[ "${2:-}" =~ ^(off|custom|clip|soft|dawn|droplet|glow|breeze)$ ]] || { echo "unknown sound" >&2; exit 2; }
    echo "$2" > "$CONF/startup-sound"
    ;;
  startup-sound-custom)
    src="${2:-}"
    [ -f "$src" ] && [ "$(stat -c %s "$src")" -le 10485760 ] || { echo "choose a sound file up to 10 MB" >&2; exit 2; }
    case "$(file -b --mime-type "$src")" in audio/*|video/ogg|application/ogg) ;; *) echo "that is not a sound file" >&2; exit 2 ;; esac
    ext="${src##*.}"; ext=$(printf %s "$ext" | tr -cd 'A-Za-z0-9' | cut -c1-5)
    mkdir -p "$CONF"; rm -f "$CONF"/startup-custom.*
    install -m0644 "$src" "$CONF/startup-custom.${ext:-wav}"
    echo custom > "$CONF/startup-sound"; rm -f "$CONF/startup-sound-off"
    ;;
  power-auto)
    mkdir -p "$CONF"
    if [ "${2:-on}" = off ]; then touch "$CONF/power-auto-off"; else rm -f "$CONF/power-auto-off"; novaos-power-mode apply >/dev/null 2>&1 || true; fi
    ;;
  computer-name)
    name="${2:-}"
    [[ "$name" =~ ^[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?$ ]] || { echo "use letters, numbers and dashes, up to 63" >&2; exit 2; }
    hostnamectl set-hostname "$name" 2>/dev/null || { printf '%s\n' "$name" > /etc/hostname; hostname "$name"; }
    ;;
  full-name)
    caller=$(id -nu "${PKEXEC_UID:?run through pkexec}")
    name="${2:-}"
    case "$name" in ""|*[:,]*) echo "type a name without colons or commas" >&2; exit 2 ;; esac
    usermod -c "$name" "$caller"
    ;;
  user-name)
    if [ "${2:-}" = apply ]; then
      [ -f "$CONF/rename-user" ] || exit 0
      read -r old new < "$CONF/rename-user"
      rm -f "$CONF/rename-user"
      getent passwd "$old" >/dev/null || exit 0
      if getent passwd "$new" >/dev/null || [ -e "/home/$new" ]; then echo "$new is taken" >&2; exit 1; fi
      usermod -l "$new" -d "/home/$new" -m "$old"
      f=/etc/lightdm/lightdm.conf.d/50-nova-autologin.conf
      [ -f "$f" ] && sed -i "s/^autologin-user=.*/autologin-user=$new/" "$f"
      exit 0
    fi
    caller=$(id -nu "${PKEXEC_UID:?run through pkexec}")
    new="${2:-}"
    [[ "$new" =~ ^[a-z_][a-z0-9_-]{0,31}$ ]] || { echo "start with a small letter; small letters, numbers, - and _ only" >&2; exit 2; }
    [ "$new" = "$caller" ] && exit 0
    if getent passwd "$new" >/dev/null || [ -e "/home/$new" ]; then echo "the name $new is taken" >&2; exit 3; fi
    mkdir -p "$CONF"; printf '%s %s\n' "$caller" "$new" > "$CONF/rename-user"
    ;;
  *) echo "usage: novaos-settings-helper charge-limit <50-100|apply> | startup-sound <name> | startup-sound-custom <file> | power-auto <on|off> | computer-name <name> | full-name <name> | user-name <new|apply>" >&2; exit 2 ;;
esac
