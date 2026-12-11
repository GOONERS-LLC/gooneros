# nova-wifi-revive: makes sure the Wi-Fi card has a working interface, at start-up and after sleep.
# Some cards (the Realtek RTL8852BE among them) fail to start after a restart from Windows or after
# sleep ("mac preinit fail, ret: -110") and then never appear. This takes every Wi-Fi card off the
# PCI bus and puts it back, which starts it again, and turns Wi-Fi on in case it was blocked.
# Run by hand: sudo nova-wifi-revive

has_wifi() {
  for w in /sys/class/net/*/wireless; do
    [ -d "$w" ] && return 0
  done
  return 1
}
wait_wifi() {
  for _ in $(seq 20); do
    has_wifi && return 0
    sleep 1
  done
  return 1
}

rfkill unblock wifi 2>/dev/null || true
if wait_wifi; then
  echo "Wi-Fi card started"
  nmcli radio wifi on 2>/dev/null || true
  exit 0
fi

# Wi-Fi cards are PCI class 0x0280 ("Network controller"). Restart each one.
found=0
for dev in /sys/bus/pci/devices/*; do
  case "$(cat "$dev/class" 2>/dev/null)" in 0x0280*) ;; *) continue ;; esac
  found=1
  name=$(basename "$dev")
  id="$(cat "$dev/vendor"):$(cat "$dev/device")"
  module=""
  if [ -e "$dev/driver/module" ]; then
    module=$(basename "$(readlink -f "$dev/driver/module")")
  fi
  echo "Wi-Fi card $name ($id, driver ${module:-none}) did not start: restarting it"
  if [ -n "$module" ]; then
    modprobe -r "$module" 2>/dev/null || true
  fi
  echo 1 > "$dev/remove" 2>/dev/null || true
done
if [ "$found" = 0 ]; then
  echo "No Wi-Fi card on the PCI bus (a USB Wi-Fi adapter starts by itself)"
  exit 0
fi

sleep 2
echo 1 > /sys/bus/pci/rescan
if wait_wifi; then
  echo "Wi-Fi card started after a restart"
else
  echo "The Wi-Fi card still does not answer. Shut the computer down fully (not restart) and start it again."
fi
rfkill unblock wifi 2>/dev/null || true
nmcli radio wifi on 2>/dev/null || true
