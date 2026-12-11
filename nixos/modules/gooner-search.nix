{ pkgs, ... }:
let
  # Nova Search (nixos/apps/gooner-search): GTK3 through PyGObject, so Linda reads it over AT-SPI.
  python = pkgs.python3.withPackages (ps: [ ps.pygobject3 ]);

  gooner-search = pkgs.stdenvNoCC.mkDerivation {
    pname = "gooner-search";
    version = "0.1";
    src = ../apps/gooner-search;
    nativeBuildInputs = [ pkgs.wrapGAppsHook3 pkgs.gobject-introspection ];
    buildInputs = [ pkgs.gtk3 pkgs.glib ];
    dontBuild = true;
    installPhase = ''
      install -Dm755 gooner-search.py $out/bin/gooner-search
      substituteInPlace $out/bin/gooner-search --replace-fail '#!/usr/bin/env python3' '#!${python}/bin/python3'
      install -Dm755 nova-launchpad.py $out/bin/nova-launchpad
      substituteInPlace $out/bin/nova-launchpad --replace-fail '#!/usr/bin/env python3' '#!${python}/bin/python3'
      install -Dm644 /dev/stdin $out/share/applications/nova-launchpad.desktop <<'DESKTOP'
      [Desktop Entry]
      Type=Application
      Name=Launchpad
      Comment=Every app on one screen (double-tap the Windows key)
      Exec=nova-launchpad
      Icon=view-app-grid-symbolic
      Terminal=false
      Categories=Utility;
      DESKTOP
    '';
  };
in
{
  environment.systemPackages = [ gooner-search ];

  # Marco's compositor gives the search window its rounded, see-through corners.
  programs.dconf.profiles.user.databases = [
    { settings."org/mate/marco/general".compositing-manager = true; }
  ];
}
