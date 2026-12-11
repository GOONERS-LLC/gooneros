{ pkgs, inputs, ... }:
let
  lindaPkg = inputs.linda.packages.${pkgs.stdenv.hostPlatform.system}.default;
  lindaSpeak = pkgs.callPackage ../pkgs/linda-speak.nix { };

  # Starts Linda. On first start only, writes Nova OS defaults (Alan through Speech Dispatcher).
  # An existing nvda.ini is never touched, so the user's own settings stay.
  lindaStart = pkgs.writeShellScript "linda-start" ''
    config="''${XDG_CONFIG_HOME:-$HOME/.config}/linda"
    if [ ! -e "$config/nvda.ini" ]; then
      ${pkgs.coreutils}/bin/install -Dm644 ${../files/linda/nvda.ini} "$config/nvda.ini"
    fi
    # Nova OS's add-on (stream deck commands, LibreOffice fixes): copied in when new or changed.
    addon="$config/addons/novaos"
    if ! ${pkgs.diffutils}/bin/diff -rq -x __pycache__ ${../files/linda-addons/novaos} "$addon" >/dev/null 2>&1; then
      ${pkgs.coreutils}/bin/mkdir -p "$config/addons"
      ${pkgs.coreutils}/bin/rm -rf "$addon"
      ${pkgs.coreutils}/bin/cp -r ${../files/linda-addons/novaos} "$addon"
      ${pkgs.coreutils}/bin/chmod -R u+w "$addon"
    fi
    exec ${lindaPkg}/bin/linda "$@"
  '';

  # Ctrl+Alt+N and Ctrl+Super+Enter: Linda off (Alan says so) or on. NixOS stand-in for
  # screen-reader-toggle until novaos-reader is rewritten (docs/port-triage.md).
  screenReaderToggle = pkgs.writeShellScriptBin "screen-reader-toggle" ''
    if ${pkgs.procps}/bin/pgrep -u "$(id -u)" -f linda >/dev/null; then
      ${pkgs.procps}/bin/pkill -u "$(id -u)" -f linda
      ${lindaSpeak}/bin/linda-speak -w "Screen reader off"
    else
      ${pkgs.util-linux}/bin/setsid ${lindaStart} >/dev/null 2>&1 < /dev/null &
    fi
  '';
in
{
  imports = [ inputs.linda.nixosModules.linda-keyd ];

  environment.systemPackages = [ lindaPkg screenReaderToggle lindaSpeak ];
  services.linda-keyd.enable = true;

  # The accessibility bus Linda reads the screen through.
  services.gnome.at-spi2-core.enable = true;

  # Linda's README: start it through a desktop autostart entry.
  environment.etc."xdg/autostart/linda.desktop".text = ''
    [Desktop Entry]
    Type=Application
    Name=Linda
    Exec=${lindaStart}
  '';
}
