{ config, pkgs, lib, ... }:
# Downloads the apps ticked in Nova OS Setup, on the first start with internet. The USB stick
# carries only the base system; this rebuilds it from /etc/nova-os, where apps.json lists the apps.
let
  ids = map (a: a.id) (builtins.filter (a: !(a.core or false)) (import ../apps-catalogue.nix { inherit pkgs lib; }));

  # Adds or removes an app after Setup: edits /etc/nova-os/apps.json and runs the same download.
  # Asks for the password through pkexec, as Windows asks for an administrator.
  #   nova-os-apps-change add|remove <id>   set <id,id,...>   list   known
  appsChange = pkgs.writeShellApplication {
    name = "nova-os-apps-change";
    runtimeInputs = [ pkgs.jq pkgs.coreutils pkgs.systemd ];
    text = ''
      f=/etc/nova-os/apps.json
      verb=''${1:-list}
      if [ "$verb" = list ]; then jq -r '.[]' "$f"; exit 0; fi
      if [ "$verb" = known ]; then printf '%s\n' ${toString ids}; exit 0; fi
      id=''${2-}
      [ -n "$id" ] || [ "$verb" = set ] || { echo "usage: nova-os-apps-change add|remove <app id>" >&2; exit 2; }
      IFS=, read -ra wanted <<< "$id"
      for one in "''${wanted[@]}"; do
        known=" ${toString ids} "; case "$known" in *" $one "*) ;; *) echo "No app called $one" >&2; exit 2 ;; esac
      done
      if [ "$(id -u)" != 0 ]; then exec /run/wrappers/bin/pkexec "$(readlink -f "$0")" "$verb" "$id"; fi
      case "$verb" in
        set) jq -n --arg l "$id" '$l | split(",") | map(select(length > 0)) | unique' > "$f.new" ;;
        add) jq --arg i "$id" '. + [$i] | unique' "$f" > "$f.new" ;;
        remove) jq --arg i "$id" 'map(select(. != $i))' "$f" > "$f.new" ;;
        *) echo "usage: nova-os-apps-change add|remove <app id> | set <id,id,...>" >&2; exit 2 ;;
      esac
      mv "$f.new" "$f"
      mkdir -p /var/lib/nova-os
      touch /var/lib/nova-os/apps-changed
      rm -f /var/lib/nova-os/apps-done
      systemctl start --no-block nova-os-apps.service
    '';
  };
in
{
  environment.systemPackages = [ appsChange ];

  systemd.services.nova-os-apps = {
    description = "Nova OS: download the apps chosen in Setup";
    unitConfig.ConditionPathExists = "!/var/lib/nova-os/apps-done";
    after = [ "network-online.target" ];
    wants = [ "network-online.target" ];
    path = [ config.system.build.nixos-rebuild config.nix.package pkgs.networkmanager pkgs.coreutils pkgs.git ];
    # A rebuild switches the running system; this unit must not be restarted by its own switch.
    restartIfChanged = false;
    serviceConfig = {
      Type = "oneshot";
      Restart = "on-failure";
      RestartSec = "5min";
    };
    script = ''
      mkdir -p /var/lib/nova-os
      # No apps on the first start: nothing to download. After a removal there is a rebuild to do.
      if [ "$(tr -d ' \n' < /etc/nova-os/apps.json)" = "[]" ] && [ ! -e /var/lib/nova-os/apps-changed ]; then
        touch /var/lib/nova-os/apps-done
        exit 0
      fi
      until nm-online -q -t 60; do sleep 30; done
      # Apps changed again while this ran (Settings, Apps): build once more with the new list.
      while :; do
        before=$(sha256sum /etc/nova-os/apps.json)
        nixos-rebuild switch --flake path:/etc/nova-os#nova
        [ "$(sha256sum /etc/nova-os/apps.json)" = "$before" ] && break
      done
      rm -f /var/lib/nova-os/apps-changed
      touch /var/lib/nova-os/apps-done
    '';
  };
  # A timer, so the desktop does not wait for the download at start-up.
  systemd.timers.nova-os-apps = {
    wantedBy = [ "timers.target" ];
    timerConfig.OnBootSec = "1min";
  };

  # Tells the owner when the download starts and when the apps are ready.
  environment.etc."xdg/autostart/nova-os-apps-notify.desktop".text = ''
    [Desktop Entry]
    Type=Application
    Name=Nova OS app download
    NoDisplay=true
    Exec=${pkgs.writeShellScript "nova-os-apps-notify" ''
      export PATH=${pkgs.lib.makeBinPath [ pkgs.systemd pkgs.libnotify pkgs.coreutils ]}
      done=/var/lib/nova-os/apps-done
      [ -e $done ] && exit 0
      told=
      while [ ! -e $done ]; do
        if [ -z "$told" ] && systemctl is-active -q nova-os-apps; then
          notify-send -i system-software-install "Nova OS" "Downloading your apps. They appear in the menu when they are ready."
          told=1
        fi
        sleep 15
      done
      [ -n "$told" ] && notify-send -i system-software-install "Nova OS" "Your apps are installed."
    ''}
  '';
}
