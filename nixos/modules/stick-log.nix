{ pkgs, ... }:
# The stick saves its own log, so nobody has to type commands to see why something failed.
# Two minutes after start-up it writes the whole log of this start (kernel, NetworkManager,
# wpa_supplicant), the network devices and the PCI cards to nova-logs/ on the NTFS partition
# labelled "Shared" (D: in Windows on the owner's laptop). Without that partition it does nothing.
# A Windows that is hibernated or Fast-Started leaves NTFS locked: ntfs3 refuses it, so nothing
# is written then either.
let
  save = pkgs.writeShellApplication {
    name = "nova-stick-log";
    runtimeInputs = with pkgs; [ coreutils util-linux systemd networkmanager pciutils iproute2 ];
    checkPhase = "";
    text = ''
      dev=$(blkid -L Shared 2>/dev/null) || { echo "No partition labelled Shared"; exit 0; }
      dir=$(mktemp -d)
      if ! mount -t ntfs3 -o rw "$dev" "$dir"; then echo "Could not open $dev"; rmdir "$dir"; exit 0; fi
      mkdir -p "$dir/nova-logs"
      out="$dir/nova-logs/stick-$(date +%Y-%m-%d-%H%M%S).txt"
      {
        echo "== Nova OS stick log, $(date)"
        echo "== nmcli device"; nmcli device || true
        echo "== nmcli radio"; nmcli radio || true
        echo "== rfkill"; rfkill || true
        echo "== ip link"; ip link || true
        echo "== lspci -nnk"; lspci -nnk || true
        echo "== systemctl status wpa_supplicant NetworkManager nova-wifi-revive"
        systemctl status --no-pager wpa_supplicant NetworkManager nova-wifi-revive 2>&1 || true
        echo "== journalctl -b"; journalctl -b --no-pager || true
      } > "$out" 2>&1
      sync
      umount "$dir" && rmdir "$dir"
      echo "Saved $out"
    '';
  };
in
{
  environment.systemPackages = [ save ];  # also by hand: sudo nova-stick-log
  systemd.services.nova-stick-log = {
    description = "Save this start's log to the Shared partition";
    serviceConfig = { Type = "oneshot"; ExecStart = "${save}/bin/nova-stick-log"; };
  };
  systemd.timers.nova-stick-log = {
    wantedBy = [ "timers.target" ];
    timerConfig.OnBootSec = "2min";
  };
}
