# Nova Drop: files, clipboard, links, media and mouse between the iPhone app and Nova OS.
# The Python window (apps/goon-drop/goon_drop.py) and the bundled Node server (backend/index.js)
# for MATE and X11.
# Used as an app in apps-catalogue.nix: { pkgs, lib }: NixOS settings.
{ pkgs, lib }:
let
  python = pkgs.python3.withPackages (ps: [ ps.pygobject3 ]);
  src = ../apps/goon-drop;
  backend = "${src}/backend/index.js";

  goon-drop = pkgs.stdenvNoCC.mkDerivation {
    pname = "goon-drop";
    version = "1.0";
    inherit src;
    nativeBuildInputs = [ pkgs.wrapGAppsHook3 pkgs.gobject-introspection ];
    buildInputs = [ pkgs.gtk3 pkgs.glib ];
    dontBuild = true;
    installPhase = ''
      install -Dm755 goon_drop.py $out/bin/goon-drop
      substituteInPlace $out/bin/goon-drop --replace-fail '#!/usr/bin/env python3' '#!${python}/bin/python3'
      install -Dm644 goon-drop.svg $out/share/icons/hicolor/scalable/apps/goon-drop.svg
      install -Dm644 /dev/stdin $out/share/applications/goondrop.desktop <<'DESKTOP'
      [Desktop Entry]
      Type=Application
      Name=Nova Drop
      GenericName=iPhone Continuity
      Comment=Share files, clipboard and links with your iPhone
      Exec=goon-drop %F
      Icon=goon-drop
      Terminal=false
      Categories=Network;FileTransfer;
      Keywords=iphone;airdrop;handoff;clipboard;share;phone;
      MimeType=application/octet-stream;image/png;image/jpeg;application/pdf;text/plain;video/mp4;audio/mpeg;
      StartupNotify=false
      DESKTOP
    '';
    preFixup = ''
      gappsWrapperArgs+=(
        --set GOONDROP_LAUNCHER $out/bin/goon-drop
        --set GOONDROP_BACKEND ${backend}
        --prefix PATH : ${lib.makeBinPath (with pkgs; [
          nodejs xdotool playerctl wireplumber pulseaudio pipewire libnotify speechd espeak-ng (callPackage ../pkgs/linda-speak.nix { })
          systemd xdg-utils coreutils
        ])}
      )
    '';
  };
in
{
  environment.systemPackages = [ goon-drop ];

  # The server, as a user service the window starts and stops (goondrop.service on Ubuntu).
  systemd.user.services.goondrop = {
    description = "Nova Drop - share files and clipboard with your iPhone";
    after = [ "network-online.target" ];
    wantedBy = [ "default.target" ];
    environment = {
      NODE_ENV = "production";
      PORT = "3941";
      GOONDROP_DATA = "%h/.local/share/goondrop";
      TEMP_DIR = "%h/.local/share/goondrop/temp";
    };
    serviceConfig = {
      ExecStartPre = "${pkgs.coreutils}/bin/mkdir -p %h/.local/share/goondrop/temp %h/Downloads/GoonDrop";
      ExecStart = "${pkgs.nodejs}/bin/node ${backend}";
      WorkingDirectory = "%h";
      Restart = "on-failure";
      RestartSec = 10;
    };
  };

  # The window runs hidden all session: it is the server's hands on the desktop.
  environment.etc."xdg/autostart/goondrop-launcher.desktop".text = ''
    [Desktop Entry]
    Type=Application
    Name=Nova Drop
    Comment=Nova Drop in the background: iPhone media, mouse, clipboard and links
    Exec=${goon-drop}/bin/goon-drop --background
    Icon=goon-drop
    NoDisplay=true
  '';

  # The iPhone reaches the server on the home network: HTTP 3941, HTTPS 3942, and finds it by mDNS.
  networking.firewall.allowedTCPPorts = [ 3941 3942 ];
  networking.firewall.allowedUDPPorts = [ 5353 ];
}
